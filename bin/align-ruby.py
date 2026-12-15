#!/usr/bin/env python3
"""Realign the ruby blocks of ruby.tsv on the kanji of the text with a dictionary.

extract-ruby.py cuts a ruby column wherever the ink has a gap, so one word's ruby can
come in two blocks (状況: じよう + きよう), over a line break (今｜日: きよ｜う), or two
words' ruby in one block (天井を仰: てんじようあお); and it places each block by the
line's average character height. Here runs of neighbouring blocks (the first blocks of
the next line too) are joined, and when their reading is a reading of a run of kanji
near them, that run is the base. Readings come from SudachiPy: the word in its
sentence (盗み聞き → 盗《ぬす》 by the kana between the kanji), every reading the
dictionary has for the run (他: ほか, た), and readings of its parts put together
(操脚兵: そう+きやく+へい). A block left unmatched keeps the local LLM's answer of
ruby.tsv.

Writes RUBY_TSV's columns plus:
  tail         the base goes on for this many characters at the head of the next line
  merged_into  the block is part of the ruby of that block id (prints nothing itself)
  method       dict (the OCR'd reading), dict-voicing (the dictionary's reading of a
               whole word where the OCR read only another voicing mark), dict-split
               (a second ruby cut from a block), merged, duplicate (a block of an
               earlier extraction under a matched one), llm (the answer of ruby.tsv)
"""

import argparse
import csv
import importlib.util
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from sudachipy import Dictionary, SplitMode

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'bin'))
from bookscan.tables import LINES, read_tsv
from bookscan.text import normalize_ruby, ruby_script  # noqa: E402

OUT_COLS = ['id', 'page', 'line_id', 'y0', 'y1', 'char_pos', 'raw_ruby', 'snippet', 'base', 'ruby',
            'tail', 'merged_into', 'method']
KANJI = re.compile(r'[一-鿿々〆]')
HIRA = re.compile(r'[ぁ-ゖ]')
KANA = re.compile(r'[^ぁ-ゖァ-ヺー・]')
LATIN = re.compile(r'[A-Za-z0-9０-９][A-Za-z0-9０-９]*(?:[-‐―—─ー][A-Za-z0-9０-９]+)*')
MAX_RUN = 4        # blocks joined into one ruby
MAX_BASE = 6       # kanji in one base
MAX_READINGS = 400
RUBY_KANA_PX = 15  # height of one ruby kana at 300 dpi
SLACK = 1.5        # characters a block may sit off its base
VOICED = str.maketrans('がぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽゔ',
                       'かきくけこさしすせそたちつてとはひふへほはひふへほう')
# Single katakana easily confused with hiragana/kanji by OCR when matched to a dictionary reading.
_AMBIG_KATA_1 = set('カヘベペニロ')

DICT = Dictionary()
TOKENIZER = DICT.create()


def hira(s):
    return ''.join(chr(ord(c) - 0x60) if 'ァ' <= c <= 'ヶ' else c for c in s)


def kata(s):
    return ''.join(chr(ord(c) + 0x60) if 'ぁ' <= c <= 'ゖ' else c for c in s)


def key(s):
    """Compare readings: hiragana, full-size kana, no middle dots or spaces."""
    return normalize_ruby(hira(s)).replace('・', '')


def unvoiced(s):
    return s.translate(VOICED)


@lru_cache(maxsize=None)
def lookup(surface):
    try:
        # sorted: set order changes with the hash seed, and readings() keeps only the first
        # MAX_READINGS combinations, so an unordered set made the output differ run to run.
        return tuple(sorted({key(m.reading_form()) for m in DICT.lookup(surface)}))
    except Exception:
        return ()


@lru_cache(maxsize=None)
def readings(surface):
    """{reading: whole} for a run of kanji: whole=True for a reading of the run as one
    word, False for readings of its parts put together."""
    out = {r: True for r in lookup(surface) if r and r != '、'}
    if len(surface) > 1:
        for s in range(1, len(surface)):
            for left in readings(surface[:s]):
                for right in readings(surface[s:]):
                    out.setdefault(left + right, False)
                    if len(out) >= MAX_READINGS:
                        return out
    return out


def context_readings(text):
    """{(a, b): reading} for the kanji runs of the words of text in their sentence: the
    kana between the kanji of a word anchor its reading (盗み聞き/ぬすみぎき: 盗=ぬす)."""
    out = {}
    for m in TOKENIZER.tokenize(text, SplitMode.A):
        surf, rd, a = m.surface(), key(m.reading_form()), m.begin()
        if not KANJI.search(surf):
            continue
        parts = re.findall(r'[一-鿿々〆]+|[^一-鿿々〆]+', surf)
        pattern = ''.join('(.+?)' if KANJI.match(p) else '(' + re.escape(key(p)) + ')' for p in parts)
        hit = re.fullmatch(pattern, rd)
        if not hit:
            continue
        pos = a
        for p, g in zip(parts, hit.groups()):
            if KANJI.match(p):
                out[(pos, pos + len(p))] = g
            pos += len(p)
    return out


class Line:
    """The text a line's blocks can sit on: the line, and the next line when a word may
    run over the break."""

    def __init__(self, text, n_line):
        self.text, self.n_line = text, n_line
        self.ctx = context_readings(text)

    def candidates(self, c0, c1):
        """(a, b, reading, whole) for runs of kanji near characters c0..c1."""
        out = []
        lo, hi = max(0, int(c0 - SLACK - MAX_BASE)), min(len(self.text), int(c1 + SLACK) + 1)
        for a in range(lo, min(hi, self.n_line)):
            if not KANJI.match(self.text[a]):
                continue
            for b in range(a + 1, min(len(self.text), a + MAX_BASE) + 1):
                if not KANJI.match(self.text[b - 1]):
                    break
                if c1 < a - SLACK or c0 > b + SLACK:
                    continue
                rds = dict(readings(self.text[a:b]))
                if (a, b) in self.ctx:
                    rds[self.ctx[(a, b)]] = True
                for rd, whole in rds.items():
                    out.append((a, b, rd, whole))
        return out


def match(line, reading, c0, c1):
    """Best (score, a, b, dict_reading, exact) for a reading on characters c0..c1."""
    best = None
    for a, b, rd, whole in line.candidates(c0, c1):
        exact = rd == reading
        if not exact and not (whole and len(rd) == len(reading) and unvoiced(rd) == unvoiced(reading)):
            continue
        if b - a > len(reading):          # more kanji than kana
            continue
        dist = abs(a - c0) + abs(b - c1)
        score = (exact, -round(dist), whole, b - a)
        if best is None or score > best[0]:
            best = (score, a, b, rd, exact)
    return best


class Reader:
    """Read a ruby column again over a given height with NDLOCR-Lite's three recognizers,
    taking the reading most of them give."""

    def __init__(self, work_dir, source, device):
        spec = importlib.util.spec_from_file_location('ocr_sensitivity', ROOT / 'bin/ocr-sensitivity.py')
        self.ocr = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.ocr)
        self.ocr_dir = work_dir / 'ocr'
        self.stem = sorted(self.ocr_dir.glob('*.json'))[0].stem.rsplit('_', 1)[0]
        self.pdf = ROOT / 'input/bookscan-downloads' / source
        self.device, self.models, self.doc, self.page, self.img, self.blocks = device, None, None, None, None, []

    def read(self, ln, y0, y1):
        import numpy as np
        import pypdfium2
        if self.page != ln['page']:
            if self.doc is None:
                self.doc = pypdfium2.PdfDocument(str(self.pdf))
            self.page = ln['page']
            self.img = np.array(self.doc[self.page - 1].render(scale=300 / 72).to_pil().convert('RGB'))
            xml = self.ocr_dir / f'{self.stem}_{self.page:05d}.xml'
            self.blocks = [tuple(int(b.get(k)) for k in ('X', 'Y', 'WIDTH', 'HEIGHT'))
                           for b in ET.parse(xml).iter('BLOCK') if b.get('TYPE') == 'ルビ'] if xml.exists() else []
        block = next((b for b in self.blocks if -15 <= b[0] - ln['x1'] <= 45
                      and min(y1, b[1] + b[3]) - max(y0, b[1]) > 0), None)
        if block is None:
            return ''
        if self.models is None:
            self.models = self.ocr.recognizers(self.device)
        y0, y1 = max(y0, block[1]), min(y1, block[1] + block[3])
        crop = self.ocr.crop(self.img, block[0] - 2, y0 - 4, block[2] + 4, y1 - y0 + 8)
        reads = [normalize_ruby(KANA.sub('', m.read(crop))) for m in self.models]
        reads = [r for r in reads if r]
        if not reads:
            return ''
        top, n = Counter(reads).most_common(1)[0]
        return top if n > 1 else reads[0]


def fallback(line, r, c0, c1):
    """[(a, b, ruby, method)] for a block no reading of the dictionary fits as it was read."""
    text = line.text
    raw = normalize_ruby(r['kana'])
    reading = key(raw)
    if not reading:
        return None
    # One block over two words' ruby (天井を仰: てんじようあお); the second word may have
    # no reading in the dictionary (鼠の齧: ねずみ + かじ): it takes the rest.
    if len(raw) + len(re.findall(r'[A-Za-z]', r['raw_ruby'])) < 0.7 * len(r['raw_ruby']):  # ふつうなんには……
        return None
    for s in range(len(reading) - 1, 0, -1):
        cut = c0 + (c1 - c0) * s / len(reading)
        m1 = match(line, reading[:s], c0, cut)
        if not (m1 and m1[4]):
            continue
        m2 = match(line, reading[s:], cut, c1)
        if m2 and m2[4] and m1[2] <= m2[1]:
            a2, b2, method = m2[1], m2[2], 'dict-split'
        else:
            a2 = m1[2]
            while a2 < len(text) and a2 - m1[2] < 3 and HIRA.match(text[a2]):
                a2 += 1
            b2 = a2
            while b2 < len(text) and KANJI.match(text[b2]) and b2 - a2 < len(reading) - s:
                b2 += 1
            if a2 == m1[2] or b2 == a2 or a2 > c1 + SLACK:
                continue
            method = 'dict-split-rest'
        if m2 is not None and m2[4] or method == 'dict-split-rest':
            if all(HIRA.match(ch) for ch in text[m1[2]:a2]) and a2 - m1[2] <= 3:
                return [(m1[1], m1[2], raw[:s], 'dict'), (a2, b2, raw[s:], method)]
    # The OCR read more kana than the block can hold (振《ふる》 in a block one kana high).
    fits = max(1, round((int(r['y1']) - int(r['y0'])) / RUBY_KANA_PX))
    if len(reading) > fits:
        m = match(line, reading[:fits], c0, c1)
        if m and m[4]:
            return [(m[1], m[2], raw[:fits], 'dict-fit')]
    # One kana misread (床《やか》 for ゆか): a whole word right under the block whose
    # reading differs in that kana only.
    near = []
    for a, b, rd, whole in line.candidates(c0, c1):
        if (whole and len(rd) == len(reading) >= 2 and abs(a - c0) + abs(b - c1) <= 2.5
                and sum(x != y for x, y in zip(rd, reading)) == 1):
            near.append((a, b, rd))
    if len({n for n in near}) == 1:
        a, b, rd = near[0]
        return [(a, b, rd if HIRA.search(raw) else kata(rd), 'dict-fuzzy')]
    # Katakana ruby the local LLM could not place (手動《マニユアル》): the kanji under it.
    if not r.get('base') and not HIRA.search(raw) and len(raw) >= 2:
        best = None
        for a in range(line.n_line):
            if not KANJI.match(text[a]) or (a and KANJI.match(text[a - 1])):
                continue
            b = a
            while b < line.n_line and KANJI.match(text[b]):
                b += 1
            overlap = min(b, c1 + 0.5) - max(a, c0 - 0.5)
            if overlap > 0 and (best is None or overlap > best[0]):
                best = (overlap, a, b)
        if best:
            full = normalize_ruby(re.sub(r'[^ァ-ヺー・A-Za-z]', '', r['raw_ruby'])).strip('・')
            return [(best[1], best[2], full.translate(FULL_WIDTH), 'span')]
    return None


FULL_WIDTH = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz',
                           'ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ')


def numeral(text, a, b):
    """Digits that count a kanji word (33型汎用《Ｄシエル》): its ruby is the word's."""
    return text[a:b].isdigit() and b < len(text) and bool(KANJI.match(text[b]))


def run_under(text, c0, c1, chars):
    """(a, b) of the run of chars overlapping characters c0..c1 the most, or None."""
    best = None
    a = 0
    while a < len(text):
        if not chars.match(text[a]):
            a += 1
            continue
        b = a
        while b < len(text) and chars.match(text[b]):
            b += 1
        overlap = min(b, c1 + 0.5) - max(a, c0 - 0.5)
        if overlap > 0 and (best is None or overlap > best[0]):
            best = (overlap, a, b)
        a = b
    return best[1:] if best else None


def distance(a, b):
    """Edit distance."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def consistent(rows, lines, counts):
    """The same word keeps its ruby through the book (造物主の選択: 探索船《サーチヤー》 27
    times). A katakana ruby put on part of its usual base, or on more (探索《サーチヤー》,
    共謀体内外《コニヴアンス》), moves to that base where the line has it; a ruby a kana or
    two off the usual one of its base (スーパーヴイザ) takes it. Voicing marks are left
    alone: the majority can be the misread one (陽期《プライト》 17 to ブライト 2)."""
    text = {(ln['page'], ln['line_id']): ln['text'] for ln in lines}
    order = {(ln['page'], ln['line_id']): k for k, ln in enumerate(lines)}
    live = [r for r in rows if r.get('base') and r.get('ruby') and not r['id'].endswith('+1')]
    by_ruby, by_base = {}, {}
    for r in live:
        by_ruby.setdefault(r['ruby'], Counter())[r['base']] += 1
        by_base.setdefault(r['base'], Counter())[r['ruby']] += 1

    def usual(counter):
        top, n = counter.most_common(1)[0]
        return top if n >= 2 and n >= 0.6 * sum(counter.values()) else None

    for r in live:
        if HIRA.search(r['ruby']) or r['method'] == 'latin':
            continue
        b = usual(by_ruby[r['ruby']])
        if not b or b == r['base'] or not (b in r['base'] or r['base'] in b or len(set(b) & set(r['base'])) >= 2):
            continue
        key_ = (int(r['page']), int(r['line_id']))
        k = order.get(key_)
        line = text.get(key_, '')
        nxt = lines[k + 1]['text'] if k is not None and k + 1 < len(lines) else ''
        full = line + nxt
        p0, p1 = int(r['char_pos']), int(r['char_pos']) + len(r['base'])
        best = None
        start = full.find(b)
        while start >= 0:
            if start < len(line) and min(p1, start + len(b)) - max(p0, start) > 0:
                d = abs(start - p0)
                if best is None or d < best[0]:
                    best = (d, start)
            start = full.find(b, start + 1)
        if best:
            a = best[1]
            r.update(base=b, char_pos=str(a), tail=str(max(0, a + len(b) - len(line))))
            counts['same-base'] = counts.get('same-base', 0) + 1

    for r in live:
        top = usual(by_base[r['base']])
        if not top or top == r['ruby'] or HIRA.search(top) != HIRA.search(r['ruby']):
            continue
        if unvoiced(hira(top)) == unvoiced(hira(r['ruby'])):
            continue                         # only voicing marks differ
        if distance(top, r['ruby']) > max(1, len(top) // 4):
            continue
        if HIRA.search(r['ruby']) and key(r['ruby']) in readings(r['base']):
            continue                         # another reading of the word (騙《かた》る)
        r['ruby'] = top
        counts['same-ruby'] = counts.get('same-ruby', 0) + 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work_dir', type=Path, help='work/searchable/SLUG')
    parser.add_argument('ruby_tsv', type=Path, help='work/epub/SLUG/ruby.tsv (extract-ruby.py)')
    parser.add_argument('output_tsv', type=Path, help='work/epub/SLUG/ruby-aligned.tsv')
    parser.add_argument('--source', help='source PDF filename: re-read the ruby of a Latin word as one column')
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    args = parser.parse_args()
    reread = Reader(args.work_dir, args.source, args.device) if args.source else None

    lines = []          # reading order
    for r in read_tsv(args.work_dir / 'lines.tsv', required=LINES, optional=False):
        x0, y0, x1, y1 = (float(v) for v in r['box'].split(','))
        lines.append({'page': int(r['page']), 'line_id': int(r['line_id']), 'vertical': r['vertical'] == '1',
                      'x1': x1, 'y0': y0, 'y1': y1, 'text': r['final'].strip()})

    rows, seen = [], set()
    for r in read_tsv(args.ruby_tsv, required=('id', 'page', 'line_id'), optional=False):
        if r['id'] in seen:
            continue
        seen.add(r['id'])
        r['raw_ruby'] = normalize_ruby(r['raw_ruby'].strip())
        r.update(tail='', merged_into='', method='llm')
        r['ruby'] = normalize_ruby(ruby_script(r['raw_ruby'], r.get('ruby', '')))
        r['kana'] = KANA.sub('', r['raw_ruby'])
        rows.append(r)
    # ruby.tsv keeps the blocks of earlier extractions that cut the column elsewhere
    # (152:4:481-513 and 152:4:481-514); the newest come last, so a block lying mostly
    # inside a later one of its line is left out.
    by_line, dup = {}, 0
    for r in reversed(rows):
        segs = by_line.setdefault((int(r['page']), int(r['line_id'])), [])
        y0, y1 = int(r['y0']), int(r['y1'])
        owner = next((s for s in segs if min(y1, int(s['y1'])) - max(y0, int(s['y0'])) > 0.5 * (y1 - y0)), None)
        if owner:
            r.update(base='', ruby='', merged_into=owner['id'], method='duplicate')
            dup += 1
        else:
            segs.append(r)
    for segs in by_line.values():
        segs.sort(key=lambda r: int(r['y0']))

    def span(r, ln, offset=0):
        """Estimated [first, last] character of a block on its line."""
        per = (ln['y1'] - ln['y0']) / max(len(ln['text']), 1)
        return (offset + (int(r['y0']) - ln['y0']) / per, offset + (int(r['y1']) - ln['y0']) / per)

    def ruby_text(raw, rd, exact):
        if len(rd) == 1 and raw in _AMBIG_KATA_1:
            return normalize_ruby(rd)
        if exact:
            return normalize_ruby(raw)
        return normalize_ruby(rd if HIRA.search(raw) else kata(rd))

    done, extra = set(), {}
    counts = dict.fromkeys(['dict', 'dict-voicing', 'dict-split', 'latin', 'merged', 'cross-line'], 0)
    for k, ln in enumerate(lines):
        segs = [r for r in by_line.get((ln['page'], ln['line_id']), []) if r['id'] not in done]
        if not segs or not ln['vertical'] or not ln['text']:
            continue
        # A Latin word whose letters each carry a piece of its ruby (OEDIPA: エ・ディ・イ・パ):
        # one ruby over the whole word, read again as one column.
        for m in LATIN.finditer(ln['text']):
            a, b = m.span()
            over = [r for r in segs if r['id'] not in done and r['kana']
                    and a - 0.5 < sum(span(r, ln)) / 2 < b + 0.5]
            if not over:
                continue
            if b - a < 2 or numeral(ln['text'], a, b):   # single characters: below
                continue
            per = (ln['y1'] - ln['y0']) / len(ln['text'])
            y0 = min(min(int(r['y0']) for r in over), int(ln['y0'] + a * per))
            y1 = max(max(int(r['y1']) for r in over), int(ln['y0'] + b * per))
            kana = (reread and reread.read(ln, y0, y1)) or ''.join(normalize_ruby(r['kana']) for r in over)
            owner = over[0]
            owner.update(base=m.group(), ruby=kana, char_pos=str(a), tail='0', method='latin')
            counts['latin'] += 1
            done.add(owner['id'])
            for r in over[1:]:
                r.update(base='', ruby='', merged_into=owner['id'], tail='', method='merged')
                counts['merged'] += 1
                done.add(r['id'])
        # Katakana ruby on single digits or letters (5が2に: 5《アマルス》, names put on
        # digits) drifts off them when the line has half-width characters (1に、1が4に:
        # チヤーミー on the second 1 reads as が): match the blocks with no kanji under
        # them to the lone characters in order, nearest overall, within 2.5 characters.
        lone = [m.start() for m in LATIN.finditer(ln['text'])
                if m.end() - m.start() == 1 and not numeral(ln['text'], *m.span())]
        blocks = []
        for r in segs:
            if r['id'] in done or len(r['kana']) < 2 or HIRA.search(r['kana']):
                continue
            c0, c1 = span(r, ln)
            under = KANJI.search(ln['text'][max(0, round(c0)):round(c1) + 1])
            blocks.append((r, (c0 + c1) / 2, 1.2 if under else 0))   # a kanji's gikun costs more
        if lone and blocks:
            SKIP, FAR = 2.5, 2.5
            nb, nc = len(blocks), len(lone)
            cost = [[0.0] * (nc + 1) for _ in range(nb + 1)]
            move = [[None] * (nc + 1) for _ in range(nb + 1)]
            for i in range(nb + 1):
                for j in range(nc + 1):
                    if i == 0 and j == 0:
                        continue
                    opts = []
                    if i:
                        opts.append((cost[i - 1][j] + SKIP, 'b'))
                    if j:
                        opts.append((cost[i][j - 1], 'c'))
                    if i and j:
                        d = abs(lone[j - 1] + 0.5 - blocks[i - 1][1]) + blocks[i - 1][2]
                        if d <= FAR:
                            opts.append((cost[i - 1][j - 1] + d, 'm'))
                    cost[i][j], move[i][j] = min(opts)
            i, j = nb, nc
            while i or j:
                mv = move[i][j]
                if mv == 'm':
                    r, a = blocks[i - 1][0], lone[j - 1]
                    r.update(base=ln['text'][a], ruby=normalize_ruby(r['kana']), char_pos=str(a),
                             tail='0', method='latin')
                    counts['latin'] += 1
                    done.add(r['id'])
                i, j = (i - 1, j - 1) if mv == 'm' else (i - 1, j) if mv == 'b' else (i, j - 1)
        segs = [r for r in segs if r['id'] not in done]
        if not segs:
            continue
        text, n_line = ln['text'], len(ln['text'])
        nxt = lines[k + 1] if k + 1 < len(lines) else None
        pool = [(r, span(r, ln)) for r in segs]
        if nxt and nxt['vertical'] and nxt['text'] and nxt['page'] in (ln['page'], ln['page'] + 1):
            heads = [(r, span(r, nxt, n_line)) for r in by_line.get((nxt['page'], nxt['line_id']), [])
                     if r['id'] not in done]
            heads = [h for h in heads if h[1][0] - n_line < 2.5]
            if heads and pool[-1][1][1] > n_line - 2.5:
                text += nxt['text']
                pool += heads
        line = Line(text, n_line)
        i = 0
        while i < len(segs):
            r, (c0, _) = pool[i]
            if r['id'] in done or not r['kana']:
                i += 1
                continue
            best, reading = None, ''
            for j in range(i, min(i + MAX_RUN, len(pool))):
                if j > i and (pool[j][1][0] - pool[j - 1][1][1] > 1.6 or not pool[j][0]['kana']):
                    break
                reading += key(pool[j][0]['kana'])
                m = match(line, reading, c0, pool[j][1][1])
                if m and (best is None or (m[0][0], j) > (best[0][0][0], best[1])):
                    best = (m, j)
            if best is None:
                pieces = fallback(line, r, c0, pool[i][1][1])
                if pieces:
                    first = None
                    for n, (a, b, ruby, method) in enumerate(pieces):
                        piece = r if n == 0 else dict(r, id=r['id'] + '+1')
                        piece.update(base=text[a:b], ruby=ruby, char_pos=str(a),
                                     tail=str(max(0, b - n_line)), method=method)
                        if n and a >= n_line:       # the second word is on the next line
                            piece.update(line_id=str(nxt['line_id']), page=str(nxt['page']),
                                         char_pos=str(a - n_line), tail='0')
                        if n:
                            extra[r['id']] = piece
                        counts[method] = counts.get(method, 0) + 1
                    done.add(r['id'])
                i += 1
                continue
            (_, a, b, rd, exact), j = best
            raw = ''.join(normalize_ruby(pool[t][0]['kana']) for t in range(i, j + 1))
            r.update(base=text[a:b], ruby=ruby_text(raw, rd, exact), char_pos=str(a),
                     tail=str(max(0, b - n_line)), method='dict' if exact else 'dict-voicing')
            counts[r['method']] += 1
            counts['cross-line'] += b > n_line
            for t in range(i + 1, j + 1):
                pool[t][0].update(base='', ruby='', merged_into=r['id'], tail='', method='merged')
                counts['merged'] += 1
                done.add(pool[t][0]['id'])
            done.add(r['id'])
            i = j + 1

    # Katakana ruby over a word that runs over the line break (手｜動: マニユ｜アル): the
    # dictionary has no reading to join them by, so a katakana block ending a line and one
    # starting the next, both over kanji that go on over the break, make one ruby.
    lineno = {(ln['page'], ln['line_id']): k for k, ln in enumerate(lines)}
    loose = ('llm', 'span')
    for key_, segs in by_line.items():
        k = lineno.get(key_)
        if k is None or k + 1 >= len(lines) or not segs:
            continue
        ln, nxt = lines[k], lines[k + 1]
        last = segs[-1]
        heads = by_line.get((nxt['page'], nxt['line_id']), [])
        if not heads or not ln['text'] or not nxt['text']:
            continue
        first = heads[0]
        if (last['method'] not in loose or first['method'] not in loose or not last['kana'] or not first['kana']
                or HIRA.search(last['kana'] + first['kana'])
                or span(last, ln)[1] < len(ln['text']) - 1.5 or span(first, nxt)[0] > 1.5
                or not KANJI.match(ln['text'][-1]) or not KANJI.match(nxt['text'][0])):
            continue
        a = len(ln['text'])
        while a > 0 and KANJI.match(ln['text'][a - 1]):
            a -= 1
        b = 0
        while b < len(nxt['text']) and KANJI.match(nxt['text'][b]):
            b += 1
        last.update(base=ln['text'][a:] + nxt['text'][:b], ruby=normalize_ruby(last['kana'] + first['kana']),
                    char_pos=str(a), tail=str(b), method='span-cross-line')
        first.update(base='', ruby='', merged_into=last['id'], tail='', method='merged')
        counts['span-cross-line'] = counts.get('span-cross-line', 0) + 1

    # Ruby spread thin over a long word, one kana every few characters
    # (尊いスケープゴート《ア・マ・ル・ス》): three or more short katakana blocks of a line read
    # again as one column, over the characters from the first to the last.
    by_line_rows = defaultdict(list)
    for r in rows:
        if r.get('method') not in ('duplicate', 'merged'):
            by_line_rows[(int(r['page']), int(r['line_id']))].append(r)
    by_pos = {(ln['page'], ln['line_id']): ln for ln in lines}
    for pl, rs in by_line_rows.items():
        ln = by_pos.get(pl)
        if not ln or not ln['text']:
            continue
        text = ln['text']
        single = sorted((r for r in rs if r['method'] not in ('dict', 'dict-voicing', 'latin')
                         and re.fullmatch(r'[ァ-ヺー・]{1,2}', re.sub(r'[^ァ-ヺー・]', '', r['raw_ruby']))
                         and int(r['y1']) - int(r['y0']) < 40), key=lambda r: int(r['y0']))
        groups, cur = [], []
        for r in single:
            if cur and span(r, ln)[0] - span(cur[-1], ln)[1] > 6:
                groups.append(cur)
                cur = []
            cur.append(r)
        groups.append(cur)
        for g in groups:
            if len(g) < 3:
                continue
            c0, c1 = span(g[0], ln)[0], span(g[-1], ln)[1]
            if c1 - c0 < 3:
                continue
            y0, y1 = int(g[0]['y0']), int(g[-1]['y1'])
            ruby = reread.read(ln, y0, y1) if reread else ''
            ruby = re.sub(r'[^ァ-ヺー・]', '', ruby or '').strip('・')
            joined = ''.join(re.sub(r'[^ァ-ヺー・]', '', r['raw_ruby']) for r in g).strip('・')
            if len(ruby) < len(joined):
                ruby = joined
            a, b = max(0, int(c0)), min(len(text), int(c1 + 0.99))
            # stop at another ruby's base (冥福《めいふく》) and at the kana after the word
            others = [int(r['char_pos']) for r in rs if r not in g and r.get('base')
                      and r['method'] not in ('duplicate', 'merged')]
            b = min([b] + [x for x in others if a < x < b])
            while b > a + 1 and not re.match(r'[一-鿿々〆ァ-ヺーA-Za-z0-9]', text[b - 1]):
                b -= 1
            while a < b - 1 and not re.match(r'[一-鿿々〆ァ-ヺーA-Za-z0-9]', text[a]):
                a += 1
            if b - a < 3:
                continue
            owner = g[0]
            owner.update(base=text[a:b], ruby=normalize_ruby(ruby), char_pos=str(a), tail='0', method='spread')
            counts['spread'] = counts.get('spread', 0) + 1
            for r in g[1:]:
                r.update(base='', ruby='', merged_into=owner['id'], tail='', method='merged')

    # The rest of a split block (よし → 酔《よ》 + 払《し》) on a base another block's ruby
    # covers (払《ぱら》): a stray mark read as kana, not ruby.
    for x in extra.values():
        by_line_rows[(int(x['page']), int(x['line_id']))].append(x)
    for pl, rs in by_line_rows.items():
        for r in rs:
            if r['method'] != 'dict-split-rest' or not r.get('base'):
                continue
            a = int(r['char_pos'])
            b = a + len(r['base'])
            if any(o is not r and o.get('base') and o['method'] not in ('duplicate', 'merged', 'dict-split-rest')
                   and int(o['char_pos']) < b and a < int(o['char_pos']) + len(o['base']) for o in rs):
                r.update(base='', ruby='', method='dropped')
                counts['dropped'] = counts.get('dropped', 0) + 1

    # Rows left with the local LLM's answer.
    by_pos = {(ln['page'], ln['line_id']): ln for ln in lines}
    for r in rows:
        if r['method'] != 'llm':
            continue
        ln = by_pos.get((int(r['page']), int(r['line_id'])))
        if not ln or not ln['text']:
            continue
        text = ln['text']
        c0, c1 = span(r, ln)
        h = int(r['y1']) - int(r['y0'])
        raw = re.sub(r'[^ぁ-ゖァ-ヺー・A-Za-z]', '', r['raw_ruby'])
        katakana = bool(raw) and not HIRA.search(raw)
        base = r.get('base', '')
        if katakana:
            # The LLM shortens katakana ruby (スーパーヴアイザー → スーパーヴイザ): keep the
            # OCR's reading, with Latin letters full-width (ＥＶスーツ); take only its base.
            r['ruby'] = normalize_ruby(raw).strip('・').translate(FULL_WIDTH)
            # A base away from the block (遭《スーパーノヴア》 for 超新星) or none (さよなら《グツドバイ》):
            # the run of kanji, or of hiragana, under the block.
            p0 = text.find(base) if base else -1
            if p0 >= 0:
                near = [m.start() for m in re.finditer(re.escape(base), text)]
                p0 = min(near, key=lambda x: abs(x - c0))
            under = run_under(text, c0, c1, KANJI) or (len(raw) >= 3 and run_under(text, c0, c1, HIRA))
            if under and (p0 < 0 or min(p0 + len(base), c1 + 0.5) - max(p0, c0 - 0.5) <= 0):
                a, b = under
                if not KANJI.match(text[a]):      # hiragana: the word the block covers most
                    words = [(m.begin(), m.end()) for m in TOKENIZER.tokenize(text, SplitMode.A)
                             if a <= m.begin() and m.end() <= b]
                    if words:
                        a, b = max(words, key=lambda w: min(w[1], c1 + 0.5) - max(w[0], c0 - 0.5))
                r.update(base=text[a:b], char_pos=str(a), tail='0', method='span')
                counts['span'] = counts.get('span', 0) + 1
                continue
        elif h < 20 and len(raw) == 2 and raw[0] == raw[1] and len(base) == 1:
            r['ruby'] = raw[0]                # one kana read twice (詭《きき》)
            counts['dict-fit'] = counts.get('dict-fit', 0) + 1

    consistent(rows, lines, counts)

    # The same Latin word has the same ruby throughout the book: a reading that is the
    # commonest one cut short or with another voicing mark (OEDIPA: エデイ, エデイバ) takes it.
    latin = {}
    for r in rows:
        if r['method'] == 'latin':
            latin.setdefault(r['base'], Counter())[r['ruby']] += 1
    for r in rows:
        if r['method'] == 'latin':
            top = latin[r['base']].most_common(1)[0][0]
            if r['ruby'] != top and (top.startswith(r["ruby"]) or unvoiced(hira(top)) == unvoiced(hira(r["ruby"]))):
                r['ruby'] = top

    out = []
    for r in rows:
        out.append(r)
        if r['id'] in extra:
            out.append(extra[r['id']])
    args.output_tsv.parent.mkdir(parents=True, exist_ok=True)
    with args.output_tsv.open('w', newline='') as f:
        w = csv.DictWriter(f, OUT_COLS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows(out)
    print(f'ruby blocks: {len(rows)}; {counts["latin"]} Latin words; by dictionary {counts["dict"]} (+{counts["dict-voicing"]} voicing; '
          f'{counts["dict-split"]} blocks split in two), {counts["merged"]} blocks joined to a neighbour, '
          f'{counts["cross-line"]} over a line break, {dup} duplicates dropped; '
          f'LLM answer kept {sum(1 for r in rows if r["method"] == "llm")} -> {args.output_tsv}')
    print('fallbacks: ' + ', '.join(f'{k} {counts.get(k, 0)}' for k in
                                    ('dict-split-rest', 'dict-fit', 'dict-fuzzy', 'span', 'span-cross-line', 'same-base', 'same-ruby')))


if __name__ == '__main__':
    main()
