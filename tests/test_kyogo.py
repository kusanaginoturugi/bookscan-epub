"""kyogo: alignment and classification on made-up lines."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
from bookscan.kyogo.align import align
from bookscan.kyogo.classify import classify

TEXT = ['むかし山のふもとに小さな村があつて', '人々は朝はやく起きて畑を耕し夜は', '火のまはりで長い話をするのだつた。',
        '太郎といふ子供はその話を聞くのが', '何よりも好きで毎晩おそくまで眠ら', 'ずに祖父の膝にもたれてゐたといふ。']


def rows(lines, page=3, **stages):
    out = []
    for n, text in enumerate(lines):
        x = 900 - 60 * n
        out.append({'page': str(page), 'line_id': str(n), 'vertical': '1', 'box': f'{x},100,{x + 40},900',
                    'raw': text, 'margin': text, 'final': text, **stages.get(f'l{n}', {})})
    return out


def kinds(plain, lines, **kw):
    found = align(plain, lines)
    return [(i.kind, i.input, i.ocr) for i in classify(found, plain, **kw)]


class Align(unittest.TestCase):
    def test_equal_texts_have_no_hunks(self):
        found = align(''.join(TEXT), rows(TEXT))
        self.assertEqual(found.hunks, [])
        self.assertEqual(found.where, list(range(len(''.join(TEXT)))))

    def test_wrong_missing_and_extra_characters_point_at_the_page(self):
        plain = ''.join(TEXT).replace('畑を', '畠を').replace('子供は', '子は').replace('毎晩', '毎毎晩')
        found = align(plain, rows(TEXT))
        self.assertEqual([(h.input, h.ocr) for h in found.hunks], [('畠', '畑'), ('', '供'), ('毎', '')])
        self.assertEqual(found.hunks[0].refs, ((3, 1, TEXT[1].index('畑')),))
        for h in found.hunks:
            self.assertEqual(plain[h.start:h.end], h.input)
            self.assertTrue(h.refs)

    def test_neighbouring_works_ruby_and_page_numbers_are_left_out(self):
        lines = rows(['まつたく別の作品の終りの一行である'], page=2) + rows(TEXT) + rows(['つぎの作品はここから始まるのである'], page=4)
        lines.append({**rows(['むら'])[0], 'line_id': '9', 'box': '895,100,905,140'})
        lines.append({**rows(['一二三'])[0], 'line_id': '10'})
        self.assertEqual(align(''.join(TEXT), lines).hunks, [])

    def test_a_page_number_under_a_line_is_not_text(self):
        pages = [[c * 2 + t[2:] for t in TEXT] for c in '甲乙丙丁']
        lines = [r for n, p in enumerate(pages) for r in rows(p, page=n + 1)]
        plain = ''.join(r['final'] for r in lines)
        last = lines[2 * len(TEXT) - 1]   # the last line of a page in the middle
        last['final'] += ' 硝'
        last['box'] = last['box'].replace(',900', ',990')
        self.assertEqual(align(plain, lines).hunks, [])
        # An earlier stage that read the number otherwise says nothing about the next line.
        last['raw'] += '燈'
        self.assertEqual(kinds(plain, lines), [])
        # The same reading inside the body, or with no gap before it, stays.
        last['box'] = last['box'].replace(',990', ',900')
        self.assertEqual([h.ocr for h in align(plain, lines).hunks], ['硝'])
        last['final'], last['box'] = last['final'].replace(' ', ''), last['box'].replace(',900', ',990')
        self.assertEqual([h.ocr for h in align(plain, lines).hunks], ['硝'])

    def test_a_dropped_line_is_one_hunk(self):
        plain = ''.join(TEXT[:2] + TEXT[3:])
        self.assertEqual([(h.input, h.ocr) for h in align(plain, rows(TEXT)).hunks], [('', TEXT[2])])

    def test_unrelated_book_is_an_error(self):
        with self.assertRaises(ValueError):
            align('これはまつたく関係のない文章なので一致しない', rows(TEXT))


class Classify(unittest.TestCase):
    def test_kinds_are_ordered(self):
        plain = (''.join(TEXT).replace('太郎', '大郎').replace('子供', '子洪').replace('つた。', 'つた、'))
        self.assertEqual(kinds(plain, rows(TEXT)),
                         [('text', '洪', '供'), ('shape', '大', '太'), ('mark', '、', '。')])

    def test_recurring_old_and_new_forms_become_one_item(self):
        old = [t.replace('話', '會') for t in TEXT] + ['會のあとで皆は家へ帰つて行つたので']
        plain = ''.join(old).replace('會', '会')
        found = classify(align(plain, rows(old)), plain)
        self.assertEqual([(i.kind, i.input, i.ocr, len(i.same)) for i in found], [('form', '会', '會', 2)])

    def test_code_points_of_one_printed_character_are_no_difference(self):
        plain = ''.join(TEXT).replace('祖父', '海説').replace('。', '？')
        lines = rows([t.replace('祖父', '\ufa45說').replace('。', '?') for t in TEXT])
        self.assertEqual(kinds(plain, lines), [])

    def test_the_two_ways_to_write_the_vertical_repeat_mark_are_no_difference(self):
        plain = TEXT[0] + 'いよ／＼と' + ''.join(TEXT[1:])
        self.assertEqual(kinds(plain, rows([TEXT[0] + 'いよ〳〵と', *TEXT[1:]])), [])

    def test_another_engine_with_the_input_reading_moves_a_place_to_the_end(self):
        lines = rows([t.replace('子供', '子洪') for t in TEXT])
        self.assertEqual(kinds(''.join(TEXT), lines, readers={3: TEXT[3]}), [('backed', '供', '洪')])

    def test_a_name_of_the_text_outweighs_one_odd_reading(self):
        text = TEXT + ['與田が来て與田と話し與田を送つた。', 'その夜も與田は村に泊つたといふ事だ']
        lines = rows(text[:-1] + [text[-1].replace('與', '奥')])
        self.assertEqual(kinds(''.join(text), lines), [('backed', '與', '奥')])
        # The same odd form typed into the input stays in front.
        self.assertEqual(kinds(''.join(text[:-1]) + text[-1].replace('與', '奥'), rows(text)), [('text', '奥', '與')])

    def test_engines_do_not_vouch_for_a_new_form(self):
        old = [t.replace('話', '會').replace('村', '國') for t in TEXT]
        plain = ''.join(old).replace('會を聞', '会を聞')
        found = kinds(plain, rows(old), readers={3: plain})
        self.assertEqual(found, [('form', '会', '會')])

    def test_agreement_after_a_split_reading_is_shown(self):
        lines = rows(TEXT, l3={'raw': TEXT[3].replace('太', '大')})
        self.assertEqual(kinds(''.join(TEXT), lines), [('split', '太', '大')])

    def test_lookalike_in_odd_company_is_shown_when_both_agree(self):
        lines = [t.replace('山のふもと', 'テ一ブルの') for t in TEXT]
        self.assertEqual(kinds(''.join(lines), rows(lines)), [('context', '一', '一')])

    def test_sample_takes_lines_without_other_items(self):
        found = kinds(''.join(TEXT), rows(TEXT), sample=2)
        self.assertEqual([k for k, _, _ in found], ['sample', 'sample'])


class Apply(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='kyogo-')
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.text = self.dir / 'mura.txt'
        self.raw = '題\r\n\r\n山《やま》の村に大郎がゐた。\r\n子洪は話を聞く。\r\n'.encode('cp932')
        self.text.write_bytes(self.raw)

    def run_apply(self, rows, out='out'):
        human = self.dir / 'human.tsv'
        human.write_text('id\tstart\tend\tbefore\tafter\tchoice\n' + ''.join('\t'.join(r) + '\n' for r in rows), encoding='utf-8')
        return subprocess.run([sys.executable, ROOT / 'bin/kyogo.py', 'apply', self.text, human, self.dir / out],
                              capture_output=True, text=True)

    def test_only_settled_places_change(self):
        done = self.run_apply([('shape:5-6', '5', '6', '大', '太', 'ocr'), ('text:12-13', '12', '13', '洪', '洪', 'hold'),
                               ('form:1-2', '1', '2', '山', '山', 'keep')])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.dir / 'out/mura.txt').read_bytes(), self.raw.replace('大'.encode('cp932'), '太'.encode('cp932')))
        self.assertIn('【大】', (self.dir / 'out/mura_作業履歴.txt').read_text(encoding='utf-8'))
        self.assertIn('1 places are still on hold', done.stdout)

    def test_no_corrections_keep_every_byte(self):
        self.assertEqual(self.run_apply([]).returncode, 0)
        self.assertEqual((self.dir / 'out/mura.txt').read_bytes(), self.raw)

    def test_stale_verdicts_and_the_original_directory_are_refused(self):
        self.assertNotEqual(self.run_apply([('x', '5', '6', '犬', '太', 'ocr')]).returncode, 0)
        self.assertFalse((self.dir / 'out').exists())
        self.assertNotEqual(self.run_apply([], out='.').returncode, 0)
        self.assertEqual(self.text.read_bytes(), self.raw)


if __name__ == '__main__':
    unittest.main()
