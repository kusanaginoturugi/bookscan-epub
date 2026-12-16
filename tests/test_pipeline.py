import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))


def module(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), ROOT / 'bin' / f'{name}.py')
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


state = module('pipeline-state')
archives = module('ocr-archive')
aozora = module('build-aozora-text')
from text_layer_utils import fix_quotes, normalize_punctuation


class Workspace(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='bookscan-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, path, content):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def archive(self, path, text='new', name='ocr/page.json'):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(path, 'w:gz') as tar:
            info = tarfile.TarInfo(name)
            content = text.encode()
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        return path


class RubyDecisions(Workspace):
    header = 'id\tpage\tline_id\tchar_pos\tbase\truby\n'

    def run_import(self):
        return subprocess.run([sys.executable, str(ROOT / 'bin/import-ruby-decisions.py'), str(self.root)],
                              capture_output=True, text=True)

    def test_zero_ruby_is_valid(self):
        self.write('ruby-aligned.tsv', self.header)
        result = self.run_import()
        self.assertEqual(result.returncode, 0, result.stderr)
        with (self.root / 'ruby-decisions.tsv').open() as f:
            self.assertEqual(list(csv.DictReader(f, delimiter='\t')), [])

    def test_missing_or_invalid_input_keeps_decisions(self):
        out = self.write('ruby-decisions.tsv', 'keep me')
        self.assertNotEqual(self.run_import().returncode, 0)
        self.write('ruby-aligned.tsv', 'wrong\theader\n')
        self.assertNotEqual(self.run_import().returncode, 0)
        self.assertEqual(out.read_text(), 'keep me')

    def test_decision_stays_at_original_place_after_realignment(self):
        aligned = self.write('ruby-aligned.tsv', self.header + '1\t2\t3\t0\t東京\tとうきょう\n')
        self.write('ruby-human.tsv', 'id\tchoice\tbase\truby\n1\tfix\t東京\tとうきょう\n')
        self.assertEqual(self.run_import().returncode, 0)
        first = (self.root / 'ruby-decisions.tsv').read_text()
        aligned.write_text(self.header + '1\t8\t9\t4\t大阪\tおおさか\n')
        self.assertEqual(self.run_import().returncode, 0)
        self.assertEqual((self.root / 'ruby-decisions.tsv').read_text(), first)


class CacheKeys(Workspace):
    def test_changed_content_with_same_mtime_invalidates(self):
        path = self.write('ocr/page.json', 'one')
        before = state.fingerprint([path.parent])
        timestamp = path.stat().st_mtime_ns
        path.write_text('two')
        os.utime(path, ns=(timestamp, timestamp))
        self.assertNotEqual(state.fingerprint([path.parent]), before)

    def test_missing_empty_and_deleted_inputs_are_distinct(self):
        path = self.root / 'corrections.tsv'
        missing = state.fingerprint([path])
        path.touch()
        self.assertNotEqual(state.fingerprint([path]), missing)
        path.unlink()
        self.assertEqual(state.fingerprint([path]), missing)

    def test_stage_code_change_invalidates(self):
        code = self.write('code/text_layer_utils.py', '# before\n')
        command = [sys.executable, str(ROOT / 'bin/pipeline-state.py'), '--stage', 'text', '--bin', str(code.parent)]
        before = subprocess.check_output(command)
        self.assertEqual(subprocess.check_output(command), before)
        code.write_text('# after\n')
        self.assertNotEqual(subprocess.check_output(command), before)


class Transformations(unittest.TestCase):
    def test_chapter_reset_and_ocr_duplicate_digits(self):
        self.assertEqual(aozora.repair_chapter_numbers(['1', '2', '3', '1', '2', '3'])[0],
                         ['1', '2', '3', '1', '2', '3'])
        self.assertEqual(aozora.repair_chapter_numbers(['11', '22', '33', '4'])[0], ['1', '2', '3', '4'])

    def test_quotes_cross_lines_but_unpaired_quotes_are_preserved(self):
        self.assertEqual(fix_quotes(['「彼は"架空の', '町"と言った」'])[0], ['「彼は〝架空の', '町〟と言った」'])
        self.assertEqual(fix_quotes(['"閉じない']), (['"閉じない'], None))

    def test_decimal_and_latin_punctuation_are_preserved(self):
        self.assertEqual(normalize_punctuation('値は1.5, test.example。', '、。'), '値は1.5, test.example。')

    def entry(self, origin, ruby, base='東京', tail=0):
        return dict(pos=0, base=base, ruby=ruby, tail=tail, origin=origin, src='1')

    def test_human_ruby_wins_independent_of_input_order(self):
        entries = [self.entry('machine', 'あやまり'), self.entry('model', 'べつ'), self.entry('human', 'とうきょう')]
        for order in (entries, list(reversed(entries))):
            self.assertEqual(aozora.apply_ruby('東京へ', order), '｜東京《とうきよう》へ')

    def test_ruby_across_lines(self):
        first = aozora.apply_ruby('今', [self.entry('human', 'きょう', '今日', 1)])
        second = aozora.apply_ruby('日は晴れ', [self.entry('human', 'きよう', '日', -1)])
        self.assertEqual(first + second, '｜今日《きよう》は晴れ')

    def test_vertical_text_preserves_existing_aozora_markup(self):
        text = '｜東京《とうきょう》［＃改ページ］'
        self.assertEqual(aozora.format_vertical_text(text), text)


class ArchiveChecks(Workspace):
    def test_equal_content_different_mtime_is_valid(self):
        self.archive('incoming/book/ocr.tar.gz')
        self.write('local/book/ocr/page.json', 'new')
        archives.check(self.root / 'local', self.root / 'incoming')

    def test_conflict_and_extra_files_are_rejected(self):
        self.archive('incoming/book/ocr.tar.gz')
        self.write('local/book/ocr/page.json', 'old')
        with self.assertRaisesRegex(ValueError, 'generation conflict'):
            archives.check(self.root / 'local', self.root / 'incoming')
        self.write('local/book/ocr/page.json', 'new')
        self.write('local/book/ocr/extra.json', 'extra')
        with self.assertRaises(ValueError):
            archives.check(self.root / 'local', self.root / 'incoming')

    def test_path_traversal_is_rejected(self):
        archive = self.archive('bad.tar.gz', name='ocr/../../outside')
        with self.assertRaisesRegex(ValueError, 'unsafe'):
            archives.archive_files(archive, 'ocr')

    def test_newer_local_archive_cannot_mix_with_remote_metadata(self):
        self.archive('incoming/book/ocr.tar.gz', 'remote')
        local = self.archive('local/book/ocr.tar.gz', 'local')
        os.utime(local, (2_000_000_000, 2_000_000_000))
        # No expanded directory yet: the retained archive would be unpacked.
        with self.assertRaisesRegex(ValueError, 'generation conflict'):
            archives.check(self.root / 'local', self.root / 'incoming')


@unittest.skipUnless(shutil.which('rclone'), 'rclone is required for local sync integration tests')
class DriveSync(Workspace):
    def setUp(self):
        super().setUp()
        for name in ('sync-drive.sh', 'ocr-archive.py', 'book-editions.py'):
            dest = self.root / 'local/bin' / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / 'bin' / name, dest)
        (self.root / 'remote/work/searchable').mkdir(parents=True)

    def sync(self, way, *args):
        return subprocess.run(['sh', str(self.root / 'local/bin/sync-drive.sh'), way, *args],
                              env={**os.environ, 'BOOKSCAN_DRIVE': str(self.root / 'remote'),
                                   'SYNC_PYTHON': sys.executable, 'REVIEW': ''}, capture_output=True, text=True)

    def test_conflict_stops_before_metadata_is_overwritten(self):
        self.archive('remote/work/searchable/book/ocr.tar.gz')
        self.write('remote/work/searchable/book/lines.tsv', 'new lines')
        self.write('local/work/searchable/book/ocr/page.json', 'old')
        lines = self.write('local/work/searchable/book/lines.tsv', 'old lines')
        result = self.sync('pull')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('generation conflict', result.stderr)
        self.assertEqual(lines.read_text(), 'old lines')

    def test_new_book_is_unpacked_and_second_pull_succeeds(self):
        self.archive('remote/work/searchable/book/ocr.tar.gz')
        for _ in range(2):
            result = self.sync('pull')
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / 'local/work/searchable/book/ocr/page.json').read_text(), 'new')

    def test_dry_run_does_not_unpack(self):
        self.archive('remote/work/searchable/book/ocr.tar.gz')
        result = self.sync('pull', '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / 'local/work/searchable/book/ocr').exists())

    def test_selected_pair_uses_rank_in_both_directions(self):
        editions = module('book-editions')
        for side, rank in [('local', 30), ('remote', 10)]:
            md5 = {}
            for name in editions.files('書名 - Author'):
                path = self.write(f'{side}/output/{name}', side)
                md5[name] = editions.digest(path)
            self.write(f'{side}/output/selected/書名 - Author.json',
                       json.dumps(dict(source='book.pdf', priority=rank, md5=md5)))
        self.write('remote/output/trial/normal.pdf', 'ordinary')
        result = self.sync('pull')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / 'local/output/trial/normal.pdf').read_text(), 'ordinary')
        result = self.sync('push')
        self.assertEqual(result.returncode, 0, result.stderr)
        for side in ('local', 'remote'):
            for name in editions.files('書名 - Author'):
                self.assertEqual((self.root / side / 'output' / name).read_text(), 'local')
            record = self.root / side / 'output/selected/書名 - Author.json'
            self.assertEqual(json.loads(record.read_text())['priority'], 30)

    def test_push_packs_then_checks(self):
        self.write('local/work/searchable/book/ocr/page.json', 'new')
        self.write('local/work/searchable/book/ocr.done', '')
        result = self.sync('push')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / 'remote/work/searchable/book/ocr.tar.gz').exists())


class StockmarkCleanup(Workspace):
    def setUp(self):
        super().setUp()
        for name in ('build-searchable-book.sh', 'stockmark-server.sh', 'pipeline-state.py'):
            path = self.root / 'bin' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / 'bin' / name, path)
        shutil.copytree(ROOT / 'bin/bookscan', self.root / 'bin/bookscan')
        self.write('data/bookscan-catalog.tsv', 'source\ttitle\tauthor\nsource.pdf\tTest\tAuthor\n')
        for name in ('sanitized.pdf', 'angles.tsv', 'ocr.done', 'margin.done', 'margin.tsv', 'ocr/page.json'):
            self.write('work/searchable/book/' + name, '')
        python = self.write('.venv-ndl/bin/python', f'#!{sys.executable}\n'
                            'import pathlib, subprocess, sys\n'
                            'if sys.argv[1] == "-c": print(1)\n'
                            'elif pathlib.Path(sys.argv[1]).name == "pipeline-state.py":\n'
                            '    sys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))\n'
                            'else: sys.exit(7)\n')
        python.chmod(0o755)
        fake = self.write('fake/docker', '''#!/bin/sh
case $1 in
  ps) [ ! -e "$FAKE_ROOT/running" ] || [ -n "${START_FAIL:-}" ] || echo created-id ;;
  run) touch "$FAKE_ROOT/running"; echo created-id ;;
  stop) printf '%s\\n' "$2" >> "$FAKE_ROOT/stopped"; rm -f "$FAKE_ROOT/running" ;;
esac
exit 0
''')
        fake.chmod(0o755)
        curl = self.write('fake/curl', '#!/bin/sh\n[ -e "$FAKE_ROOT/running" ]\n')
        curl.chmod(0o755)

    def build(self, **extra):
        return subprocess.run(['sh', str(self.root / 'bin/build-searchable-book.sh'), 'source.pdf', 'book'],
                              env={**os.environ, 'DATA_ROOT': str(self.root), 'NDLOCR_DEVICE': 'cpu',
                                   'SKIP_YOMITOKU': '1', 'SKIP_JUDGE': '1', 'SKIP_STOCKMARK': '',
                                   'MAX_PAGES': '', 'FAKE_ROOT': str(self.root),
                                   'PATH': str(self.root / 'fake') + ':' + os.environ['PATH'], **extra},
                              capture_output=True, text=True)

    def test_ocr_failure_stops_created_container(self):
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Stockmark-OCR failed', result.stderr)
        self.assertEqual((self.root / 'stopped').read_text(), 'created-id\n')

    def test_existing_server_is_not_stopped(self):
        self.write('running', '')
        self.assertNotEqual(self.build().returncode, 0)
        self.assertFalse((self.root / 'stopped').exists())

    def test_startup_failure_stops_created_container(self):
        # Make readiness fail after docker run; docker ps then reports it absent.
        self.write('fake/curl', '#!/bin/sh\nexit 1\n')
        result = self.build(START_FAIL='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('stockmark-server.sh failed', result.stderr)
        self.assertEqual((self.root / 'stopped').read_text(), 'created-id\n')


class FinalPDF(Workspace):
    def setUp(self):
        super().setUp()
        from reportlab.pdfgen import canvas
        for name, title in (('sanitized.pdf', 'old'), ('text.pdf', 'old')):
            pdf = canvas.Canvas(str(self.root / name))
            pdf.setTitle(title)
            pdf.drawString(20, 20, 'Synthetic test text')
            pdf.save()
        target = self.root / 'bin/finalize-trial-pdf.py'
        target.parent.mkdir()
        shutil.copy2(ROOT / 'bin/finalize-trial-pdf.py', target)
        self.write('data/bookscan-catalog.tsv',
                   'source\ttitle\tauthor\ttranslator\tseries\nsource.pdf\tnew\tauthor\t\t\n')

    def finalize(self, *flags):
        return subprocess.run([sys.executable, str(self.root / 'bin/finalize-trial-pdf.py'),
                               str(self.root / 'sanitized.pdf'), str(self.root / 'text.pdf'),
                               str(self.root / 'final.pdf'), '--catalog-source', 'source.pdf', *flags],
                              capture_output=True, text=True)

    def test_catalog_title_can_change_and_replace_is_explicit(self):
        from pypdf import PdfReader
        result = self.finalize()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(PdfReader(self.root / 'final.pdf').metadata.title, 'new')
        self.assertNotEqual(self.finalize().returncode, 0)
        result = self.finalize('--replace')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_replacement_preserves_existing_pdf(self):
        from pypdf import PdfWriter
        original = self.write('final.pdf', 'previous final').read_bytes()
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.write(self.root / 'text.pdf')
        self.assertNotEqual(self.finalize('--replace').returncode, 0)
        self.assertEqual((self.root / 'final.pdf').read_bytes(), original)


class PipelineResume(Workspace):
    """Run the real shell driver; replace expensive engines with file producers."""
    def setUp(self):
        super().setUp()
        (self.root / 'bin').mkdir()
        for path in (ROOT / 'bin').iterdir():
            if path.suffix in ('.py', '.sh'):
                shutil.copy2(path, self.root / 'bin' / path.name)
        shutil.copytree(ROOT / 'bin/bookscan', self.root / 'bin/bookscan')
        self.write('data/bookscan-catalog.tsv', 'source\ttitle\tauthor\nsource.pdf\tTest\tAuthor\n')
        self.write('input/bookscan-downloads/source.pdf', 'synthetic source')
        for name in ('sanitized.pdf', 'angles.tsv', 'ocr.done', 'margin.done', 'margin.tsv'):
            self.write('work/searchable/book/' + name, '')
        self.write('work/searchable/book/ocr/page.json', 'synthetic OCR')
        interpreter = self.write('.venv-ndl/bin/python', f'#!{sys.executable}\n' + '''
import os, pathlib, subprocess, sys
root = pathlib.Path(os.environ['DATA_ROOT'])
if sys.argv[1] == '-c':
    if 'hashlib' in sys.argv[2]:
        sys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))
    print(1)
    sys.exit(0)
name = pathlib.Path(sys.argv[1]).name
if name == 'pipeline-state.py':
    sys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))
with (root / 'calls').open('a') as f:
    f.write(name + '\\n')
args = sys.argv[2:]
def write(path, content='synthetic output'):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
def flag(name):
    return args[args.index(name) + 1]
if name == 'build-voicing-review.py':
    write(pathlib.Path(args[2]) / 'index.html')
    write(flag('--glossary-out'))
    write(flag('--corrections-out'))
    for base in ('voicing-glossary.tsv', 'voicing-corrections.tsv'):
        write(pathlib.Path(flag('--machine-out')) / base)
elif name == 'rebuild-text-layer.py':
    write(args[2])
    write(flag('--dump-lines'))
elif name == 'finalize-trial-pdf.py':
    write(args[2])
elif name == 'build-proofread-sample.py':
    write(pathlib.Path(args[3]) / 'index.html')
    write(pathlib.Path(args[3]) / 'sample.tsv')
else:
    sys.exit('unexpected engine: ' + name)
''')
        interpreter.chmod(0o755)

    def build(self):
        return subprocess.run(['sh', str(self.root / 'bin/build-searchable-book.sh'), 'source.pdf', 'book'],
                              env={**os.environ, 'DATA_ROOT': str(self.root), 'NDLOCR_DEVICE': 'cpu',
                                   'BOOKSCAN_PDF_DIR': str(self.root / 'input/bookscan-downloads'),
                                   'NDLOCR_SRC': str(self.root / 'vendor/ndlocr-lite/src'),
                                   'SKIP_YOMITOKU': '1', 'SKIP_JUDGE': '1', 'SKIP_STOCKMARK': '1',
                                   'VOCAB_FROM': '', 'MAX_PAGES': ''}, capture_output=True, text=True)

    def assert_build(self):
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unchanged_resume_skips_and_code_or_ocr_change_rebuilds(self):
        self.assert_build()
        calls = self.root / 'calls'
        first = calls.read_text()
        self.assert_build()
        self.assertEqual(calls.read_text(), first)
        with (self.root / 'bin/text_layer_utils.py').open('a') as f:
            f.write('\n# changed transformation\n')
        self.assert_build()
        second = calls.read_text()
        self.assertGreater(second.count('rebuild-text-layer.py'), first.count('rebuild-text-layer.py'))
        self.write('work/searchable/book/ocr/page.json', 'changed OCR')
        self.assert_build()
        self.assertGreater(calls.read_text().count('rebuild-text-layer.py'), second.count('rebuild-text-layer.py'))

    def test_missing_sample_triggers_only_proofreading(self):
        self.assert_build()
        calls = self.root / 'calls'
        calls.write_text('')
        sample = self.root / 'review/book-proofread/sample.tsv'
        sample.unlink()
        self.assert_build()
        self.assertTrue(sample.exists())
        self.assertEqual(calls.read_text().splitlines(), ['build-proofread-sample.py'])

    def test_source_replacement_is_rejected_before_engines_run(self):
        self.assert_build()
        calls = (self.root / 'calls').read_text()
        self.write('input/bookscan-downloads/source.pdf', 'different source')
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('source PDF changed', result.stderr)
        self.assertEqual((self.root / 'calls').read_text(), calls)


if __name__ == '__main__':
    unittest.main()
