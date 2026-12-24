#!/usr/bin/env python3
"""Have several readers judge kyogo's places from the page images, blind.

  make   TEXT lines.tsv BOOK.pdf PACKET KEY.tsv   sheets of images and PACKET/questions.tsv
  score  KEY.tsv NAME=ANSWERS.tsv ...             agreement between readers

The two readings are shuffled as A and B, so nobody knows which one was typed and
which one the OCR read; KEY.tsv holds that and stays out of the packet. Lines on
which everything agreed have only A. An answer row is: n, choice (A, B, other,
unclear), text (what is printed, for other), note. The person's kyogo-human.tsv
from the review page can be given to score as well.
"""
import argparse
from collections import Counter
import csv
from itertools import combinations
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pypdfium2
from PIL import Image, ImageDraw, ImageFont

from bookscan.kyogo import source as texts
from bookscan.kyogo.align import align, bare
from bookscan.kyogo.classify import classify
from bookscan.kyogo.readers import load_readers
from bookscan.tables import read_tsv, write_tsv
from bookscan.text import parse_pages

SIZE = 48          # pixels per character
PER_SHEET = 8
KEY = ('n', 'start', 'end', 'kind', 'input', 'ocr', 'a')
QUESTIONS = ('n', 'sheet', 'before', 'a', 'b', 'after')
NONE = '（なし）'
LABEL = ImageFont.load_default(size=32)


def pieces(item, alignment, page_image):
    """The printed line around the place, about 7 characters either way, or the whole line for a sample."""
    spots = {}
    for page, line, k in item.refs:
        spots.setdefault((page, line), []).append(k)
    for (page, line), at in list(spots.items())[:3]:
        row = alignment.lines[page, line]
        x0, y0, x1, y1 = (2 * float(v) for v in row['box'].split(','))     # boxes are 300 dpi, images 600
        length = len(bare(row['final']))
        per = (y1 - y0) / length
        lo, hi = (0, length) if item.kind == 'sample' else (max(0, min(at) - 7), min(length, max(at) + 8))
        image = page_image(page)
        for a in range(lo, hi, 15):
            b = min(a + 15, hi)
            top = max(0, y0 + (a - 0.4) * per)
            crop = image.crop((int(max(0, x0 - 24)), int(top), int(x1 + 20), int(min(image.height, y0 + (b + 0.4) * per))))
            mark = [k for k in at if a <= k < b] if item.kind != 'sample' else []
            if mark:
                ImageDraw.Draw(crop).rectangle((0, y0 + min(mark) * per - top, 8, y0 + (max(mark) + 1) * per - top),
                                               fill=(217, 48, 37))
            yield crop.resize((max(1, int(crop.width * SIZE / per)), max(1, int(crop.height * SIZE / per))))
    if not item.input or not item.ocr:
        page, line, _ = item.refs[0]
        x0, y0, x1, y1 = (2 * float(v) for v in alignment.lines[page, line]['box'].split(','))
        image, wide = page_image(page), x1 - x0
        around = image.crop((int(max(0, x0 - 4 * wide)), int(image.height * 0.12), int(min(image.width, x1 + 2 * wide)),
                             int(image.height * 0.9)))
        yield around.resize((int(around.width * 760 / around.height), 760))


def make(args):
    source = texts.load(args.text)
    found = align(source.plain, read_tsv(args.lines, optional=False), parse_pages(args.pages) if args.pages else None)
    items = classify(found, source.plain, sample=args.sample, readers=load_readers(args.lines.parent))
    rng = random.Random(args.seed)
    rng.shuffle(items)      # the order must not say which section a place was in
    document, cache = pypdfium2.PdfDocument(str(args.pdf)), {}

    def page_image(page):
        if page not in cache:
            if len(cache) > 3:
                cache.clear()
            cache[page] = document[page - 1].render(scale=600 / 72).to_pil().convert('RGB')
        return cache[page].copy()

    args.packet.mkdir(parents=True, exist_ok=True)
    key, questions = [], []
    for first in range(0, len(items), PER_SHEET):
        name = f'sheet{first // PER_SHEET + 1:02}.png'
        blocks = []
        for n, item in enumerate(items[first:first + PER_SHEET], first + 1):
            same = item.input == item.ocr or item.kind == 'split'
            a = 'input' if same or rng.random() < 0.5 else 'ocr'
            one, two = (item.input, item.ocr) if a == 'input' else (item.ocr, item.input)
            key.append({'n': n, 'start': item.start, 'end': item.end, 'kind': item.kind, 'input': item.input,
                        'ocr': item.ocr, 'a': a})
            questions.append({'n': n, 'sheet': name, 'before': source.plain[max(0, item.start - 7):item.start],
                              'a': one or NONE, 'b': '' if same else two or NONE,
                              'after': source.plain[item.end:item.end + 7]})
            cut = list(pieces(item, found, page_image))[::-1]
            block = Image.new('RGB', (max(90, sum(c.width + 6 for c in cut)), 50 + max(c.height for c in cut)), 'white')
            ImageDraw.Draw(block).text((4, 4), f'#{n}', fill='black', font=LABEL)
            x = 0
            for c in cut:
                block.paste(c, (x, 50))
                x += c.width + 6
            blocks.append(block)
        rows, x, y, tall = [], 0, 0, 0
        for block in blocks:       # wrap so that a sheet stays about 1,500 pixels wide
            if x and x + block.width > 1500:
                x, y, tall = 0, y + tall + 20, 0
            rows.append((block, x, y))
            x, tall = x + block.width + 40, max(tall, block.height)
        sheet = Image.new('RGB', (max(b.width + x for b, x, _ in rows), max(b.height + y for b, _, y in rows)), 'white')
        for block, x, y in rows:
            sheet.paste(block, (x, y))
        sheet.save(args.packet / name)
    write_tsv(args.packet / 'questions.tsv', QUESTIONS, questions, quoting=csv.QUOTE_NONE)
    write_tsv(args.key, KEY, key, quoting=csv.QUOTE_NONE)
    print(f'{len(items)} places on {(len(items) + PER_SHEET - 1) // PER_SHEET} sheets: {args.packet}; key: {args.key}')


def answers(path, key):
    """{n: the text the reader says is printed, or None when unclear}"""
    rows = read_tsv(path, optional=False, quoting=csv.QUOTE_NONE)
    if rows and 'before' in rows[0]:       # kyogo-human.tsv from the review page
        by_place = {(r['start'], r['end']): r for r in rows}
        return {k['n']: None if r['choice'] == 'hold' else r['after']
                for k in key if (r := by_place.get((k['start'], k['end'])))}
    out, by_n = {}, {k['n']: k for k in key}
    for r in rows:
        k, choice = by_n[r['n']], r['choice'].strip().upper()
        if choice in ('A', 'B'):
            out[r['n']] = k['input'] if (choice == 'A') == (k['a'] == 'input') else k['ocr']
        else:
            out[r['n']] = (r['text'] or '').strip() if choice == 'OTHER' else None
    return out


def score(args):
    key = read_tsv(args.key, optional=False, quoting=csv.QUOTE_NONE)
    readers = {}
    for spec in args.answers:
        name, _, path = spec.partition('=')
        readers[name] = answers(Path(path), key)
    print('reader\tanswered\tas typed\tdifferent\tunclear')
    for name, got in readers.items():
        kinds = Counter('unclear' if got[k['n']] is None else 'typed' if got[k['n']] == k['input'] else 'different'
                        for k in key if k['n'] in got)
        print(f'{name}\t{len(got)}/{len(key)}\t{kinds["typed"]}\t{kinds["different"]}\t{kinds["unclear"]}')
    for a, b in combinations(readers, 2):
        both = [k['n'] for k in key if readers[a].get(k['n']) is not None and readers[b].get(k['n']) is not None]
        same = sum(readers[a][n] == readers[b][n] for n in both)
        print(f'{a} and {b} agree on {same}/{len(both)}')
    print('\nplaces where somebody reads something else than was typed, or readers differ:')
    print('n\tkind\tinput\tocr\t' + '\t'.join(readers))
    for k in sorted(key, key=lambda k: int(k['start'])):
        got = [r.get(k['n']) for r in readers.values()]
        if any(g != k['input'] for g in got):
            shown = ['?' if g is None else g or NONE for g in got]
            print('\t'.join([k['n'], k['kind'], k['input'] or NONE, k['ocr'] or NONE, *shown]))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True)
    p = commands.add_parser('make')
    for name in ('text', 'lines', 'pdf', 'packet', 'key'):
        p.add_argument(name, type=Path)
    p.add_argument('--pages')
    p.add_argument('--sample', type=int, default=20)
    p.add_argument('--seed', type=int, default=1)
    p.set_defaults(run=make)
    p = commands.add_parser('score')
    p.add_argument('key', type=Path)
    p.add_argument('answers', nargs='+')
    p.set_defaults(run=score)
    args = parser.parse_args()
    args.run(args)


if __name__ == '__main__':
    main()
