#!/usr/bin/env python3
"""Read every page of a PDF with Stockmark-OCR, for the バ/パ step.

Stockmark-OCR (stockmark/Stockmark-OCR, 0.8B) reads a page image into JSON
blocks ({"page": [{"class", "bbox", "contents", "order"}]}). It rewrites
wording and modernizes old kanji, so its text never goes into the text layer:
bin/build-voicing-review.py only takes the places where it reads the other
mark (バ/パ) as candidates, and settles them by image and LLM. Each page is
sent to an OpenAI-compatible server (vLLM, bin/stockmark-server.sh) resized as
the official stockmark_ocr_client.py does (smart_resize, factor 32,
2.5-3.6 MP, PNG) and the reply is kept in OUT/pNNNN.json; pages already there
are skipped. Exits non-zero when a page fails; a reply cut at --max-tokens
is kept with a warning (page_text salvages its blocks).

usage: bin/stockmark-read.py PDF OUT [--pages 1-8] [--url URL] [--workers 8]
"""
import argparse
import base64
import io
import json
from bookscan.usage import read_reply
import math
import re
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

MIN_PIXELS, MAX_PIXELS, FACTOR = 2_500_000, 3_600_000, 32
PROMPT = 'STMK OCR'
IM_END_ID = 248046  # <|im_end|>
URL = 'http://127.0.0.1:8000/v1/chat/completions'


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


def read_page(pdf, page, url=URL, model='Stockmark-OCR', dpi=300, max_tokens=8192):
    """(raw reply text, finish_reason, usage) for one page."""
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
        reply = read_reply(response, url, model)
    choice = reply['choices'][0]
    return choice['message']['content'] or '', choice.get('finish_reason'), reply.get('usage', {})


def page_count(pdf):
    info = subprocess.run(['pdfinfo', str(pdf)], capture_output=True, text=True, check=True).stdout
    return int(next(line.split()[1] for line in info.splitlines() if line.startswith('Pages:')))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('pdf', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--pages', help='e.g. 1-8,20 (default: all)')
    parser.add_argument('--url', default=URL)
    parser.add_argument('--model', default='Stockmark-OCR')
    parser.add_argument('--dpi', type=int, default=300)
    parser.add_argument('--max-tokens', type=int, default=8192)
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    from bookscan import usage as meter
    meter.configure(args.out.parent, 'stockmark')
    if args.pages:
        pages = []
        for part in args.pages.split(','):
            a, _, b = part.partition('-')
            pages.extend(range(int(a), int(b or a) + 1))
    else:
        pages = list(range(1, page_count(args.pdf) + 1))
    args.out.mkdir(parents=True, exist_ok=True)

    def run(page):
        path = args.out / f'p{page:04}.json'
        if path.exists():
            return None
        try:
            raw, finish, usage = read_page(args.pdf, page, args.url, args.model, args.dpi, args.max_tokens)
        except Exception as error:  # keep going; report at the end
            return f'p{page}: {error}'
        path.write_text(raw)
        if finish != 'stop':
            # Kept: page_text() salvages the blocks before the cut.
            print(f'warning: p{page} cut short (finish_reason={finish})', file=sys.stderr)
        return None

    start = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        problems = [p for p in pool.map(run, pages) if p]
    print(f'{len(pages) - len(problems)}/{len(pages)} pages in {time.time() - start:.0f}s -> {args.out}')
    for problem in problems:
        print(problem, file=sys.stderr)
    sys.exit(1 if problems else 0)


def page_text(raw):
    """The page's text in reading order (figures left out, table tags dropped);
    a reply cut at max_tokens is salvaged block by block."""
    try:
        blocks = sorted(json.loads(raw)['page'], key=lambda b: b.get('order', 0))
        parts = [b.get('contents', '') for b in blocks if b.get('class') != 'figure']
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        parts = [json.loads(f'"{m}"') for m in re.findall(r'"contents":\s*"((?:[^"\\]|\\.)*)"', raw)]
    return re.sub(r'<[^>]+>', '', '\n'.join(parts))


if __name__ == '__main__':
    main()
