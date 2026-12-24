"""Join only image-verified glossary words split by OCR spaces."""

from .tables import read_tsv, CORRECTIONS
import re
import unicodedata

COMMAS = ',，、'
PERIODS = '.．。'


def load_glossary(path):
    rows = read_tsv(path, required=('term', 'verified'), optional=False)
    terms = [row['term'] for row in rows if row.get('verified') == 'yes']
    if len(terms) != len(set(terms)) or any(len(term) < 2 for term in terms):
        raise ValueError('glossary has duplicate or too-short verified terms')
    return sorted(terms, key=len, reverse=True)


def clean_text(text, is_vertical, glossary=()):
    if not is_vertical or not glossary:
        return text
    for term in glossary:
        pattern = r'[ \u3000]+'.join(map(re.escape, term))
        text = re.sub(pattern, term, text)
    return text


# A re-read that runs away repeats one character or a pair (!!!!!!!!, 〝〟〝〟〝〟〝〟〝〟,
# 0000…): leaders and dashes repeat in print and are left alone, unless a dash runs on
# past any printed one (おべんきょ-------------------------------- for おべんきょ-!ゆうべの…).
_RUNAWAY = re.compile(r'([^…‥―—\-ー・.·\s])\1{7,}|([^…‥―—\-ー・.·\s]{2})\2{4,}|([^…‥\s])\3{19,}')


def margin_text(original, row, column, min_height):
    """The margin re-read of a line (row from margin.tsv) when it is used: tall enough,
    and not a runaway repetition the saved OCR text does not have."""
    if not row or int(row['height']) < min_height:
        return original
    if row.get('restored'):     # bin/restore-dropped-text.py put back what the re-read had skipped
        return row['restored']
    text = row[column]
    if _RUNAWAY.search(text) and not _RUNAWAY.search(original):
        return original
    return text


def fix_dashes(text):
    # NDLOCR-Lite often reads a vertical two-em dash as ASCII hyphens; keep
    # hyphens next to Latin letters or digits such as M-47.
    return re.sub(r'(?<![0-9A-Za-z])-+(?![0-9A-Za-z])', '―', text)


def load_punctuation(path):
    """The comma and period a book prints in Japanese text, e.g. '，．' or '、。'."""
    style = ''.join(path.read_text().split())
    if len(style) != 2 or style[0] not in COMMAS or style[1] not in PERIODS:
        raise ValueError(f'{path}: write the comma and the period, e.g. ，． or 、。')
    return style


def _wide(ch):
    return unicodedata.east_asian_width(ch) in 'WF'


def normalize_punctuation(text, style):
    # OCR reads the book's comma and period as , . 、 。 ， ． in turn. Next to
    # Japanese text print the book's own; leave marks between Latin characters
    # (1.5, www.example.jp, Linux, FreeBSD) and runs such as ... alone. A mark
    # at the end of a line that has Japanese in it counts as Japanese.
    comma, period = style
    marks = COMMAS + PERIODS
    has_wide = any(_wide(ch) for ch in text)
    out = list(text)
    for i, ch in enumerate(text):
        if ch not in marks:
            continue
        before = text[:i].rstrip(' 　')
        after = text[i + 1:].lstrip(' 　')
        prev, nxt = before[-1:], after[:1]
        if prev in tuple(marks) or nxt in tuple(marks):
            continue
        if _wide(prev or ' ') or _wide(nxt or ' ') or (not nxt and has_wide):
            out[i] = comma if ch in COMMAS else period
    return ''.join(out)


BRACKETS = str.maketrans({'<': '〈', '＜': '〈', '>': '〉', '＞': '〉'})


def fix_brackets(text):
    # NDLOCR-Lite reads vertical 〈〉 as ASCII or full-width angle brackets.
    return text.translate(BRACKETS)


_ANGLE_AFTER_HE = re.compile(r'[ァ-ヴー一-龥々ヶ]')
_ANGLE_STOP = set('。！？?!「」『』〈〉<>＜＞')


def fix_bracket_ocr_quirks(page_lines):
    """Fix recurring vertical OCR bracket quirks across lines/pages.

    page_lines: sequence of (page, text, vertical) in reading order.
    Returns (fixed_texts, counts) where counts is {'paren_gen': int, 'angle_open': int}.
    """
    texts = [t for _, t, _ in page_lines]
    counts = {'paren_gen': 0, 'angle_open': 0}

    # Count open/close parentheses per page across vertical lines.
    page_open = {}
    page_close = {}
    for page, text, vertical in page_lines:
        if not vertical:
            continue
        page_open[page] = page_open.get(page, 0) + text.count('(') + text.count('（')
        page_close[page] = page_close.get(page, 0) + text.count(')') + text.count('）')

    # Rule 1: Drop spurious '(' / '（' directly before '言' on pages with unmatched open parens.
    for idx, (page, _, vertical) in enumerate(page_lines):
        if not vertical:
            continue
        excess = page_open.get(page, 0) - page_close.get(page, 0)
        if excess <= 0:
            continue
        text = texts[idx]
        if '(言' not in text and '（言' not in text:
            continue
        def _drop(m):
            nonlocal excess
            if excess > 0:
                excess -= 1
                page_open[page] -= 1
                counts['paren_gen'] += 1
                return ''
            return m.group(0)
        texts[idx] = re.sub(r'[（(](?=言)', _drop, text)

    # Rule 2: Repair unmatched '〉' whose opening '〈' was misread as 'ヘ' or '(' / '（'.
    stream_chars = []
    stream_locs = []  # (line_idx, char_idx, page)
    for idx, (page, _, vertical) in enumerate(page_lines):
        if not vertical:
            continue
        for cidx, ch in enumerate(texts[idx]):
            stream_chars.append(ch)
            stream_locs.append((idx, cidx, page))

    line_muts = {}  # line_idx -> list of chars
    depth = 0
    for pos, ch in enumerate(stream_chars):
        if ch in '〈<＜':
            depth += 1
        elif ch in '〉>＞':
            if depth > 0:
                depth -= 1
                continue
            # Unmatched closing angle bracket: scan back up to 30 chars for 'ヘ' or unmatched '('.
            he_pos = None
            paren_pos = None
            lo = max(0, pos - 30)
            for k in range(pos - 1, lo - 1, -1):
                c = stream_chars[k]
                if c in _ANGLE_STOP:
                    break
                if c == 'ヘ' and he_pos is None and k + 1 < pos and _ANGLE_AFTER_HE.match(stream_chars[k + 1]):
                    he_pos = k
                elif c in '(（' and paren_pos is None:
                    p_k = stream_locs[k][2]
                    if page_open.get(p_k, 0) > page_close.get(p_k, 0):
                        paren_pos = k
            target = he_pos if he_pos is not None else paren_pos
            if target is not None:
                lidx, cidx, p_t = stream_locs[target]
                if stream_chars[target] in '(（':
                    page_open[p_t] -= 1
                stream_chars[target] = '〈'
                buf = line_muts.setdefault(lidx, list(texts[lidx]))
                buf[cidx] = '〈'
                counts['angle_open'] += 1

    for lidx, buf in line_muts.items():
        texts[lidx] = ''.join(buf)

    return texts, counts


def fix_quotes(texts):
    """Turn ASCII/curly double quotes in vertical lines into 〝〟.

    texts are in reading order. Quote marks, including 〝〟 that OCR already got
    right, must alternate open/close; texts whose marks do not pair up (odd
    count, or a directional quote out of turn) are returned unchanged. Returns
    the texts and the number of quotes replaced (None when left alone).
    """
    OPEN_OK = {'"', '“', '〝'}
    CLOSE_OK = {'"', '”', '〟'}
    ALL_QUOTES = OPEN_OK | CLOSE_OK
    marks = [ch for text in texts for ch in text if ch in ALL_QUOTES]
    if not any(ch in '"“”' for ch in marks):
        return texts, 0
    if len(marks) % 2 or any(ch not in (CLOSE_OK if i % 2 else OPEN_OK) for i, ch in enumerate(marks)):
        return texts, None
    index = 0
    result = []
    for text in texts:
        chars = []
        for ch in text:
            if ch in ALL_QUOTES:
                ch = '〝〟'[index % 2]
                index += 1
            chars.append(ch)
        result.append(''.join(chars))
    return result, sum(ch in '"“”' for ch in marks)


VOICING = str.maketrans('バビブベボパピプペポ', 'パピプペポバビブベボ')
SMALL_KANA = str.maketrans(
    'ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎゕゖ',
    'アイウエオツヤユヨワカケあいうえおつやゆよわかけ',
)


def normalize_ruby(ruby):
    """Normalize small kana in ruby text to full-size kana."""
    return ruby.translate(SMALL_KANA) if ruby else ruby


KATAKANA = re.compile(r'[ァ-ヴー]')
_KATAKANA_RUBY = re.compile(r'[ァ-ヶー・]+')
_TO_HIRAGANA = {c: c - 0x60 for c in range(ord('ァ'), ord('ヶ') + 1)}


def ruby_script(raw_ruby, ruby):
    """The local LLM writes hiragana ruby in katakana (ゆか -> ユカ): keep the script of the
    OCR'd ruby, so an answer all in katakana for hiragana ruby goes back to hiragana."""
    if (ruby and raw_ruby and re.search(r'[ぁ-ゖ]', raw_ruby) and not re.search(r'[ァ-ヶ]', raw_ruby)
            and _KATAKANA_RUBY.fullmatch(ruby)):
        return ruby.translate(_TO_HIRAGANA)
    return ruby


def line_joins(texts):
    """[(joined_to_previous, joined_to_next)] for the OCR lines of a page in
    reading order. A katakana word may run over the line break (パター|ン), so a
    line ending in katakana before one starting with katakana counts as joined;
    the fragment at either side is then not a word of its own."""
    texts = [t.strip() for t in texts]
    out = []
    for i, text in enumerate(texts):
        prev = texts[i - 1] if i > 0 else ''
        nxt = texts[i + 1] if i + 1 < len(texts) else ''
        out.append((bool(text and prev and KATAKANA.match(text[0]) and KATAKANA.match(prev[-1])),
                    bool(text and nxt and KATAKANA.match(text[-1]) and KATAKANA.match(nxt[0]))))
    return out


def fix_variants(text, glossary, counts=None, joined=(False, False)):
    # OCR confuses dakuten and handakuten (ビ/ピ). Replace a reading that
    # differs from a verified term by one such kana, unless it is part of a
    # longer katakana word, is itself a verified term, or is a fragment of a
    # word running over the line break (joined, from line_joins).
    lo, hi = len(text) - len(text.lstrip()), len(text.rstrip())
    for term in glossary:
        for index, char in enumerate(term):
            swapped = char.translate(VOICING)
            variant = term[:index] + swapped + term[index + 1:]
            if swapped == char or variant in glossary:
                continue
            pattern = rf'(?<![ァ-ヴー]){re.escape(variant)}(?![ァ-ヴー])'
            found = 0

            def replace(match):
                nonlocal found
                if (joined[0] and match.start() == lo) or (joined[1] and match.end() == hi):
                    return match.group()
                found += 1
                return term
            text = re.sub(pattern, replace, text)
            if found and counts is not None:
                counts[(variant, term)] += found
    return text


def parse_pages(spec):
    """{page numbers} from '312-322,330'."""
    pages = set()
    for part in filter(None, (p.strip() for p in (spec or '').split(','))):
        first, _, last = part.partition('-')
        pages.update(range(int(first), int(last or first) + 1))
    return pages


def catalog_pages(ocr_dir, ocr_stem, tail=20, min_lines=30, max_average=16):
    """Back-matter catalog pages: among the last `tail` pages, those with many
    short lines (a publisher's list of titles), unlike body text (about 18
    lines of 40 characters per page in these paperbacks)."""
    import json
    paths = sorted(ocr_dir.glob(f'{ocr_stem}_*.json'))
    found = set()
    for path in paths[-tail:]:
        texts = [item['text'] for item in json.loads(path.read_text())['contents'][0]]
        if len(texts) >= min_lines and sum(map(len, texts)) / len(texts) < max_average:
            found.add(int(path.stem.rsplit('_', 1)[1]))
    return found


def load_corrections(path):
    """{(page, line_id): [row]} from a corrections TSV (id, page, line_id, left, from, to, right)."""
    found = {}
    for row in read_tsv(path, required=CORRECTIONS, optional=path is None):
        found.setdefault((int(row['page']), int(row['line_id'])), []).append(row)
    return found


def apply_corrections(text, rows, key):
    """Replace each row's from with to where its left/right context still matches
    exactly once, so a stale correction stops the build instead of landing elsewhere."""
    for row in rows:
        old = row['left'] + row['from'] + row['right']
        if text.count(old) != 1:
            raise ValueError(f'correction does not match line {key}: {row["id"]}')
        text = text.replace(old, row['left'] + row['to'] + row['right'])
    return text


WIDTH = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}

def bare(text):
    # Spaces are not counted, and full-width ASCII (？, Ａ) counts as half-width:
    # the width is a mechanical choice for the ePub stage, not an OCR error.
    return re.sub(r'\s', '', text).translate(WIDTH)
