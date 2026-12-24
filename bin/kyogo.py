#!/usr/bin/env python3
"""kyogo (校合): check a typed Aozora Bunko text against OCR of its source book.

  check  TEXT lines.tsv BOOK.pdf OUT   write the review page OUT/index.html
  apply  TEXT HUMAN.tsv OUT            write the corrected text and the work record

lines.tsv comes from bin/build-searchable-book.sh (work/searchable/SLUG/lines.tsv);
yomitoku/ and stockmark/ beside it are used when they are there.
Nothing is corrected without a person's verdict, and nothing is sent anywhere.
Run it after reading the text against the book, not instead: a mistake that the
input and the OCR share is only shown when something else gives it away.
See docs/kyogo.md.
"""
import argparse
import csv
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bookscan.kyogo import source as texts
from bookscan.kyogo.align import align
from bookscan.kyogo.classify import classify
from bookscan.kyogo.readers import load_readers
from bookscan.tables import read_tsv
from bookscan.text import parse_pages


def check(args):
    from bookscan.kyogo import review
    source = texts.load(args.text)
    rows = read_tsv(args.lines, required=('page', 'line_id', 'vertical', 'box', 'final'), optional=False)
    found = align(source.plain, rows, parse_pages(args.pages) if args.pages else None)
    items = classify(found, source.plain, sample=args.sample, readers=load_readers(args.lines.parent))
    notes = texts.misprints(source)
    noted = [i for i in items if i.input != i.ocr and i.kind not in ('split', 'context', 'sample')
             and texts.is_noted(source, notes, i.start, i.end, i.ocr)]
    items = [i for i in items if i not in noted]
    human = (args.human or args.output / 'kyogo-human.tsv').resolve()
    review.write(args.output, args.title or f'校合：{args.text.stem}', human, args.pdf, source, found, items,
                 read_tsv(human, quoting=csv.QUOTE_NONE), again=args.again)
    counts = Counter(i.kind for i in items)
    print(f'{len(source.plain)} characters, {len(items)} places: '
          + ', '.join(f'{review.NAMES[k]} {n}' for k, n in counts.items()))
    if noted:
        print(f'{len(noted)} places left out: the text already notes the misprint of the book')
    print(f'review: {(args.output / "index.html").resolve()} -> save as {human}')


def apply(args):
    source = texts.load(args.text)
    rows = read_tsv(args.human, required=('start', 'end', 'before', 'after', 'choice'), optional=False,
                    quoting=csv.QUOTE_NONE)
    edits = {}
    for row in rows:
        if row['choice'] in ('ocr', 'custom') and row['before'] != row['after']:
            edits[int(row['start']), int(row['end'])] = texts.Edit(int(row['start']), int(row['end']),
                                                                 row['before'], row['after'])
    edits = [edits[k] for k in sorted(edits)]
    fixed, record = texts.apply(source, edits), texts.history(source, edits)
    args.output.mkdir(parents=True, exist_ok=True)
    text, log = args.output / args.text.name, args.output / f'{args.text.stem}_作業履歴.txt'
    if text.resolve() == args.text.resolve():
        raise ValueError('OUT is where the original is; give another directory')
    text.write_bytes(fixed)
    log.write_text(record, encoding='utf-8')
    print(f'{len(edits)} corrections: {text}, {log}')
    held = sum(r['choice'] == 'hold' for r in rows)
    if held:
        print(f'{held} places are still on hold')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True)
    p = commands.add_parser('check')
    p.add_argument('text', type=Path)
    p.add_argument('lines', type=Path)
    p.add_argument('pdf', type=Path, help='the PDF the OCR read (its boxes are 300 dpi pixels)')
    p.add_argument('output', type=Path)
    p.add_argument('--pages', help="pages of the book to use, e.g. '12-40'")
    p.add_argument('--sample', type=int, default=20, help='lines without differences to show as well (default 20)')
    p.add_argument('--human', type=Path, help='where the page saves the verdicts (default OUT/kyogo-human.tsv)')
    p.add_argument('--again', type=int, nargs='*', default=(), metavar='START',
                   help='places to look at once more, by the start column of the verdicts')
    p.add_argument('--title')
    p.set_defaults(run=check)
    p = commands.add_parser('apply')
    p.add_argument('text', type=Path)
    p.add_argument('human', type=Path)
    p.add_argument('output', type=Path)
    p.set_defaults(run=apply)
    args = parser.parse_args()
    try:
        args.run(args)
    except (ValueError, OSError) as error:
        sys.exit(f'kyogo: {error}')


if __name__ == '__main__':
    main()
