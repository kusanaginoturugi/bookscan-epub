#!/usr/bin/env python3
"""Put back words that the margin re-read dropped from a line.

Compares the first OCR and the margin re-read in WORK/margin.tsv. Where the
re-read lacks a run of characters that YomiToku or Stockmark-OCR also read
there, the line with the run goes into the column `restored`, which
bookscan.text.margin_text uses first. margin.tsv is left untouched when there
is nothing to restore, so later stages of such a book do not run again.
"""
import argparse
import csv
from pathlib import Path

from bookscan.kyogo.classify import fold
from bookscan.kyogo.readers import load_readers
from bookscan.restore import restore, words
from bookscan.tables import read_tsv, write_tsv


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('work', type=Path, help='work/searchable/SLUG')
    parser.add_argument('--column', default='margin30')
    parser.add_argument('--min-height', type=int, default=400)
    parser.add_argument('--dry-run', action='store_true', help='print the lines without writing margin.tsv')
    args = parser.parse_args()
    path = args.work / 'margin.tsv'
    rows = read_tsv(path, required=('page', 'line_id', 'vertical', 'height', 'saved', args.column), optional=False)
    had = any(row.get('restored') for row in rows)
    pages = {page: words(text) for page, text in load_readers(args.work).items()}
    count = 0
    for row in rows:
        text = None
        if row['vertical'] == '1' and int(row['height']) >= args.min_height and row['saved'] != row[args.column]:
            text = restore(row['saved'], row[args.column], pages.get(int(row['page']), ''), fold)
        row['restored'] = text or ''
        if text:
            count += 1
            print(f'{row["page"]}\t{row["line_id"]}\t{row[args.column]}\t{text}')
    print(f'restored lines: {count}')
    if (count or had) and not args.dry_run:
        before = path.read_bytes()
        columns = list(rows[0])
        write_tsv(path, columns, rows, quoting=csv.QUOTE_MINIMAL)
        if path.read_bytes() != before:
            print(f'updated {path}')


if __name__ == '__main__':
    main()
