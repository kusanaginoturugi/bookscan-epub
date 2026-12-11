#!/usr/bin/env python3
"""Read pages with Stockmark-OCR and score it against the proofread lines.

Stockmark-OCR (stockmark/Stockmark-OCR, 0.8B, Qwen3.5 base, Apache-2.0) takes
one page image and the fixed prompt "STMK OCR" and writes JSON blocks
({"page": [{"class", "bbox", "contents", "order"}]}); a bbox is a block, not a
line, so its text cannot go into the text layer as it is. Each page is sent to
an OpenAI-compatible server (vLLM, see docs/ocr-engines.md), resized like the
official stockmark_ocr_client.py (smart_resize, factor 32, 2.5-3.6 MP, PNG),
and the reply is kept in OUT/pNNNN.json (copyrighted text: keep it under work/).

Scoring: every proofread line (WORK/proofread-human.tsv) is matched against
the whole page text of each engine, and the fewest edits that turn the line
into some stretch of that text are counted, so engines that split lines
differently are not penalized. Engines: Stockmark-OCR, YomiToku
(WORK/yomitoku), and the NDL stages of WORK/lines.tsv (raw, margin, judged,
final), each joined into page text. Text is normalized like
bin/study/score-ocr-engines.py (NFKC, dashes unified, spaces removed), and
HTML tags in Stockmark's tables are dropped. --diff writes one row per line
and engine with the matched text, for reading the errors.

usage: bin/study/stockmark-ocr-pages.py SOURCE.pdf WORK OUT [--diff out.tsv]
         [--pages 8,10-12] [--workers 8]
  WORK  work/searchable/SLUG (proofread-human.tsv, lines.tsv, yomitoku/)
  Without --pages, the pages of the proofread lines are read.
"""
import argparse
import base64
import csv
import importlib.util
import io
import json
import math
import re
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('score_ocr_engines', HERE / 'score-ocr-engines.py')
score = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(HERE.parent))
spec.loader.exec_module(score)

MIN_PIXELS, MAX_PIXELS, FACTOR = 2_500_000, 3_600_000, 32
PROMPT = 'STMK OCR'
IM_END_ID = 248046
STAGES = ['raw', 'margin', 'judged', 'final']


def smart_resize(h, w):
    """As in the official client: the training-side Qwen smart_resize."""
    hb, wb = round(h / FACTOR) * FACTOR, round(w / FACTOR) * FACTOR
    if hb * wb > MAX_PIXELS:
        beta = math.sqrt(h * w / MAX_PIXELS)
        hb = max(FACTOR, math.floor(h / beta / FACTOR) * FACTOR)
        wb = max(FACTOR, math.floor(w / beta / FACTOR) * FACTOR)
    elif hb * wb < MIN_PIXELS:
        beta = math.sqrt(MIN_PIXELS / (h * w))
        hb = math.ceil(h * beta / FACTOR) * FACTOR
        wb = math.ceil(w * beta / FACTOR) * FACTOR
    return hb, wb


def read_page(pdf, page, url, model, dpi, max_tokens):
    png = subprocess.run(['pdftoppm', '-f', str(page), '-l', str(page), '-r', str(dpi), '-png', str(pdf)],
                         capture_output=True, check=True).stdout
    im = Image.open(io.BytesIO(png)).convert('RGB')
    hb, wb = smart_resize(im.height, im.width)
    buf = io.BytesIO()
    im.resize((wb, hb), Image.LANCZOS).save(buf, 'PNG')
    body = {
        'model': model, 'max_tokens': max_tokens, 'temperature': 0.0, 'top_p': 1.0,
        'repetition_penalty': 1.0, 'stop_token_ids': [IM_END_ID],
        'chat_template_kwargs': {'enable_thinking': False},
        'messages': [{'role': 'user', 'content': [
            {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()}},
            {'type': 'text', 'text': PROMPT}]}],
    }
    request = urllib.request.Request(url, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=1800) as response:
        reply = json.load(response)
    choice = reply['choices'][0]
    return choice['message']['content'] or '', choice.get('finish_reason'), reply.get('usage', {})


def stockmark_text(raw):
    """Page text in reading order; a reply cut at max_tokens is salvaged by regex."""
    try:
        blocks = sorted(json.loads(raw)['page'], key=lambda b: b.get('order', 0))
        parts = [b.get('contents', '') for b in blocks if b.get('class') != 'figure']
    except (json.JSONDecodeError, KeyError, TypeError):
        parts = [json.loads(f'"{m}"') for m in re.findall(r'"contents":\s*"((?:[^"\\]|\\.)*)"', raw)]
    return re.sub(r'<[^>]+>', '', '\n'.join(parts))


def yomitoku_text(work, source, page):
    path = work / 'yomitoku' / f'bookscan-downloads_{Path(source).stem}_p{page}.json'
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    return '\n'.join(p['contents'] for p in sorted(data['paragraphs'], key=lambda p: p.get('order') or 0))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('pdf', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--pages', help='pages to read (default: the proofread pages)')
    parser.add_argument('--url', default='http://127.0.0.1:8000/v1/chat/completions')
    parser.add_argument('--model', default='Stockmark-OCR')
    parser.add_argument('--dpi', type=int, default=300)
    parser.add_argument('--max-tokens', type=int, default=8192)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--diff', type=Path, help='write line-by-line matches here (TSV)')
    args = parser.parse_args()

    with (args.work / 'proofread-human.tsv').open(newline='') as handle:
        gold = [row for row in csv.DictReader(handle, delimiter='\t') if row['truth']]
    if args.pages:
        pages = []
        for part in args.pages.split(','):
            a, _, b = part.partition('-')
            pages.extend(range(int(a), int(b or a) + 1))
    else:
        pages = sorted({int(row['page']) for row in gold})

    args.out.mkdir(parents=True, exist_ok=True)

    def run(page):
        path = args.out / f'p{page:04}.json'
        if path.exists():
            return
        start = time.time()
        raw, finish, usage = read_page(args.pdf, page, args.url, args.model, args.dpi, args.max_tokens)
        path.write_text(raw)
        note = '' if finish == 'stop' else f' finish={finish}'
        print(f'p{page}: {time.time() - start:.1f}s, {usage.get("completion_tokens")} tokens{note}',
              file=sys.stderr, flush=True)

    start = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(run, pages))
    print(f'{len(pages)} pages in {time.time() - start:.0f}s', file=sys.stderr)

    stage_text = {}
    with (args.work / 'lines.tsv').open(newline='') as handle:
        for row in csv.DictReader(handle, delimiter='\t'):
            for stage in STAGES:
                stage_text.setdefault((stage, int(row['page'])), []).append(row[stage])
    engines = ['stockmark', 'yomitoku'] + STAGES
    texts = {}
    for page in pages:
        texts[('stockmark', page)] = stockmark_text((args.out / f'p{page:04}.json').read_text())
        texts[('yomitoku', page)] = yomitoku_text(args.work, args.pdf.name, page)
        for stage in STAGES:
            texts[(stage, page)] = ''.join(stage_text.get((stage, page), []))
    texts = {key: score.norm(value) if value is not None else None for key, value in texts.items()}

    totals = {engine: [0, 0, 0, 0] for engine in engines}  # chars, edits, lines, exact lines
    diff = csv.writer(args.diff.open('w', newline=''), delimiter='\t') if args.diff else None
    if diff:
        diff.writerow(['id', 'engine', 'edits', 'truth', 'got'])
    for row in gold:
        page = int(row['page'])
        if page not in pages:
            continue
        truth = score.norm(row['truth'])
        for engine in engines:
            text = texts[(engine, page)]
            if text is None:
                continue
            got = score.best_substring(truth, text)
            edits = score.edit_distance(truth, got)
            t = totals[engine]
            t[0] += len(truth)
            t[1] += edits
            t[2] += 1
            t[3] += edits == 0
            if diff and edits:
                diff.writerow([row['id'], engine, edits, truth, got])
    print(f'{args.work.name}: {len(pages)} pages')
    for engine in engines:
        chars, edits, lines, exact = totals[engine]
        if chars:
            print(f'  {engine:10} {edits:4} edits / {chars} chars  {10000 * edits / chars:6.1f}/10k  '
                  f'CER {100 * edits / chars:.3f}%  exact {exact}/{lines}')


if __name__ == '__main__':
    main()
