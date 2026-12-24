#!/usr/bin/env python3
"""Mix known mistakes into a published text and count how many kyogo shows.

The published text is taken as right. Mistakes are put into its plain body only
(no ruby, no notes), so this measures the alignment and the ordering, not apply.
A mistake counts as shown when an item covers it, and as buried when only a
grouped old/new pair does. Places in the last section of the page (backed: another
engine reads what the input has) are counted apart from the noise and from shown. "noise" is what kyogo shows for the untouched text:
OCR misreadings, plus real differences between the text and the book.

usage: bin/study/kyogo-bench.py TEXT lines.tsv [--pages 12-40] [--count 60] [--seeds 5]
"""
import argparse
from collections import Counter
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bookscan.kyogo import source as texts
from bookscan.kyogo.align import align
from bookscan.kyogo.classify import ALIKE, NEW, OLD, classify
from bookscan.kyogo.readers import load_readers
from bookscan.tables import read_tsv
from bookscan.text import parse_pages

VOICE = {a: b for a, b in zip('かきくけこさしすせそたちつてとはひふへほバビブベボ', 'がぎぐげござじずぜぞだぢづでどばびぶべぼパピプペポ')}
VOICE |= {b: a for a, b in VOICE.items()}
LOOK = {c: [x for x in group if x != c] for group in ALIKE for c in group}
FORM = dict(zip(OLD, NEW)) | dict(zip(NEW, OLD))
KINDS = ('look-alike', 'voicing', 'old/new form', 'other kanji', 'missing', 'doubled')


def spoil(plain, count, rng):
    """(text, [(kind, start, end)]) with the mistakes at least 12 characters apart."""
    kanji = [c for c in plain if '一' <= c <= '鿿']
    places = {'look-alike': [i for i, c in enumerate(plain) if c in LOOK],
              'voicing': [i for i, c in enumerate(plain) if c in VOICE],
              'old/new form': [i for i, c in enumerate(plain) if c in FORM],
              'other kanji': [i for i, c in enumerate(plain) if '一' <= c <= '鿿'],
              'missing': [i for i in range(1, len(plain)) if plain[i] != plain[i - 1]],
              'doubled': list(range(len(plain)))}
    chosen = {}
    for n in range(count):
        kind = KINDS[n % len(KINDS)]
        free = [i for i in places[kind] if not any(abs(i - j) < 12 for j in chosen)]
        if free:
            chosen[rng.choice(free)] = kind
    out, marks, last = [], [], 0
    size = 0
    for i, kind in sorted(chosen.items()):
        out.append(plain[last:i])
        size += i - last
        c = plain[i]
        new = {'look-alike': lambda: rng.choice(LOOK[c]), 'voicing': lambda: VOICE[c], 'old/new form': lambda: FORM[c],
               'other kanji': lambda: rng.choice([k for k in kanji if k != c]), 'missing': lambda: '', 'doubled': lambda: c + c}[kind]()
        marks.append((kind, size, size + len(new)))
        out.append(new)
        size += len(new)
        last = i + 1
    out.append(plain[last:])
    return ''.join(out), marks


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('text', type=Path)
    parser.add_argument('lines', type=Path)
    parser.add_argument('--pages')
    parser.add_argument('--count', type=int, default=60)
    parser.add_argument('--seeds', type=int, default=5)
    parser.add_argument('--show', action='store_true', help='list the noise and the mistakes that were missed')
    args = parser.parse_args()
    plain = texts.load(args.text).plain
    rows = read_tsv(args.lines, optional=False)
    pages = parse_pages(args.pages) if args.pages else None
    readers = load_readers(args.lines.parent)
    items = classify(align(plain, rows, pages), plain, readers=readers)
    main_items = [i for i in items if i.kind != 'backed']
    print(f'{len(plain)} characters; untouched text: {len(main_items)} places, '
          f'{len(main_items) / len(plain) * 1000:.2f} per 1,000, and {len(items) - len(main_items)} backed')
    for kind, n in Counter(i.kind for i in items).items():
        print(f'  {kind}\t{n}')
    if args.show:
        for i in items:
            print(f'    {i.kind}\t{plain[max(0, i.start - 8):i.start]}[{i.input}|{i.ocr}]{plain[i.end:i.end + 8]}\t{i.refs[0]}\t{i.note}')
    total, shown, late, buried = Counter(), Counter(), Counter(), Counter()
    for seed in range(args.seeds):
        text, marks = spoil(plain, args.count, random.Random(seed))
        found = classify(align(text, rows, pages), text, readers=readers)
        for kind, a, b in marks:
            total[kind] += 1
            hit = [i for i in found if i.start <= max(b - 1, a) and max(i.end, i.start + 1) > a]
            # A doubled or dropped character may be reported on its twin next door.
            near = [i for i in found if kind in ('missing', 'doubled') and i.start <= b + 1 and i.end >= a - 1]
            if any(i.kind != 'backed' for i in hit + near):
                shown[kind] += 1
            elif hit or near:
                late[kind] += 1
                if args.show:
                    print(f'  backed (seed {seed}) {kind}\t{text[max(0, a - 10):a]}[{text[a:b]}]{text[b:b + 10]}')
            elif any(x <= a < y for i in found for x, y in i.same):
                buried[kind] += 1
            elif args.show:
                print(f'  missed (seed {seed}) {kind}\t{text[max(0, a - 10):a]}[{text[a:b]}]{text[b:b + 10]}')
    print('kind\tmixed in\tshown\tonly as backed\tburied in a group')
    for kind in KINDS:
        if total[kind]:
            print(f'{kind}\t{total[kind]}\t{shown[kind]} ({shown[kind] / total[kind]:.1%})\t{late[kind]}\t{buried[kind]}')
    print(f'all\t{sum(total.values())}\t{sum(shown.values())} ({sum(shown.values()) / sum(total.values()):.1%})\t{sum(late.values())}\t{sum(buried.values())}')


if __name__ == '__main__':
    main()
