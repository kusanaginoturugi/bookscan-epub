import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bin'))
from bookscan.restore import restore, words
from bookscan.text import margin_text

FIRST = '彼の瞳の前に、死は彼女の心に、なやましい混亂を'
SHORT = '彼の瞳の前に、 なやましい混亂を'


class Restore(unittest.TestCase):
    def test_a_skipped_clause_comes_back_and_other_changes_stay(self):
        self.assertEqual(restore(FIRST, SHORT, words(FIRST)), '彼の瞳の前に、死は彼女の心に、 なやましい混亂を')
        self.assertEqual(restore('A犬は走り、鳥は飛び、魚は泳ぐ', '犬は走り、魚は泳ぐ。', '犬は走り鳥は飛び魚は泳ぐ'),
                         '犬は走り、鳥は飛び、魚は泳ぐ。')

    def test_nothing_comes_back_without_another_engine(self):
        self.assertIsNone(restore(FIRST, SHORT, words(SHORT)))
        self.assertIsNone(restore(FIRST, SHORT, ''))

    def test_one_side_is_enough_when_the_other_was_read_differently(self):
        self.assertIsNotNone(restore(FIRST, SHORT, '死は彼女の心になやましい'))
        self.assertIsNone(restore(FIRST, SHORT, '死は彼女の心に'))

    def test_a_stutter_of_the_first_reading_stays_out(self):
        self.assertIsNone(restore('つぎに、いよいよいよいよいよ計画が', 'つぎに、いよいよ計画が', 'つぎにいよいよ計画が'))
        self.assertIsNone(restore('無事でいられるさ無事でいられるさ」', '無事でいられるさ」', '無事でいられるさ'))

    def test_a_stutter_with_another_cut_and_another_line_stay_out(self):
        first = 'ヒトがときみたちの起源、自分たちの起源ときみたちの起'
        self.assertIsNone(restore(first, 'ヒトが、自分たちの起源ときみたちの起', '自分たちの起源ときみたちの起源自分たち'))
        self.assertIsNone(restore('海洋惑星キスラップにからくも逃れた人類の', '宇宙船だが敵対する異星人の魔手が迫る',
                                  '海洋惑星キスラップにからくも逃れた人類の'))

    def test_a_replaced_run_is_not_an_omission(self):
        self.assertIsNone(restore('巻末の広告の文句です', '巻末の別の話です', '巻末の広告の文句です'))

    def test_margin_text_takes_the_restored_line_for_tall_lines_only(self):
        row = {'height': '900', 'margin30': SHORT, 'restored': FIRST}
        self.assertEqual(margin_text('x', row, 'margin30', 400), FIRST)
        self.assertEqual(margin_text('x', dict(row, height='90'), 'margin30', 400), 'x')
        self.assertEqual(margin_text('x', dict(row, restored=''), 'margin30', 400), SHORT)


if __name__ == '__main__':
    unittest.main()
