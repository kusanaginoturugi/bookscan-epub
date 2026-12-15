#!/usr/bin/env python3
"""Proofread a random sample of lines and score each stage of the text layer.

Without a full correct text there is no success rate, but a random sample is
enough to estimate one: a person picks, for each sampled line, the reading
that matches the page image (or types it), and --score reports the character
error rate of every stage on those lines (raw NDL, margin re-read, YomiToku,
rules, LLM/human corrections, final) with a bootstrap 95% interval.

The stages come from rebuild-text-layer.py --dump-lines (work/searchable/SLUG/lines.tsv).
"""

import argparse
from bookscan.review.common import ReviewContext
from bookscan.review.proofread import render as render_review
import csv
import difflib
import importlib.util
import json
import os
import random
import re
import statistics
import sys
from pathlib import Path

import pypdfium2

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from bookscan.tables import read_tsv
from bookscan.text import catalog_pages, parse_pages  # noqa: E402

STAGES = [('raw', 'NDLの生の読み'), ('margin', 'NDL（余白つき再認識）'), ('yomitoku', 'YomiToku'),
          ('rules', '規則で補正'), ('judged', '判断モデル・人の判定'), ('final', '完成（引用符の組み直しなど）')]
from bookscan.review.proofread import FONT
from bookscan.text import bare


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def distance(a, b):
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def low_margin_positions(pdf_path, ocr_dir, ocr_stem, picked, threshold=1.0):
    """{row_id: {pos_in_bare_final: (alt_char, margin)}} for chars where PARSeq's
    top-1/top-2 log-prob gap is below threshold (CPU, ~5s for 200 lines)."""
    if not ocr_dir or not ocr_stem:
        return {}
    import numpy as np
    sensitivity = load_module('ocr_sensitivity_pr', ROOT / 'ocr-sensitivity.py')
    models = sensitivity.recognizers('cpu')
    IGNORE = set(' 　"<>-―ー・、。「」『』（）()')
    by_page = {}
    for row in picked:
        by_page.setdefault(int(row['page']), []).append(row)
    result = {}
    document = pypdfium2.PdfDocument(str(pdf_path))
    for page, rows in sorted(by_page.items()):
        xml = ocr_dir / f'{ocr_stem}_{page:05}.xml'
        if not xml.exists():
            continue
        xml_lines = sensitivity.load_lines(xml)
        pimg = np.array(document[page - 1].render(scale=300 / 72).to_pil().convert('RGB'))
        for row in rows:
            lid = int(row['line_id'])
            if lid >= len(xml_lines):
                continue
            line = xml_lines[lid]
            tight = sensitivity.crop(pimg, line['x'], line['y'], line['w'], line['h'])
            if not tight.size:
                continue
            padded = sensitivity.pad_to_width(tight, tight.shape[1] + 30) if line['h'] > line['w'] and line['h'] >= 400 else tight
            cnt = line['count']
            # Mirror vendor/ndlocr-lite/src/ocr.py process_cascade: PRED_CHAR_CNT is tier 3 (30), 2 (50), else 100.
            tier = 0 if cnt == 3 else (1 if cnt == 2 else 2)
            while True:
                model = models[tier]
                logits = model.session.run(model.output_names, {model.input_names[0]: model.preprocess(padded)})[0][0]
                indices = logits.argmax(axis=1)
                stop = np.where(indices == 0)[0]
                n = int(stop[0]) if stop.size else len(indices)
                if tier == 0 and n >= 25:
                    tier = 1
                    continue
                if tier == 1 and n >= 45:
                    tier = 2
                    continue
                break
            if n == 0:
                continue
            logp = logits[:n] - np.logaddexp.reduce(logits[:n], axis=1, keepdims=True)
            part = np.argpartition(logp, -2, axis=1)[:, -2:]
            read_chars, raw_low = [], {}
            for pos in range(n):
                c1, c2 = int(part[pos, 0]), int(part[pos, 1])
                if logp[pos, c2] > logp[pos, c1]:
                    c1, c2 = c2, c1
                if c1 == 0:
                    continue
                ch1 = model.charlist[c1 - 1]
                idx_r = len(read_chars)
                read_chars.append(ch1)
                if c2 > 0:
                    ch2 = model.charlist[c2 - 1]
                    m = float(logp[pos, c1] - logp[pos, c2])
                    if m < threshold and ch1 not in IGNORE and ch2 not in IGNORE:
                        raw_low[idx_r] = (ch2, m)
            if not raw_low:
                continue
            read_bare = bare(''.join(read_chars))
            # Map non-space positions from read_chars to read_bare, then align to bare(final)
            nonspace = {}
            bidx = 0
            for idx_r, ch in enumerate(read_chars):
                if not ch.isspace():
                    if idx_r in raw_low:
                        nonspace[bidx] = raw_low[idx_r]
                    bidx += 1
            final_bare = bare(row['final'])
            mapped = {}
            for a, b, size in difflib.SequenceMatcher(None, read_bare, final_bare, autojunk=False).get_matching_blocks():
                for k in range(size):
                    if a + k in nonspace:
                        mapped[b + k] = nonspace[a + k]
            if mapped:
                result[row['id']] = mapped
    document.close()
    return result


def sample(args):
    judge = load_module('judge', ROOT / 'judge-ocr-disagreements.py')
    rows = [r for r in read_tsv(args.lines) if r['vertical'] == '1']
    skip = parse_pages(args.skip_pages) | (catalog_pages(args.ocr_dir, args.ocr_stem) if args.ocr_dir else set())
    for row in rows:
        row['box'] = tuple(float(v) for v in row['box'].split(','))
    widths = statistics.median(r['box'][2] - r['box'][0] for r in rows)
    # Body lines only: ruby is narrow, and very short lines say little.
    eligible = [r for r in rows if int(r['page']) not in skip and len(bare(r['final'])) >= 4
                and r['box'][2] - r['box'][0] >= 0.6 * widths]
    kept = [r['id'] for r in read_tsv(args.output / 'sample.tsv')]
    if kept and not args.resample:
        # A sample once drawn stays, so proofread lines keep their truth when the
        # text changes after more verdicts; only the stage readings are refreshed.
        by_id = {f'{r["page"]}:{r["line_id"]}': r for r in rows}
        missing = [i for i in kept if i not in by_id]
        if missing:
            raise SystemExit(f'sampled lines not in {args.lines}: {missing[:5]} (OCR changed? use --resample)')
        picked = [by_id[i] for i in kept]
    else:
        picked = sorted(random.Random(args.seed).sample(eligible, min(args.count, len(eligible))),
                        key=lambda r: (int(r['page']), int(r['line_id'])))
    yomitoku = judge.load_yomitoku(args.yomitoku_dir)
    for row in picked:
        words = [text for box, text in yomitoku.get(int(row['page']), []) if judge.iou(row['box'], box) > 0.5]
        row['yomitoku'] = words[0] if len(words) == 1 else ''
        row['id'] = f'{row["page"]}:{row["line_id"]}'
    return picked, len(eligible)


def build(args):
    picked, eligible = sample(args)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / 'sample.tsv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, ['id', 'page', 'line_id'] + [s for s, _ in STAGES], delimiter='\t',
                                lineterminator='\n', extrasaction='ignore')
        writer.writeheader()
        writer.writerows(picked)
    images = args.output / 'img'
    images.mkdir(exist_ok=True)
    document = pypdfium2.PdfDocument(str(args.pdf))
    rendered = {}
    for n, row in enumerate(picked):
        page = int(row['page'])
        if page not in rendered:
            rendered = {page: document[page - 1].render(scale=300 / 72).to_pil().convert('L')}
        image = rendered[page]
        x0, y0, x1, y1 = row['box']
        per = (y1 - y0) / max(len(bare(row['final'])), 1)
        crop = image.crop((int(max(0, x0 - 10)), int(max(0, y0 - per * 0.3)),
                           int(min(image.width, x1 + 10)), int(min(image.height, y1 + per * 0.3))))
        scale = FONT / per
        crop.resize((max(1, int(crop.width * scale)), max(1, int(crop.height * scale)))).save(
            images / f'{n}.jpg', quality=88)
    document.close()

    low_maps = low_margin_positions(args.pdf, args.ocr_dir, args.ocr_stem, picked)
    human = {r['id']: r for r in read_tsv(args.human)}
    page = render_review(ReviewContext(args.title, args.output, args.human),
                         picked=picked, eligible=eligible, seed=args.seed, human=human, low_maps=low_maps)
    (args.output / 'index.html').write_text(page, encoding='utf-8')
    print(f'{len(picked)} lines sampled from {eligible} body lines (seed {args.seed}); '
          f'review: {(args.output / "index.html").resolve()} -> save as {args.human}')


def score(args):
    rows = {r['id']: r for r in read_tsv(args.output / 'sample.tsv')}
    truth = {r['id']: r['truth'] for r in read_tsv(args.human) if r['choice'] != 'skip' and r['id'] in rows}
    skipped = sum(r['choice'] == 'skip' for r in read_tsv(args.human))
    print(f'{len(truth)} proofread lines ({sum(len(t) for t in truth.values())} characters), '
          f'{skipped} excluded, {len(rows) - len(truth) - skipped} not yet proofread')
    ids = sorted(truth)
    series = [(label, {i: rows[i][stage] for i in ids}) for stage, label in STAGES]
    if args.machine_lines:
        # The same pipeline rebuilt without any human verdict or choice.
        machine = {f'{r["page"]}:{r["line_id"]}': r for r in read_tsv(args.machine_lines)}
        for stage, label in STAGES:
            if stage in ('rules', 'judged', 'final'):
                series.append((f'人の判定なし: {label}', {i: machine[i][stage] for i in ids}))
    rng = random.Random(0)
    print('stage\tlines\terrors\tchars\tcharacters right\tlines right\tper 10,000 chars (95%)')
    for label, texts in series:
        per_line = [(distance(bare(texts[i]), truth[i]), len(truth[i])) for i in ids if texts[i]]
        if not per_line:
            continue
        errors, chars = sum(e for e, _ in per_line), sum(c for _, c in per_line)
        rates = []
        for _ in range(2000):
            pick = [per_line[rng.randrange(len(per_line))] for _ in per_line]
            rates.append(sum(e for e, _ in pick) / max(sum(c for _, c in pick), 1) * 10000)
        rates.sort()
        # With no errors the resampled interval collapses to 0; give the rule-of-three
        # upper bound (95%: fewer than 3 / n) instead.
        interval = (f'{rates[50]:.1f}–{rates[1949]:.1f}' if errors else
                    f'0–{3 / chars * 10000:.1f}、行では{len(per_line)}行中0で上限{3 / len(per_line):.1%}')
        right = sum(e == 0 for e, _ in per_line)
        print(f'{label}\t{len(per_line)}\t{errors}\t{chars}\t{1 - errors / chars:.2%}\t'
              f'{right}/{len(per_line)} ({right / len(per_line):.1%})\t{errors / chars * 10000:.1f} ({interval})')
    for label, texts in [s for s in series if s[0].endswith(STAGES[-1][1])]:
        wrong = [i for i in ids if bare(texts[i]) != truth[i]]
        if wrong:
            print(f'\nlines {label} still gets wrong:')
            for i in wrong:
                print(f'  {i}\t{bare(texts[i])}\n  {"":{len(i)}}\t{truth[i]}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('pdf', type=Path, help='original PDF (the OCR boxes are in its 300 dpi pixels)')
    parser.add_argument('lines', type=Path, help='TSV from rebuild-text-layer.py --dump-lines')
    parser.add_argument('yomitoku_dir', type=Path)
    parser.add_argument('output', type=Path, help='review directory (index.html, sample.tsv, img/)')
    parser.add_argument('--human', type=Path, help='TSV saved from the page (id, page, line_id, choice, truth)')
    parser.add_argument('--count', type=int, default=200)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--resample', action='store_true',
                        help='draw a new sample even if OUTPUT/sample.tsv exists (proofread lines are lost)')
    parser.add_argument('--ocr-dir', type=Path, help='with --ocr-stem, leave out back-matter catalog pages')
    parser.add_argument('--ocr-stem')
    parser.add_argument('--skip-pages', help="pages left out, e.g. '1-6,312-322'")
    parser.add_argument('--machine-lines', type=Path,
                        help='with --score, also score a --dump-lines TSV of the same book rebuilt without '
                             'human verdicts (machine processing only)')
    parser.add_argument('--score', action='store_true', help='score the stages against --human instead of building')
    parser.add_argument('--title', default='抜き取り検査')
    args = parser.parse_args()
    if args.score:
        if not args.human:
            parser.error('--score needs --human')
        score(args)
    else:
        build(args)


if __name__ == '__main__':
    main()
