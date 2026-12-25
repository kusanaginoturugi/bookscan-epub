import importlib.util
import sys
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / 'bin'
sys.path.insert(0, str(BIN))
SPEC = importlib.util.spec_from_file_location('judge_ocr', BIN / 'judge-ocr-disagreements.py')
judge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(judge)


def book(*texts):
    return [dict(text=t) for t in ['と與田さんがいふ'] * 20 + list(texts)]


class BookNames(unittest.TestCase):
    def fixed(self, lines, *readings):
        return [h[:4] for h in judge.name_hunks(lines[-1], readings, judge.book_names(lines), lines)]

    def test_a_rare_neighbour_of_a_name_follows_it_when_an_engine_read_the_name(self):
        lines = book('ずつと奥田さんはお留守')
        self.assertEqual(self.fixed(lines, 'ずつと與田さんはお留守'), [(3, 4, '奥', '與')])

    def test_nothing_changes_without_an_engine_or_an_honorific(self):
        lines = book('ずつと奥田さんはお留守')
        self.assertEqual(self.fixed(lines, 'ずつと奧田さんはお留守'), [])
        lines = book('その奥田の土地')
        self.assertEqual(self.fixed(lines, 'その與田の土地'), [])

    def test_a_second_person_written_often_stays(self):
        lines = book(*['奥田さんも来た'] * 4)
        self.assertEqual(self.fixed(lines, '與田さんも来た'), [])

    def test_a_name_already_right_is_kept(self):
        lines = book('與田先生は時々', '奥田先生')
        names = judge.book_names(lines)
        self.assertTrue(judge.keeps_name('與田先生は時々', 0, 1, '奥', names, lines))
        self.assertFalse(judge.keeps_name('與田先生は時々', 4, 5, '奥', names, lines))
        self.assertFalse(judge.keeps_name('墓地は時々', 0, 1, '基', names, lines))


if __name__ == '__main__':
    unittest.main()
