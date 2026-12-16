"""Run the launchers against a fake CLI without starting OCR or remote agents."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BuildBench(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ('bin', 'docs', 'data/bench/trial', 'input', 'vendor', '.venv-ndl'):
            (self.root / name).mkdir(parents=True)
        for name in ('bin/build-bench.sh', 'bin/book-editions.py', 'bin/run-build-batch.sh', 'bin/run-build-prompt.sh',
                     'bin/make-build-prompts.py', 'docs/build-prompt.md', 'data/bookscan-catalog.tsv'):
            shutil.copy(ROOT / name, self.root / name)
        agent = self.root / 'bin/claude'
        agent.write_text("""#!/bin/sh
set -eu
mkdir -p "$DATA_ROOT/work/epub/book"
printf 'success\\n' > "$DATA_ROOT/work/epub/book/build-result.txt"
echo "$@" > "$DATA_ROOT/output/book"
""")
        agent.chmod(0o755)
        self.tsv = self.root / 'data/bench/trial/test.tsv'
        header, row = (ROOT / 'data/build-assignments.tsv').read_text().splitlines()[1:3]
        fields = row.split('\t')
        lines = [header]
        for i, (model, effort) in enumerate([('haiku', 'low'), ('sonnet', 'low'),
                                              ('haiku', 'medium'), ('opus', '-')], 1):
            fields[:6] = [str(i), '1', 'test', 'claude', f'claude-{model}-5-5', effort]
            fields[7] = 'book'
            fields[10:] = ['todo', '', '']
            lines.append('\t'.join(fields))
        self.tsv.write_text('\n'.join(lines) + '\n')

    def launch(self):
        env = dict(os.environ, MACHINE='test', BENCH='trial', WAIT_SLUG='',
                   PATH=f"{self.root}/bin:{os.environ['PATH']}")
        return subprocess.run(['bin/run-build-batch.sh', '1'], cwd=self.root, env=env,
                              capture_output=True, text=True, timeout=15)

    def test_same_book(self):
        run = self.launch()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.tsv.read_text().count('\tdone\t'), 4, run.stdout)
        machine = self.root / 'bench/test'
        for i, path in enumerate(['haiku-5-5/low', 'sonnet-5-5/low', 'haiku-5-5/medium',
                                  'opus-5-5/default'], 1):
            root = machine / f'claude-{path}/trial'
            self.assertTrue((root / 'input').samefile(self.root / 'input'))
            self.assertTrue((root / f'batch/{i}.log').exists())
            prompt = (root / 'output/book').read_text()
            self.assertIn(str(root / 'work/epub/book/build-result.txt'), prompt)
            self.assertNotIn('Google Driveに同期する', prompt)
        self.assertEqual((machine / '_batch/trial/results.tsv').read_text().count('\tsuccess\t'), 4)
        for name in ('work', 'review', 'output', 'prompts'):
            self.assertFalse((self.root / name).exists())

    def test_duplicate_target(self):
        self.tsv.write_text(self.tsv.read_text().replace('medium', 'low'))
        self.assertEqual(self.launch().returncode, 2)
        self.assertFalse((self.root / 'bench').exists())

    def ranked(self):
        lines = self.tsv.read_text().splitlines()
        self.tsv.write_text('\n'.join(line + '\t' + rank for line, rank in
                                      zip(lines, ['priority', '10', '30', '20', '30'])) + '\n')
        (self.root / 'vendor/epubcheck.x/epubcheck-test').mkdir(parents=True)
        (self.root / 'vendor/epubcheck.x/epubcheck-test/epubcheck.jar').touch()
        java = self.root / 'bin/java'
        java.write_text('#!/bin/sh\ntest "$3" = --failonwarnings && test -s "$4"\n')
        java.chmod(0o755)
        agent = self.root / 'bin/claude'
        with agent.open('a') as f:
            f.write("""
mkdir -p "$DATA_ROOT/output/epub" "$DATA_ROOT/output/searchable"
echo "$DATA_ROOT" > "$DATA_ROOT/output/epub/不確定世界の探偵物語 - 鏡明.epub"
echo "$DATA_ROOT" > "$DATA_ROOT/output/searchable/不確定世界の探偵物語 - 鏡明.pdf"
""")
        run = self.launch()
        self.assertEqual(self.tsv.read_text().count('\tdone\t'), 4, run.stdout + run.stderr)

    def test_highest_priority_and_ties(self):
        self.ranked()
        for ext in ('epub', 'pdf'):
            path, = (self.root / 'output').glob(f'*/*.{ext}')
            self.assertIn('/claude-sonnet-5-5/low/', path.read_text())

    def test_keep_unknown(self):
        epub = self.root / 'output/epub/不確定世界の探偵物語 - 鏡明.epub'
        epub.parent.mkdir(parents=True)
        epub.write_text('existing')
        self.ranked()
        self.assertEqual(epub.read_text(), 'existing')
        self.assertFalse((self.root / 'output/selected').exists())
