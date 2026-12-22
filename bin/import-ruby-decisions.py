#!/usr/bin/env python3
"""Keep a book's ruby decisions (a person's and the models') tied to places in the text.

The review pages write ruby-human.tsv and claude-ruby-index.py writes ruby-claude.tsv, both
keyed by the id of an OCR ruby block in ruby-aligned.tsv. Those ids follow align-ruby.py:
split blocks get +1, joined ones vanish, so a fix made today points elsewhere after the
aligner changes. This script copies each decision into ruby-decisions.tsv together with
the place it was made for (page, line, char_pos, and the base the machine had there),
and keeps that place as long as the decision itself does not change.

ruby-decisions.tsv columns:
  source   human | model
  src_id   the block id the decision was made on (a record of where it came from)
  choice   set (put this ruby on this base) | drop (no ruby from this block) |
           confirm (checked; base and ruby, if given, are what the person saw kept)
  page, line_id, char_pos   where the block sat
  mbase    the base the machine had for the block (empty for a block joined to another)
  base, ruby, tail          the decision's ruby (tail: characters of the base on the next line)

A ruby the OCR has no block for goes into ruby-human.tsv as choice "add", with the id
add:PAGE:LINE_ID:CHAR_POS (CHAR_POS counts from 0 in the line's text).

usage: import-ruby-decisions.py work/epub/SLUG
"""

import argparse
import re
import sys
from pathlib import Path

from bookscan.tables import read_tsv, write_tsv, RUBY_ALIGNED, RUBY_DECISIONS

COLS = RUBY_DECISIONS
CHOICE = {'add': 'set', 'fix': 'set', 'custom': 'set', 'drop': 'drop', 'ok': 'confirm', 'keep': 'confirm'}
ADDED = re.compile(r'add:(\d+):(\d+):(\d+)')


def signature(d):
    return (d['choice'], d.get('base') or '', d.get('ruby') or '', str(d.get('tail') or '0'))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('epub_dir', type=Path, help='work/epub/SLUG')
    args = parser.parse_args()

    aligned = args.epub_dir / 'ruby-aligned.tsv'
    if not aligned.is_file():
        sys.exit(f'missing {aligned}')
    try:
        rows = {r['id']: r for r in read_tsv(aligned, required=RUBY_ALIGNED, optional=False)}
    except ValueError as error:
        sys.exit(str(error))
    path = args.epub_dir / 'ruby-decisions.tsv'
    old = {(d['source'], d['src_id']): d for d in read_tsv(path, required=COLS)}

    out, kept, added, orphans = [], 0, 0, []
    for source, name in (('human', 'ruby-human.tsv'), ('model', 'ruby-claude.tsv')):
        latest = {h['id']: h for h in read_tsv(args.epub_dir / name, required=('id', 'choice'))}   # a later row wins
        for h in latest.values():
            choice = CHOICE.get(h.get('choice', ''))
            if not choice:
                continue
            d = {'source': source, 'src_id': h['id'], 'choice': choice,
                 'base': '' if choice == 'drop' else (h.get('base') or ''),
                 'ruby': '' if choice == 'drop' else (h.get('ruby') or ''),
                 'tail': h.get('tail') or '0'}
            if choice == 'confirm' and h['choice'] == 'ok':
                d['base'] = d['ruby'] = ''     # "ok" only marks the place checked
            prev = old.get((source, h['id']))
            if prev and signature(prev) == signature(d):
                out.append(prev)               # same decision: keep the place it was made for
                kept += 1
                continue
            r = rows.get(h['id'])
            m = ADDED.fullmatch(h['id'])
            if h['choice'] == 'add' and m:
                r = dict(zip(('page', 'line_id', 'char_pos'), m.groups()))
            if not r:
                orphans.append(f'{source} {h["id"]} {h.get("choice")} {h.get("base")}《{h.get("ruby")}》')
                if prev:
                    out.append(prev)
                continue
            d.update(page=r['page'], line_id=r['line_id'], char_pos=r['char_pos'],
                     mbase='' if r.get('merged_into') else (r.get('base') or ''))
            out.append(d)
            added += 1

    write_tsv(path, COLS, out)
    print(f'{path}: {len(out)} decisions ({kept} kept, {added} placed now)')
    if orphans:
        print(f'warning: {len(orphans)} decision(s) on blocks not in ruby-aligned.tsv:')
        for o in orphans:
            print(f'  {o}')


if __name__ == '__main__':
    main()
