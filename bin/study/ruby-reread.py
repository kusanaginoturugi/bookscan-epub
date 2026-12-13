#!/usr/bin/env python3
"""Can NDLOCR-Lite's PARSeq read the rubies better with better crops? A study on the
ruby-bench tasks (work/ruby-bench/SLUG/tasks.tsv): each task's ruby segment is cut again
from the page in several ways and read by each of the three PARSeq models.

  base   : as extract-ruby.py does (300 dpi, the block's width, 2 px above and below)
  pad    : 10 px above and below, 4 px left and right
  sr     : the 2x super-resolved page (work/600dpi/SLUG/sr_x2_c0), same box as pad
  srsharp: sr, binarized (Otsu) to drop the soft gray the upscaler leaves

Prints how many of the gold rubies each crop x model reads, for the kept and changed tasks.

usage: bin/study/ruby-reread.py SLUG SOURCE.pdf [--device cuda]
"""

import argparse
import csv
import importlib.util
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import numpy as np
import pypdfium2
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / 'bin'))
from text_layer_utils import normalize_ruby  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def norm(s):
    return normalize_ruby(s or '').replace('・', '').replace(' ', '').replace('　', '')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('slug')
    parser.add_argument('source')
    parser.add_argument('--device', default='cuda')
    args = parser.parse_args()

    sens = load('sens', ROOT / 'bin/ocr-sensitivity.py')
    work = ROOT / 'work/searchable' / args.slug
    ocr_dir = work / 'ocr'
    stem = sorted(ocr_dir.glob('*.json'))[0].stem.rsplit('_', 1)[0]
    tasks = list(csv.DictReader((ROOT / f'work/ruby-bench/{args.slug}/tasks.tsv').open(), delimiter='\t'))
    doc = pypdfium2.PdfDocument(str(ROOT / 'input/bookscan-downloads' / args.source))
    models = sens.recognizers(args.device)
    sr_dir = ROOT / f'work/600dpi/{args.slug}/sr_x2_c0'

    score = Counter()
    rows = []
    pages = {}
    for t in tasks:
        page, lid, span = t['id'].split('+')[0].split(':')
        page, lid = int(page), int(lid)
        y0, y1 = (int(v) for v in span.split('-'))
        xml = ocr_dir / f'{stem}_{page:03d}.xml'
        if not xml.exists():
            xml = next(ocr_dir.glob(f'{stem}_*{page}.xml'))
        if page not in pages:
            img = np.array(doc[page - 1].render(scale=300 / 72).to_pil().convert('RGB'))
            sr_path = sr_dir / f'p{page:03d}.png'
            sr = np.array(Image.open(sr_path).convert('RGB')) if sr_path.exists() else None
            pages = {page: (img, sr)}
        img, sr = pages[page]
        lines = sens.load_lines(xml)
        ln = lines[lid]
        # the ruby block right of the line that holds this segment (as extract-ruby.py picks it)
        block = None
        for b in ET.parse(xml).iter('BLOCK'):
            if b.get('TYPE') != 'ルビ':
                continue
            bx, by, bw, bh = (int(b.get(k)) for k in ('X', 'Y', 'WIDTH', 'HEIGHT'))
            if by <= y0 and y1 <= by + bh and -15 <= bx - (ln['x'] + ln['w']) <= 45:
                block = (bx, bw)
                break
        if not block:
            continue
        bx, bw = block
        gold = norm(t['gold'].split('《')[1].rstrip('》')) if '《' in t['gold'] else ''
        crops = {
            'base': img[max(0, y0 - 2):y1 + 2, bx:bx + bw],
            'pad': img[max(0, y0 - 10):y1 + 10, max(0, bx - 4):bx + bw + 4],
        }
        if sr is not None:
            fx, fy = sr.shape[1] / img.shape[1], sr.shape[0] / img.shape[0]
            c = sr[max(0, int((y0 - 10) * fy)):int((y1 + 10) * fy), max(0, int((bx - 4) * fx)):int((bx + bw + 4) * fx)]
            crops['sr'] = c
            g = c.mean(axis=2)
            thr = np.percentile(g, 50) if g.size else 128
            # Otsu threshold
            hist = np.bincount(g.astype(np.uint8).ravel(), minlength=256).astype(float)
            w = np.cumsum(hist)
            m = np.cumsum(hist * np.arange(256))
            with np.errstate(divide='ignore', invalid='ignore'):
                between = (m[-1] * w - m * w[-1]) ** 2 / (w * (w[-1] - w))
            thr = int(np.nanargmax(between)) if np.isfinite(between).any() else thr
            bw_img = np.where(g > thr, 255, 0).astype(np.uint8)
            crops['srsharp'] = np.stack([bw_img] * 3, axis=2)
        reads = {}
        for cname, c in crops.items():
            if not c.size:
                continue
            for mi, model in enumerate(models):
                txt = model.read(np.ascontiguousarray(c)).strip()
                reads[f'{cname}/m{mi}'] = txt
                score[t['kind'], f'{cname}/m{mi}'] += norm(txt) == gold
        # majority of the nine readings
        votes = Counter(norm(v) for v in reads.values() if norm(v))
        if votes:
            score[t['kind'], 'vote'] += votes.most_common(1)[0][0] == gold
        score[t['kind'], 'raw_ocr'] += norm(t['raw_ocr']) == gold
        score[t['kind'], 'n'] += 1
        rows.append([t['id'], t['kind'], gold, t['raw_ocr']] + [reads.get(k, '') for k in sorted(reads)])
    keys = sorted({k for _, k in score if k != 'n'})
    print(f'{"crop/model":14} {"kept":>8} {"changed":>8}')
    for k in keys:
        print(f'{k:14} {score["kept", k]:>4}/{score["kept", "n"]} {score["changed", k]:>4}/{score["changed", "n"]}')
    out = ROOT / f'work/ruby-bench/{args.slug}/reread.tsv'
    with out.open('w', newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(['id', 'kind', 'gold', 'raw_ocr'] + sorted(reads))
        w.writerows(rows)
    print(f'-> {out}')


if __name__ == '__main__':
    main()
