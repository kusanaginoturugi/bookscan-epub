"""Contracts for extracted modules, independent of OCR models or real books."""
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
from bookscan.tables import read_tsv, write_tsv, LINES
from review_cases import cases


class Tables(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='bookscan-tables-')
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'rows.tsv'

    def test_optional_missing_and_required_missing_are_distinct(self):
        self.assertEqual(read_tsv(self.path), [])
        with self.assertRaises(FileNotFoundError):
            read_tsv(self.path, optional=False)

    def test_empty_valid_table_and_missing_columns(self):
        write_tsv(self.path, LINES, [])
        self.assertEqual(read_tsv(self.path, required=LINES), [])
        self.path.write_text('page\tline_id\n')
        with self.assertRaisesRegex(ValueError, 'missing columns'):
            read_tsv(self.path, required=LINES)

    def test_quoted_tabs_newlines_and_empty_values_round_trip(self):
        rows = [{'id': '1', 'text': '架空\tの\n文章', 'choice': ''}]
        write_tsv(self.path, ('id', 'text', 'choice'), rows)
        self.assertEqual(read_tsv(self.path, required=('id', 'text', 'choice')), rows)

    def test_bad_row_reports_path_and_line(self):
        self.path.write_text('id\ttext\n1\n')
        with self.assertRaisesRegex(ValueError, 'rows.tsv:2'):
            read_tsv(self.path, required=('id', 'text'))

    def test_failed_write_preserves_previous_file(self):
        self.path.write_text('previous data')
        def rows():
            yield {'id': '1'}
            raise ValueError('failed to generate rows')
        with self.assertRaises(ValueError):
            write_tsv(self.path, ('id',), rows())
        self.assertEqual(self.path.read_text(), 'previous data')
        self.assertEqual(list(self.path.parent.glob('*.tmp')), [])


class Renderers(unittest.TestCase):
    def test_html_matches_pre_refactor_implementation(self):
        expected = json.loads((ROOT / 'tests/review_golden.json').read_text())
        view, fixtures = cases()
        for kind, payload in fixtures.items():
            with self.subTest(kind=kind):
                renderer = importlib.import_module('bookscan.review.' + kind)
                page = renderer.render(view, **payload)
                html = page if isinstance(page, str) else page.html
                normalized = html.replace(str(ROOT), '/BOOKSCAN')
                self.assertEqual(hashlib.sha256(normalized.encode()).hexdigest(), expected[kind])

    def test_core_and_renderers_need_only_the_standard_library(self):
        # -S excludes site-packages; an accidental PDF/ML import fails here.
        result = subprocess.run([sys.executable, '-S', '-c',
            'import sys; sys.path.insert(0, sys.argv[1]); '
            'import bookscan.text, bookscan.aozora, bookscan.ruby; '
            'import bookscan.review.voicing, bookscan.review.judge, bookscan.review.proofread',
            str(ROOT / 'bin')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
