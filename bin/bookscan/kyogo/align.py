"""Align the body of an input text with the OCR lines of its source book.

Characters are compared as they are: nothing is folded here, so classify.py
sees every difference. Positions in the input are indexes into Source.plain.
"""
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field
import difflib
import re
import statistics

ANCHOR = 8          # characters seen exactly once on both sides tie the texts together
LOST_LENGTH = 30    # a stretch this long that mostly differs is not a list of typos
LOST_RATIO = 0.5
PAGE_NUMBER = re.compile(r'[0-9０-９一二三四五六七八九十百〇○\-―—()（）]{1,6}')


@dataclass(frozen=True)
class Hunk:
    start: int
    end: int
    input: str
    ocr: str
    refs: tuple      # (page, line_id, index in the line) of the OCR characters, or its neighbours
    reason: str = 'diff'   # 'lost' when the two sides could not be matched up


@dataclass
class Alignment:
    hunks: list
    where: list      # for each input character, its index in ocr, or None
    ocr: str
    refs: list
    lines: dict = field(default_factory=dict)   # (page, line_id) -> row


REPEAT = str.maketrans('〳〵', '／＼')


def bare(text):
    """Text without spaces, with the vertical repeat mark written the Aozora way (／＼, not 〳〵)."""
    return re.sub(r'\s', '', text or '').translate(REPEAT)


def body_lines(rows, pages=None):
    """Vertical body lines in reading order, without ruby, page numbers and running heads."""
    rows = [r for r in rows if r['vertical'] == '1' and bare(r['final'])
            and (pages is None or int(r['page']) in pages)]
    if not rows:
        return []
    boxes = [tuple(float(v) for v in r['box'].split(',')) for r in rows]
    width = statistics.median(b[2] - b[0] for b in boxes)
    seen = Counter()
    for text, _ in {(bare(r['final']), r['page']) for r in rows}:
        seen[text] += 1
    return [r for r, b in zip(rows, boxes)
            if b[2] - b[0] >= 0.6 * width
            and not PAGE_NUMBER.fullmatch(bare(r['final']))
            and not (seen[bare(r['final'])] >= 3 and len(bare(r['final'])) <= 20)]


def _bottom(rows):
    """Where the body ends on most pages, or None when there are too few lines to tell."""
    boxes = [(r['page'], *(float(v) for v in r['box'].split(',')[1::2])) for r in rows]
    if not boxes:
        return None
    full = sorted(y1 - y0 for _, y0, y1 in boxes)[int(len(boxes) * 0.9)]
    pages = {}
    for page, y0, y1 in boxes:
        if y1 - y0 > 0.8 * full:
            pages.setdefault(page, []).append(y1)
    ends = [statistics.median(v) for v in pages.values() if len(v) >= 4]
    return statistics.median(ends) if len(ends) >= 3 else None


def without_page_number(row, bottom):
    """The line's text without a page number read as its last characters.

    Only up to 3 characters go, and only when the OCR left a gap before them and
    they stand a full character below the body: a line may end lower for good
    reasons. Should a real character go, it shows up as missing from the OCR."""
    text = row['final'].rstrip()
    found = re.search(r'\s+(\S{1,3})$', text)
    if bottom is None or not found:
        return bare(text)
    y0, y1 = (float(v) for v in row['box'].split(',')[1::2])
    per = (y1 - y0) / len(bare(text))
    if y1 - (len(found.group(1)) - 0.5) * per > bottom + per:
        return bare(text[:found.start()])
    return bare(text)


def _anchors(a, b):
    """Matching blocks (i, j, size), increasing on both sides, from n-grams unique in both."""
    def unique(text):
        found = {}
        for i in range(len(text) - ANCHOR + 1):
            gram = text[i:i + ANCHOR]
            found[gram] = -1 if gram in found else i
        return found
    ua, ub = unique(a), unique(b)
    pairs = sorted((i, ub[g]) for g, i in ua.items() if i >= 0 and ub.get(g, -1) >= 0)
    # Longest increasing run of positions in b, so a repeated phrase cannot cross over.
    tails, last, before = [], [], [None] * len(pairs)
    for n, (_, j) in enumerate(pairs):
        k = bisect_left(tails, j)
        before[n] = last[k - 1] if k else None
        if k == len(tails):
            tails.append(j)
            last.append(n)
        else:
            tails[k], last[k] = j, n
    chain, n = [], last[-1] if last else None
    while n is not None:
        chain.append(pairs[n])
        n = before[n]
    blocks = []
    for i, j in reversed(chain):
        if blocks:
            pi, pj, size = blocks[-1]
            if i - pi == j - pj and i <= pi + size:
                blocks[-1] = (pi, pj, i + ANCHOR - pi)
                continue
            cut = max(pi + size - i, pj + size - j, 0)
            if cut >= ANCHOR:
                continue
            blocks.append((i + cut, j + cut, ANCHOR - cut))
        else:
            blocks.append((i, j, ANCHOR))
    return blocks


def align(plain, rows, pages=None):
    lines = body_lines(rows, pages)
    bottom = _bottom(lines)
    chars, refs = [], []
    for row in lines:
        for k, ch in enumerate(without_page_number(row, bottom)):
            chars.append(ch)
            refs.append((int(row['page']), int(row['line_id']), k))
    ocr = ''.join(chars)
    blocks = _anchors(plain, ocr)
    if not blocks:
        raise ValueError('the input and the OCR share no passage: wrong book, or wrong pages?')
    # The book goes on before and after the work: keep only as much OCR as the
    # input still needs there, plus a little for characters the input lost.
    first, final = blocks[0], blocks[-1]
    lo = max(0, first[1] - first[0])
    hi = min(len(ocr), final[1] + final[2] + len(plain) - final[0] - final[2])
    where = [None] * len(plain)
    hunks = []

    def add(i1, i2, j1, j2, reason='diff'):
        near = refs[j1:j2] or refs[max(j1 - 1, 0):j1 + 1]
        hunks.append(Hunk(i1, i2, plain[i1:i2], ocr[j1:j2], tuple(near), reason))

    def gap(i1, i2, j1, j2):
        if i1 == i2 and j1 == j2:
            return
        matcher = difflib.SequenceMatcher(None, plain[i1:i2], ocr[j1:j2], autojunk=False)
        if max(i2 - i1, j2 - j1) >= LOST_LENGTH and matcher.ratio() < LOST_RATIO:
            add(i1, i2, j1, j2, 'lost')
            return
        for op, a1, a2, b1, b2 in matcher.get_opcodes():
            if op == 'equal':
                for k in range(a2 - a1):
                    where[i1 + a1 + k] = j1 + b1 + k
            elif a2 - a1 == b2 - b1:
                for k in range(a2 - a1):   # neighbouring typos are separate decisions
                    add(i1 + a1 + k, i1 + a1 + k + 1, j1 + b1 + k, j1 + b1 + k + 1)
            else:
                add(i1 + a1, i1 + a2, j1 + b1, j1 + b2)

    i, j = 0, lo
    for bi, bj, size in blocks:
        gap(i, bi, j, bj)
        for k in range(size):
            where[bi + k] = bj + k
        i, j = bi + size, bj + size
    gap(i, len(plain), j, hi)
    return Alignment(hunks, where, ocr, refs, {(int(r['page']), int(r['line_id'])): r for r in lines})
