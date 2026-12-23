import csv
import http.server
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
import threading
import unittest
from unittest import mock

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
        # bin/gpu-models.py moves voice-input's ASR: keep every test away from the real one.
        env = mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.root / 'no-run'))
        env.start()
        self.addCleanup(env.stop)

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


class RubyCheck(Workspace):
    """bin/check-ruby.sh and the condition build-epub.sh runs it on, with the tools stubbed."""

    def tool(self, path, body):
        self.write(path, '#!/bin/sh\n' + body).chmod(0o755)

    def setUp(self):
        super().setUp()
        self.tool('.venv-ndl/bin/python', 'echo "$(basename "$1") $*" >> "$DATA_ROOT/calls"\n'
                  'case "$*" in *"$FAIL_ON"*) [ -z "$FAIL_ON" ] || exit 1 ;; esac\n')
        for name in ('agy', 'claude', 'java'):
            self.tool(f'path/{name}', 'exit 0\n')
        self.write('vendor/AozoraEpub3/AozoraEpub3.jar', '')
        self.write('work/searchable/book/lines.tsv', '')
        self.write('work/epub/book/ruby.tsv', '')
        source = (ROOT / 'data/bookscan-catalog.tsv').read_text().splitlines()[1].split('\t')[0]
        self.source = source

    def build(self, fail_on='', **env):
        env = dict(os.environ, DATA_ROOT=str(self.root), FAIL_ON=fail_on, JAVA=str(self.root / 'path/java'),
                   PATH=f"{self.root / 'path'}:{os.environ['PATH']}", **env)
        for name in ('SKIP_RUBY', 'RUBY_CHECK', 'SKIP_RUBY_CHECK'):
            if name not in env:
                env.pop(name, None)
        done = subprocess.run([str(ROOT / 'bin/build-epub.sh'), self.source, 'book', '--start-page', '3', '--end-page', '9'],
                              capture_output=True, text=True, env=env)
        calls = (self.root / 'calls').read_text()
        (self.root / 'calls').unlink()
        return done, calls

    def test_new_book_runs_all_stages_with_its_page_range(self):
        done, calls = self.build()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('--start-page 3 --end-page 9 --title', calls)
        for stage in ('--runner agy --model Gemini Hydrogen (Medium)', '--confirm-of gemini-hydrogen-medium',
                      '--split-of sonnet,gemini-hydrogen-medium', '--vote sonnet,gemini-hydrogen-medium,opus --write'):
            self.assertIn(stage, calls)
        self.assertLess(calls.index('--vote'), calls.index('import-ruby-decisions.py'))

    def test_image_page_css_is_added_once(self):
        css = self.write('vendor/AozoraEpub3/template/item/style/book-style.css', 'body {}\n')
        for _ in range(2):
            self.assertEqual(self.build(SKIP_RUBY='1')[0].returncode, 0)
        self.assertTrue(css.read_text().startswith('body {}\n'))
        self.assertEqual(css.read_text().count('body.p-image .main,'), 1)

    def test_checked_and_text_only_builds_do_not_ask_models(self):
        self.assertNotIn('claude-ruby-index', self.build(SKIP_RUBY='1')[1])
        self.assertNotIn('claude-ruby-index', self.build(SKIP_RUBY_CHECK='1')[1])
        self.write('work/epub/book/ruby-human.tsv', '')
        self.assertNotIn('claude-ruby-index', self.build()[1])
        self.assertIn('claude-ruby-index', self.build(RUBY_CHECK='1', SKIP_RUBY='1')[1])

    def test_failed_check_writes_no_vote_and_still_builds(self):
        done, calls = self.build(fail_on='--confirm-of')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn('--vote', calls)
        self.assertIn('build-aozora-text.py', calls)
        self.assertIn('ruby check did not finish', done.stderr)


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

    def test_added_ruby_needs_no_block(self):
        self.write('ruby-aligned.tsv', self.header)
        self.write('ruby-human.tsv', 'id\tchoice\tbase\truby\ttail\nadd:12:3:7\tadd\t席捲\tせつけん\t1\n')
        for _ in range(2):
            self.assertEqual(self.run_import().returncode, 0)
            with (self.root / 'ruby-decisions.tsv').open() as f:
                row, = csv.DictReader(f, delimiter='\t')
            self.assertEqual((row['choice'], row['page'], row['line_id'], row['char_pos'], row['tail']),
                             ('set', '12', '3', '7', '1'))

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
    def test_path_traversal_is_rejected(self):
        archive = self.archive('bad.tar.gz', name='ocr/../../outside')
        with self.assertRaisesRegex(ValueError, 'unsafe'):
            archives.archive_files(archive, 'ocr')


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

    def local_generation(self, stamp):
        """An older or newer OCR generation of the book on this machine, with a work PDF
        and a human verdict TSV."""
        book = 'local/work/searchable/book'
        self.write(f'{book}/ocr/page.json', 'local')
        done = self.write(f'{book}/ocr.done', '')
        lines = self.write(f'{book}/lines.tsv', 'local lines')
        for path in (done, lines):
            os.utime(path, (stamp, stamp))
        pdf = self.write(f'{book}/text-layer.pdf', 'made from the local OCR')
        human = self.write(f'{book}/judge-human.tsv', 'human verdicts')
        return lines, pdf, human

    def remote_generation(self, stamp):
        book = 'remote/work/searchable/book'
        self.write(f'{book}/ocr/page.json', 'remote')
        self.write(f'{book}/ocr.done', '')
        lines = self.write(f'{book}/lines.tsv', 'remote lines')
        # Pack it as the other machine's push does, then move it to Drive.
        other = self.root / 'other'
        shutil.copytree(self.root / 'local/bin', other / 'bin')
        shutil.copytree(self.root / book, other / 'work/searchable/book')
        subprocess.run(['sh', str(other / 'bin/sync-drive.sh'), 'push'], check=True, capture_output=True,
                       env={**os.environ, 'BOOKSCAN_DRIVE': str(self.root / 'remote'),
                            'SYNC_PYTHON': sys.executable, 'REVIEW': ''})
        shutil.rmtree(self.root / book / 'ocr')
        for path in (self.root / book / 'ocr.tar.gz', self.root / 'remote/work/searchable/.ocr-manifests/book.ocr.tsv',
                     lines, self.root / book / 'ocr.done'):
            os.utime(path, (stamp, stamp))

    def test_newer_remote_generation_replaces_the_local_one(self):
        lines, pdf, human = self.local_generation(1_700_000_000)
        self.remote_generation(1_700_000_100)
        result = self.sync('pull')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('remote OCR generation is newer', result.stderr)
        self.assertEqual((self.root / 'local/work/searchable/book/ocr/page.json').read_text(), 'remote')
        self.assertEqual(lines.read_text(), 'remote lines')
        self.assertFalse(pdf.exists())
        self.assertEqual(human.read_text(), 'human verdicts')
        self.assertEqual(self.sync('pull').returncode, 0)

    def test_newer_local_generation_is_kept_and_pushed(self):
        lines, pdf, human = self.local_generation(1_700_000_100)
        self.remote_generation(1_700_000_000)
        result = self.sync('pull')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('local OCR generation is newer', result.stderr)
        self.assertEqual((self.root / 'local/work/searchable/book/ocr/page.json').read_text(), 'local')
        self.assertEqual(lines.read_text(), 'local lines')
        self.assertTrue(pdf.exists())
        result = self.sync('push')
        self.assertEqual(result.returncode, 0, result.stderr)
        archive = self.root / 'remote/work/searchable/book/ocr.tar.gz'
        self.assertEqual(archives.archive_files(archive, 'ocr'),
                         archives.archive_files(self.root / 'local/work/searchable/book/ocr.tar.gz', 'ocr'))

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
        manifest = self.root / 'remote/work/searchable/.ocr-manifests/book.ocr.tsv'
        self.assertEqual(manifest.read_text().split('\t')[0], 'page.json')

    def test_repacking_gives_the_same_bytes(self):
        self.write('local/work/searchable/book/ocr/page.json', 'new')
        done = self.write('local/work/searchable/book/ocr.done', '')
        archive = self.root / 'local/work/searchable/book/ocr.tar.gz'
        sums = []
        for stamp in (2_000_000_000, 2_000_000_100):
            os.utime(done, (stamp, stamp))
            if archive.exists():
                os.utime(archive, (stamp - 50, stamp - 50))
            result = self.sync('push')
            self.assertEqual(result.returncode, 0, result.stderr)
            sums.append(archive.read_bytes())
        self.assertEqual(sums[0], sums[1])

    def remote_book(self, text='new'):
        """A book pushed with its manifest, then its remote archive made unreadable:
        a pull that downloads it fails, so success means it decided from the manifest."""
        self.write('local/work/searchable/book/ocr/page.json', text)
        self.write('local/work/searchable/book/ocr.done', '')
        self.assertEqual(self.sync('push').returncode, 0)
        archive = self.root / 'remote/work/searchable/book/ocr.tar.gz'
        stamp = archive.stat().st_mtime
        archive.write_bytes(b'not a tar')
        os.utime(archive, (stamp, stamp))
        return archive

    def test_matching_manifest_needs_no_download(self):
        self.remote_book()
        result = self.sync('pull')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('download', result.stdout)

    def test_manifest_alone_finds_another_generation(self):
        self.remote_book()
        shutil.rmtree(self.root / 'local/work/searchable')
        self.write('local/work/searchable/book/ocr/page.json', 'other')
        done = self.write('local/work/searchable/book/ocr.done', '')
        os.utime(done, (2_100_000_000, 2_100_000_000))  # newer: nothing to download
        result = self.sync('pull')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('local OCR generation is newer', result.stderr)

    def test_manifest_older_than_its_archive_is_not_trusted(self):
        archive = self.remote_book()
        # Another machine's older sync-drive.sh replaced the archive but not the manifest.
        self.archive('remote/work/searchable/book/ocr.tar.gz', 'newer')
        os.utime(archive, (2_100_000_000, 2_100_000_000))
        result = self.sync('pull')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / 'local/work/searchable/book/ocr/page.json').read_text(), 'newer')


class GpuModels(Workspace):
    """bin/gpu-models.py against a stand-in for llama-server's router."""

    def setUp(self):
        super().setUp()
        self.models = models = {'always-on': 'loaded', 'small': 'loaded', 'judge': 'loaded', 'idle': 'unloaded'}
        self.calls = calls = []
        self.too_big = too_big = set()  # their process dies while loading

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, body):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_GET(self):
                self.answer({'data': [{'id': k, 'status': {'value': v}} for k, v in models.items()]})
                for name in [k for k, v in models.items() if v == 'loading']:
                    models[name] = 'unloaded' if name in too_big else 'loaded'

            def do_POST(self):
                name = json.loads(self.rfile.read(int(self.headers['Content-Length'])))['model']
                calls.append((self.path, name))
                models[name] = 'loading' if self.path == '/models/load' else 'unloaded'
                self.answer({'success': True})

        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/v1'

    def run_models(self, action, *extra, url=None, **env):
        done = subprocess.run([sys.executable, str(ROOT / 'bin/gpu-models.py'), action, str(self.root / 'state'),
                               '--url', url or self.url, '--llm', 'judge', *extra], capture_output=True, text=True,
                              env={**{k: v for k, v in os.environ.items() if k != 'KEEP_MODELS'}, **env})
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def on(self):
        return {k for k, v in self.models.items() if v == 'loaded'}

    def test_unloads_all_and_loads_again_all_but_the_judge(self):
        self.run_models('free')
        self.assertEqual(self.on(), set())
        self.models['judge'] = 'loaded'
        self.models['small'] = 'loaded'  # another program asked for it in the middle of the build
        self.run_models('free', '--keep', 'judge')
        self.assertEqual(self.on(), {'judge'})
        self.run_models('restore')
        self.assertEqual(self.on(), {'always-on', 'small'})
        self.assertFalse((self.root / 'state').exists())

    def test_says_which_models_did_not_come_back(self):
        self.run_models('free')
        self.models['idle'] = 'loaded'  # another program's model fills the GPU meanwhile
        self.too_big.add('always-on')
        out = self.run_models('restore')
        self.assertIn('loaded again: small\n', out)
        self.assertIn('could not load again: always-on (also on the GPU: idle)', out)
        self.assertEqual(self.on(), {'small', 'idle'})
        self.assertFalse((self.root / 'state').exists())

    def test_left_alone_when_asked_or_not_on_this_machine(self):
        self.run_models('free', KEEP_MODELS='1')
        self.assertFalse((self.root / 'state').exists())
        self.run_models('free', url='http://llm.example:8080/v1')
        self.run_models('restore', url='http://llm.example:8080/v1')
        self.assertEqual(self.calls, [])
        self.assertFalse((self.root / 'state').exists())

    def test_the_builds_own_llm_is_unloaded_even_when_nothing_else_was(self):
        for name in self.models:
            self.models[name] = 'unloaded'
        self.run_models('free')
        self.models['judge'] = 'loaded'  # the build asks for its LLM
        self.run_models('restore')
        self.assertEqual(self.on(), set())
        self.assertFalse((self.root / 'state').exists())

    def fake_asr(self, device, setting=None):
        """A voice-input ASR on DEVICE, with voice-inputctl that records its calls."""
        run = self.root / 'run/voice-input'
        run.mkdir(parents=True, exist_ok=True)
        (run / 'asr-device').write_text(device + '\n')
        if setting:
            self.write('config/voice-input/asr-device', setting + '\n')
        ctl = self.write('bin/voice-inputctl', '#!/bin/sh\necho "$*" >> "$CALLS"\n'
                         'echo "$3" > "$XDG_RUNTIME_DIR/voice-input/asr-device"\n')
        ctl.chmod(0o755)
        return {'XDG_RUNTIME_DIR': str(self.root / 'run'), 'XDG_CONFIG_HOME': str(self.root / 'config'),
                'PATH': f'{self.root / "bin"}:{os.environ["PATH"]}', 'CALLS': str(self.root / 'ctl-calls')}

    def test_asr_on_the_gpu_moves_to_the_cpu_and_back(self):
        env = self.fake_asr('cuda', 'auto')
        out = self.run_models('free', **env)
        self.assertIn('moved voice-input ASR to the CPU', out)
        self.run_models('free', '--keep', 'judge', **env)  # a later stage: already on the CPU
        self.run_models('restore', **env)
        self.assertEqual((self.root / 'ctl-calls').read_text(), 'asr device cpu\nasr device auto\n')
        self.assertFalse((self.root / 'state').exists())

    def test_scripts_make_room_around_their_own_calls(self):
        sys.path.insert(0, str(ROOT / 'bin'))
        from bookscan.gpu import gpu_room
        with gpu_room(self.root / 'state', self.url + '/chat/completions', 'judge'):
            self.assertEqual(self.on(), {'judge'})
        self.assertEqual(self.on(), {'always-on', 'small'})
        self.assertFalse((self.root / 'state').exists())

    def test_asr_on_the_cpu_is_left_alone(self):
        env = self.fake_asr('cpu')
        self.run_models('free', **env)
        self.run_models('restore', **env)
        self.assertFalse((self.root / 'ctl-calls').exists())

    def test_no_server_is_not_an_error(self):
        self.run_models('free', url='http://127.0.0.1:9/v1')
        self.write('state', 'always-on\n')
        self.assertIn('warning', self.run_models('restore', url='http://127.0.0.1:9/v1'))
        self.assertTrue((self.root / 'state').exists())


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
