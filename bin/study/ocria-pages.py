#!/usr/bin/env python3
"""Read whole pages with OCRia-1 (llamaindex, page image -> Markdown) and compare.

OCRia-1 writes no line boxes, so its text cannot go into the text layer. This
only measures how well it reads: each page is sent to an OpenAI-compatible
server (llama-server with OCRia-1-Q8_0.gguf and its mmproj) and the Markdown is
kept in OUT/pNNNN.md (copyrighted text: keep it under work/).

--gold proofread-human.tsv: for every proofread line on the read pages, the
fewest edits that turn the line into some stretch of the page's OCRia text
(spaces removed, NFKC, Markdown and HTML marks dropped), next to the same
count for the book's raw NDL and final readings from --lines (lines.tsv).
Without --gold, --lines prints how far each page's OCRia text is from the
final text layer, for a book with no proofread lines yet.

usage: bin/study/ocria-pages.py SOURCE.pdf PAGES OUT --prompt prompt.txt
         [--lines WORK/lines.tsv] [--gold WORK/proofread-human.tsv]
  PAGES  e.g. 9,21-25
"""
import argparse
import base64
import csv
import difflib
import json
import re
import subprocess
import time
import unicodedata
import urllib.request
from pathlib import Path


def parse_pages(spec):
    pages = []
    for part in spec.split(','):
        a, _, b = part.partition('-')
        pages.extend(range(int(a), int(b or a) + 1))
    return pages


def read_page(pdf, page, url, prompt, dpi, max_tokens):
    png = subprocess.run(['pdftoppm', '-f', str(page), '-l', str(page), '-r', str(dpi), '-png', str(pdf)],
                         capture_output=True, check=True).stdout
    body = {
        'model': 'ocria-1', 'temperature': 0.0, 'max_tokens': max_tokens,
        'chat_template_kwargs': {'enable_thinking': False},
        'messages': [
            {'role': 'system', 'content': prompt},
            {'role': 'user', 'content': [{'type': 'image_url', 'image_url': {
                'url': 'data:image/png;base64,' + base64.b64encode(png).decode()}}]},
        ],
    }
    request = urllib.request.Request(url, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=1800) as response:
        reply = json.load(response)
    text = reply['choices'][0]['message']['content']
    # Strip only the outer fence: the page itself may hold ``` code blocks, and
    # the closing fence is missing when the output hits max_tokens.
    match = re.fullmatch(r'\s*```markdown\n(.*?)(?:\n```)?\s*', text, re.S)
    return (match.group(1) if match else text), reply.get('usage', {})


def norm(text):
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'[#*`>|]', '', text)
    text = unicodedata.normalize('NFKC', text)
    return ''.join(text.split())


def best_edits(line, page):
    """Fewest edits from line to any stretch of page (free start and end in page)."""
    prev = [0] * (len(page) + 1)
    for i, ch in enumerate(line, 1):
        cur = [i] + [0] * len(page)
        for j, pc in enumerate(page, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ch != pc))
        prev = cur
    return min(prev)


def edits(a, b):
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != 'equal')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('pdf', type=Path)
    parser.add_argument('pages')
    parser.add_argument('out', type=Path)
    parser.add_argument('--prompt', type=Path, required=True, help="OCRia-1's prompt.txt, used unchanged")
    parser.add_argument('--url', default='http://127.0.0.1:8091/v1/chat/completions')
    parser.add_argument('--dpi', type=int, default=300)
    parser.add_argument('--max-tokens', type=int, default=16384)
    parser.add_argument('--lines', type=Path, help='lines.tsv of the book (raw and final readings)')
    parser.add_argument('--gold', type=Path, help='proofread-human.tsv of the book')
    args = parser.parse_args()
    prompt = args.prompt.read_text()
    args.out.mkdir(parents=True, exist_ok=True)
    pages = parse_pages(args.pages)
    texts = {}
    for page in pages:
        path = args.out / f'p{page:04}.md'
        if not path.exists():
            start = time.time()
            text, usage = read_page(args.pdf, page, args.url, prompt, args.dpi, args.max_tokens)
            path.write_text(text)
            print(f'p{page}: {time.time() - start:.0f}s, {usage.get("completion_tokens")} tokens', flush=True)
        texts[page] = path.read_text()

    lines = {}
    if args.lines:
        with args.lines.open(newline='') as handle:
            for row in csv.DictReader(handle, delimiter='\t'):
                lines[(int(row['page']), int(row['line_id']))] = row
    if args.gold:
        totals = {'chars': 0, 'ocria': 0, 'raw': 0, 'final': 0}
        with args.gold.open(newline='') as handle:
            for row in csv.DictReader(handle, delimiter='\t'):
                page, line_id = int(row['page']), int(row['line_id'])
                if page not in texts or not row['truth']:
                    continue
                truth = norm(row['truth'])
                got = best_edits(truth, norm(texts[page]))
                known = lines.get((page, line_id), {})
                raw = edits(truth, norm(known.get('raw', ''))) if known else None
                final = edits(truth, norm(known.get('final', ''))) if known else None
                totals['chars'] += len(truth)
                totals['ocria'] += got
                totals['raw'] += raw or 0
                totals['final'] += final or 0
                mark = '  ' if got == 0 else '* '
                print(f'{mark}p{page}:{line_id}\tocria {got}\traw {raw}\tfinal {final}\t{row["truth"]}')
        n = totals['chars'] or 1
        print(f"{totals['chars']} chars: OCRia {totals['ocria']} edits ({10000 * totals['ocria'] / n:.1f}/10k), "
              f"NDL raw {totals['raw']} ({10000 * totals['raw'] / n:.1f}/10k), "
              f"final {totals['final']} ({10000 * totals['final'] / n:.1f}/10k)")
    elif lines:
        for page in pages:
            final = norm(''.join(row['final'] for (p, _), row in sorted(lines.items()) if p == page))
            ocria = norm(texts[page])
            ratio = difflib.SequenceMatcher(None, final, ocria, autojunk=False).ratio()
            print(f'p{page}: final {len(final)} chars, OCRia {len(ocria)} chars, similarity {ratio:.3f}')


if __name__ == '__main__':
    main()
