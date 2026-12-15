"""Stage contracts: inputs, outputs, code dependencies and completion policy.

Shell entry points execute commands. This module alone decides whether a stage
needs to run and records completion only after its required outputs exist.
"""
from dataclasses import dataclass, field, replace
import hashlib
import json
from pathlib import Path
import tempfile


def fingerprint(paths):
    records = []
    for raw in paths:
        path = Path(raw)
        records.append((str(path), 'directory' if path.is_dir() else 'file' if path.is_file() else 'missing'))
        files = (sorted(p for p in path.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
                 if path.is_dir() else [path] if path.is_file() else [])
        for file in files:
            with file.open('rb') as stream:
                records.append((str(file), hashlib.file_digest(stream, 'sha256').hexdigest()))
    return hashlib.sha256(json.dumps(records, ensure_ascii=False).encode()).hexdigest()


@dataclass(frozen=True)
class Context:
    work: Path
    bin: Path
    review: Path
    text: Path
    final: Path
    original: Path
    ndl_src: Path
    glossary: str = ''
    judge: str = 'on'
    yomitoku: str = 'on'
    stockmark: str = 'on'
    model: str = ''
    url: str = ''
    prompt: str = 'v1+v2'
    series: str = ''
    title: str = ''


@dataclass(frozen=True)
class Output:
    path: Path
    pattern: str | None = None

    def exists(self):
        return (self.path.is_file() if self.pattern is None else
                self.path.is_dir() and any(self.path.glob(self.pattern)))


@dataclass(frozen=True)
class Stage:
    name: str
    inputs: tuple[Path, ...]
    outputs: tuple[Output, ...]
    code: tuple[Path, ...]
    state: Path
    options: dict = field(default_factory=dict)
    completion: Path | None = None  # Frozen OCR: preserve the first completed reading.
    completion_is_output: bool = False
    enabled: bool = True

    def missing_outputs(self):
        return [str(out.path) for out in self.outputs if not out.exists()]

    def manifest(self):
        hashes = {str(path): fingerprint([path]) for path in dict.fromkeys((*self.inputs, *self.code))}
        content = {'inputs': hashes, 'options': self.options,
                   'outputs': [str(out.path) for out in self.outputs]}
        content['key'] = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
        return content

    def previous(self):
        if not self.state.exists():
            return {}
        try:
            data = json.loads(self.state.read_text())
            return data if isinstance(data, dict) else {}
        except (ValueError, OSError):
            return {}

    def explain(self):
        if not self.enabled:
            return {'stage': self.name, 'needed': False, 'policy': 'disabled'}
        missing = self.missing_outputs()
        if self.completion is not None:
            if self.completion.exists() and missing:
                raise ValueError(f'{self.name}: completed OCR is missing outputs: {", ".join(missing)}; '
                                 'restore the book generation or use a new SLUG')
            return {'stage': self.name, 'needed': not self.completion.exists(), 'policy': 'frozen',
                    'missing_outputs': missing, 'completion': str(self.completion)}
        current, old = self.manifest(), self.previous()
        changed = [path for path, digest in current['inputs'].items()
                   if old.get('inputs', {}).get(path) != digest]
        removed = sorted(set(old.get('inputs', {})) - set(current['inputs']))
        return {'stage': self.name, 'needed': bool(missing) or current['key'] != old.get('key'),
                'policy': 'content', 'missing_outputs': missing, 'changed_inputs': changed,
                'removed_inputs': removed, 'options_changed': old.get('options') != current['options'],
                'state': str(self.state)}

    def record(self, context=None):
        if not self.enabled:
            raise ValueError(f'{self.name}: stage disabled')
        missing = self.missing_outputs()
        if missing:
            raise ValueError(f'{self.name}: cannot mark complete; missing outputs: {", ".join(missing)}')
        self.state.parent.mkdir(parents=True, exist_ok=True)
        partial = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.state.parent,
                                             prefix=f'.{self.state.name}.', suffix='.tmp', delete=False) as handle:
                partial = Path(handle.name)
                manifest = self.manifest()
                if context is not None:
                    manifest['context'] = context
                json.dump(manifest, handle, ensure_ascii=False, indent=2)
                handle.write('\n')
            partial.replace(self.state)
        finally:
            if partial is not None:
                partial.unlink(missing_ok=True)
        if self.completion is not None and not self.completion_is_output:
            self.completion.touch()


VOICING_CODE = ('build-voicing-review.py', 'stockmark-read.py', 'auto-variant-glossary.py',
                'ocr-sensitivity.py', 'deskew-study.py', 'bookscan/review/voicing.py',
                'bookscan/review/templates/voicing.html')
JUDGE_CODE = (*VOICING_CODE, 'judge-ocr-disagreements.py', 'bookscan/japanese.py',
              'bookscan/review/judge.py', 'bookscan/review/templates/judge.html')
COMMON_CODE = ('pipeline-state.py', 'build-searchable-book.sh', 'bookscan/pipeline.py',
               'bookscan/text.py', 'bookscan/tables.py', 'text_layer_utils.py',
               'bookscan/review/common.py')


def stages(ctx):
    w, m, b = ctx.work, ctx.work / 'machine', ctx.bin
    sanitized = w / 'sanitized.pdf'
    glossary = Path(ctx.glossary) if ctx.glossary else w / 'voicing-glossary.tsv'
    review = lambda name: Path(f'{ctx.review}-{name}')
    base = (w / 'source.sha256', w / 'device', w / 'ocr', w / 'yomitoku', w / 'stockmark',
            ctx.ndl_src / 'ocr.py', ctx.ndl_src / 'parseq.py', ctx.ndl_src / 'deim.py',
            ctx.ndl_src / 'pdf_output_utils.py', ctx.ndl_src / 'reading_order', ctx.ndl_src / 'config')
    model = {'model': ctx.model, 'url': ctx.url, 'prompt': ctx.prompt}

    def stage(name, inputs, outputs, code, *, options=None, frozen=None, marker_is_output=False):
        return Stage(name, tuple(inputs), tuple(out if isinstance(out, Output) else Output(out) for out in outputs),
                     tuple(b / path for path in (*COMMON_CODE, *code)), w / f'{name}.state.json',
                     options or {}, frozen, marker_is_output)

    # Frozen early stages preserve the first OCR interpretation. New source/model
    # experiments use a different SLUG; downstream transformations are content-cached.
    result = {
        'prepare': stage('prepare', (ctx.original,), (sanitized, w / 'angles.tsv'),
                         ('prepare-trial-pdf.py',), frozen=sanitized, marker_is_output=True),
        'ocr': stage('ocr', (ctx.original,), (Output(w / 'ocr', '*.json'),), (), frozen=w / 'ocr.done'),
        'margin': stage('margin', (ctx.original, w / 'ocr'), (w / 'margin.tsv',),
                        ('margin-recognize.py',), frozen=w / 'margin.done'),
        'yomitoku': stage('yomitoku', (ctx.original,), (Output(w / 'yomitoku', '*.json'),), (),
                          frozen=w / 'yomitoku.done'),
        'stockmark': stage('stockmark', (ctx.original,), (Output(w / 'stockmark', '*.json'),),
                           ('stockmark-read.py', 'stockmark-server.sh'), frozen=w / 'stockmark.done'),
        'voicing': stage('voicing', (*base, w / 'voicing-human.tsv', w / 'margin.tsv', w / 'stages', w / 'skip-pages.txt'),
                         (w / 'voicing-glossary.tsv', w / 'voicing-corrections.tsv',
                          m / 'voicing-glossary.tsv', m / 'voicing-corrections.tsv', review('voicing') / 'index.html'),
                         VOICING_CODE, options={**model, 'judge': ctx.judge, 'stockmark': ctx.stockmark, 'title': ctx.title}),
        'judge': stage('judge', (*base, glossary, w / 'voicing-corrections.tsv', w / 'vocabulary.tsv',
                       w / 'judge-human.tsv', w / 'overrides.tsv', w / 'margin.tsv', w / 'stages',
                       w / 'skip-pages.txt', w / 'punctuation.txt', w / 'judge/tcy-markers.tsv',
                       *(w.parent / slug / 'judge-human.tsv' for slug in ctx.series.split(',') if slug)),
                       (w / 'judge/corrections.tsv', review('judge') / 'index.html'), JUDGE_CODE,
                       options={**model, 'title': ctx.title}),
        'text': stage('text', (*base, glossary, w / 'char-map.tsv', w / 'punctuation.txt',
                      w / 'overrides.tsv', w / 'margin.tsv', w / 'angles.tsv', sanitized,
                      *((w / 'voicing-corrections.tsv',) if not ctx.glossary else ()),
                      *((w / 'judge/corrections.tsv',) if ctx.judge == 'on' and not ctx.glossary else ())),
                      (ctx.text, w / 'lines.tsv'), ('rebuild-text-layer.py',)),
        'final': stage('final', (ctx.text, sanitized, b.parent / 'data/bookscan-catalog.tsv'),
                       (ctx.final,), ('finalize-trial-pdf.py',)),
        'machine-judge': stage('machine-judge', (*base, m / 'voicing-glossary.tsv', m / 'voicing-corrections.tsv',
                               w / 'margin.tsv', w / 'stages', w / 'judge/tcy-markers.tsv'),
                               (m / 'judge/corrections.tsv',), JUDGE_CODE, options=model),
        'machine-text': stage('machine-text', (*base, m / 'voicing-glossary.tsv', m / 'voicing-corrections.tsv',
                              w / 'margin.tsv', w / 'angles.tsv', sanitized,
                              *((m / 'judge/corrections.tsv',) if ctx.judge == 'on' else ())),
                              (m / 'lines.tsv',), ('rebuild-text-layer.py',)),
        'proofread': stage('proofread', (*base, w / 'lines.tsv', w / 'proofread-human.tsv',
                           m / 'lines.tsv', w / 'skip-pages.txt'),
                           (review('proofread') / 'index.html', review('proofread') / 'sample.tsv',
                            *((w / 'proofread-score.txt',) if (w / 'proofread-human.tsv').exists() else ())),
                           (*JUDGE_CODE, 'build-proofread-sample.py', 'bookscan/review/proofread.py',
                            'bookscan/review/templates/proofread.html'), options={'title': ctx.title}),
    }
    disabled = set()
    if ctx.yomitoku == 'off':
        disabled.add('yomitoku')
    if ctx.judge == 'off':
        disabled.update(('judge', 'machine-judge'))
    if ctx.stockmark == 'off' or ctx.glossary:
        disabled.add('stockmark')
    if ctx.glossary:
        disabled.update(('voicing', 'judge', 'machine-judge', 'machine-text', 'proofread'))
    return {name: replace(value, enabled=name not in disabled) for name, value in result.items()}
