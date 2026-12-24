"""What the other OCR engines read on each page, for telling OCR mistakes from typing mistakes."""
import importlib.util
import json
from pathlib import Path

from .align import bare
from .classify import fold


def _stockmark_text():
    path = Path(__file__).resolve().parents[2] / 'stockmark-read.py'
    spec = importlib.util.spec_from_file_location('stockmark_read', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.page_text


def load_readers(work):
    """{page: text} from yomitoku/ and stockmark/ beside lines.tsv; empty when there are none."""
    pages = {}
    for path in sorted((work / 'yomitoku').glob('*_p*.json')):
        words = json.loads(path.read_text(encoding='utf-8'))['words']
        pages.setdefault(int(path.stem.rsplit('_p', 1)[1]), []).append('\n'.join(bare(w['content']) for w in words))
    found = sorted((work / 'stockmark').glob('p[0-9]*.json'))
    if found:
        text = _stockmark_text()
        for path in found:
            pages.setdefault(int(path.stem[1:]), []).append(bare(text(path.read_text(encoding='utf-8'))))
    return {page: fold('\n'.join(texts)) for page, texts in pages.items()}
