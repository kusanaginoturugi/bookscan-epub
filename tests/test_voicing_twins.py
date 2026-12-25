import importlib.util
import sys
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / 'bin'
sys.path.insert(0, str(BIN))
SPEC = importlib.util.spec_from_file_location('build_voicing_review', BIN / 'build-voicing-review.py')
voicing = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(voicing)


class Twins(unittest.TestCase):
    def test_a_repeated_word_points_at_its_other_half(self):
        self.assertEqual(voicing.twins('目をばちばちさせ', 2), [4])
        self.assertEqual(voicing.twins('目をぱちばちさせ', 4), [2])
        self.assertEqual(voicing.twins('ばたりぱたりと', 3), [0])

    def test_words_that_do_not_repeat_have_none(self):
        self.assertEqual(voicing.twins('そばでぱっと', 3), [])
        self.assertEqual(voicing.twins('ばか', 0), [])
        self.assertEqual(voicing.twins('のぱ', 1), [])


if __name__ == '__main__':
    unittest.main()
