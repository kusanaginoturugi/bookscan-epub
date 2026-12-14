#!/usr/bin/env python3
"""Convert work/searchable/SLUG/lines.tsv into Aozora Bunko format text + cover image
for AozoraEpub3.

Uses line coordinates (y0 indentation, y1 line-end slack, x column gaps) to rebuild
paragraphs, scene breaks, and chapter headings (with sequential chapter-number repair).
Figures NDLOCR-Lite found in the body (図版 blocks) are cut from the source PDF into
images/ next to the text and put in as 挿絵 with their 図N caption; text inside them
is left out. Pages that are mostly text can be put in whole from the 2x
super-resolved scan (see figures.tsv below).
"""

import argparse
import csv
import difflib
import json
import re
import shutil
import statistics
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import pypdfium2
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'bin'))
from text_layer_utils import catalog_pages, fix_bracket_ocr_quirks, fix_brackets, normalize_ruby, parse_pages, ruby_script  # noqa: E402

OPEN_BRACKETS = set('「『（〝〈《【〔')
END_PUNCT = set('。！？?!」』）〟〉》】〕…―')
HEADING_WORDS = {'プロローグ', 'エピローグ', 'まえがき', '解説', 'あとがき', '訳者あとがき', '読者あとがき',
                 '文庫版訳者あとがき', '文庫版あとがき', 'テクニカル・ノート', '登場人物', '序章', '終章'}
# Part title such as 第一部理性を重視する心霊術師 (the contents page lists them too, with leaders)
PART_RE = re.compile(r'(第[一二三四五六七八九十]+部)\s*(.*)')
# Chapter prefix such as 第一章 or 第一章ラマー or 第1章 旅立ち
CHAPTER_PREFIX_RE = re.compile(r'^(第[一二三四五六七八九十百0-9０-９]+[章節話回])[\s　]*(.*)$')
# Numbered chapter with title such as 1高等政策 or 12 きわどい勝負
NUM_TITLE_RE = re.compile(r'^([0-9０-９]{1,2})[\s　]*([^\d０-９\s　.・].*)$')
# A part page that holds only a Roman numeral (Ⅰ, Ⅱ, ...; fix misreads with overrides.tsv)
ROMAN_PART_RE = re.compile(r'[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]')


def load_catalog(source_pdf):
    with (ROOT / 'data/bookscan-catalog.tsv').open(newline='') as handle:
        for row in csv.DictReader(handle, delimiter='\t'):
            if row['source'] == source_pdf:
                return row
    return {}


PROTECT_RE = re.compile(r'(｜[^《]+《[^》]+》|※?［＃[^］]+］)')


def escape_aozora(text):
    """Escape literal Aozora ruby delimiters in body text."""
    return (text.replace('｜', '※［＃縦線、1-1-35］')
                .replace('《', '※［＃始め二重山括弧、1-1-52］')
                .replace('》', '※［＃終わり二重山括弧、1-1-53］'))


def _format_vertical_segment(text):
    """Adjust ASCII punctuation and Latin/digit runs for AozoraEpub3 vertical layout."""
    text = fix_brackets(text)
    # Remove spaces between Japanese characters, keep spaces between Latin words.
    text = re.sub(r'(?<![A-Za-z0-9,.:;!?\'"\)])[ \u3000]+', '', text)
    text = re.sub(r'[ \u3000]+(?![A-Za-z0-9(\'"“])', '', text)
    # Single ? or ! -> full-width; 2-char combos like !? -> explicit tcy.
    text = re.sub(r'(?<![!?])\?(?![!?])', '？', text)
    text = re.sub(r'(?<![!?])!(?![!?])', '！', text)
    text = re.sub(r'(?<![!?])([!?]{2})(?![!?])', r'\1［＃「\1」は縦中横］', text)
    # Parentheses: keep half-width only when paired around ASCII inside Latin context.
    def _paren(m):
        inner = m.group(1)
        start, end = m.span()
        before = text[start - 1] if start > 0 else ''
        after = text[end] if end < len(text) else ''
        latin_ctx = (before.isascii() and (before.isalpha() or before == ' ')) or (
            after.isascii() and (after.isalpha() or after == ' '))
        if inner and inner.isascii() and re.search(r'[A-Za-z]', inner) and latin_ctx:
            return f'\x00{inner}\x01'
        return f'（{inner}）'
    text = re.sub(r'\(([^()]*)\)', _paren, text)
    text = text.replace('(', '（').replace(')', '）').replace('\x00', '(').replace('\x01', ')')
    text = re.sub(r'(?<![0-9A-Za-z])/(?![0-9A-Za-z])', '／', text)
    # Use U+2014 EM DASH instead of U+2015 HORIZONTAL BAR so vertical 'vert' glyph centers cleanly.
    text = text.replace('\u2015', '\u2014')
    # Full-width alphanumeric/code tokens without lowercase (e.g. MB-3076/K2/E, 730289C/EX, 5T, 6G).
    # Must run before 2-digit tcy and 1-digit full-width rules so 'K2/12' and 'A/5' stay intact.
    # Map '-' to U+2014 to match the centered vertical bar printed in Japanese paperbacks (e.g. ＭＢ―３０７６).
    fw_code = str.maketrans(
        'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/-',
        'ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ０１２３４５６７８９／\u2014',
    )
    def _code_to_fw(m):
        tok = m.group(1)
        if re.search(r'[A-Z]', tok) and re.search(r'[0-9/\-]', tok):
            return tok.translate(fw_code)
        return tok
    text = re.sub(r'(?<![0-9A-Za-z.\-])([A-Z0-9]+(?:[/-][A-Z0-9]+)*)(?![0-9A-Za-z]|[.\-][0-9A-Za-z])', _code_to_fw, text)
    # Standalone 2-digit numbers -> explicit tcy (合字).
    text = re.sub(r'(?<![0-9A-Za-z.\-])([0-9]{2})(?![0-9A-Za-z.\-])', r'\1［＃「\1」は縦中横］', text)
    # Full-width single-digit numbers when standalone in Japanese context.
    fw_digits = str.maketrans('0123456789', '０１２３４５６７８９')
    text = re.sub(r'(?<![0-9A-Za-z.\-])([0-9])(?![0-9A-Za-z.\-])', lambda m: m.group(1).translate(fw_digits), text)
    # Standalone multi-letter Roman numerals -> Unicode Roman numeral glyphs (upright in vertical text).
    roman = {'II': 'Ⅱ', 'III': 'Ⅲ', 'IV': 'Ⅳ', 'VI': 'Ⅵ', 'VII': 'Ⅶ', 'VIII': 'Ⅷ', 'IX': 'Ⅸ', 'XI': 'Ⅺ', 'XII': 'Ⅻ'}
    text = re.sub(
        r'(?<![A-Za-z0-9])(XII|XI|VIII|VII|VI|IX|IV|III|II)(?![A-Za-z0-9])',
        lambda m: roman[m.group(1)],
        text,
    )
    # Full-width short all-caps acronyms (1-4 chars, e.g. SF, P, UNSA, IDCC) not touching lowercase.
    fw_upper = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ')
    text = re.sub(r'(?<![A-Za-z0-9])([A-Z]{1,4})(?![A-Za-z0-9])', lambda m: m.group(1).translate(fw_upper), text)
    # Full-width standalone single lowercase letters in Japanese context (e.g. xは2, 底e, x軸, h—リンク).
    fw_lower = str.maketrans('abcdefghijklmnopqrstuvwxyz', 'ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ')
    text = re.sub(r'(?<![A-Za-z0-9\s(\'\"“.\-])([a-z])(?![A-Za-z0-9\s)\'\"”.\-])',
                  lambda m: m.group(1).translate(fw_lower), text)
    return text


def format_vertical_text(text):
    """Format body text while protecting Aozora ruby and annotation tags."""
    # Leading list markers like (1), (a), (b) -> explicit tate-chu-yoko followed by full-width space.
    m = re.match(r'^(\([0-9a-zA-Z]{1,2}\))[ \u3000]*', text)
    if m:
        marker = m.group(1)
        rest = text[m.end():]
        prefix = f'{marker}［＃「{marker}」は縦中横］' + ('　' if rest else '')
        parts = PROTECT_RE.split(rest)
        return prefix + ''.join(part if i % 2 else _format_vertical_segment(part) for i, part in enumerate(parts))
    parts = PROTECT_RE.split(text)
    return ''.join(part if i % 2 else _format_vertical_segment(part) for i, part in enumerate(parts))


def _repair_chapter_chain(texts, parsed):
    """Core anchor-chain repair on a pre-parsed integer list."""
    n = len(texts)
    if n < 2:
        return list(texts), []
    # Longest valid anchor chain: j - i <= val[j] - val[i] <= j - i + 3
    dp = [1 if v is not None else 0 for v in parsed]
    prev = [-1] * n
    for j in range(n):
        if parsed[j] is None:
            continue
        for i in range(j):
            if parsed[i] is not None and (j - i) <= parsed[j] - parsed[i] <= (j - i) + 3 and dp[i] + 1 > dp[j]:
                dp[j] = dp[i] + 1
                prev[j] = i
    best_end = max(range(n), key=lambda i: (dp[i], -i))
    if dp[best_end] < 2:
        return list(texts), []
    anchors = []
    cur = best_end
    while cur != -1:
        anchors.append(cur)
        cur = prev[cur]
    anchors.reverse()

    out = list(texts)
    for pos in anchors:
        out[pos] = str(parsed[pos])

    def _has_chain(sub):
        sub_out, _ = repair_chapter_numbers(sub)
        sub_parsed = [int(m.group(1)) if (m := re.fullmatch(r'([0-9０-９]+)[.・]?', s)) else None for s in sub]
        for j in range(len(sub_parsed)):
            if sub_parsed[j] is None:
                continue
            for i in range(j):
                if sub_parsed[i] is not None and (j - i) <= sub_parsed[j] - sub_parsed[i] <= (j - i) + 3:
                    return True, sub_out
        return False, None

    # Handle prefix before first anchor
    first = anchors[0]
    if first > 0:
        if parsed[first] - first == 1:
            for pos in range(first):
                out[pos] = str(pos + 1)
        else:
            has_sub, sub_out = _has_chain(texts[:first])
            sub_last = int(sub_out[-1]) if (has_sub and sub_out[-1].isdigit()) else None
            if has_sub and (sub_last is not None and (sub_last < parsed[first] or parsed[first] <= 3)):
                out[:first] = sub_out
            else:
                for pos in range(first):
                    expected = parsed[first] - (first - pos)
                    if expected >= 1:
                        out[pos] = str(expected)

    # Fill strictly between adjacent anchors only when gap matches index distance uniquely
    for a, b in zip(anchors, anchors[1:]):
        if parsed[b] - parsed[a] == b - a:
            for pos in range(a + 1, b):
                out[pos] = str(parsed[a] + (pos - a))

    # Handle suffix after last anchor
    last = anchors[-1]
    if last + 1 < n:
        has_sub, sub_out = _has_chain(texts[last + 1:])
        if has_sub:
            out[last + 1:] = sub_out
        else:
            for pos in range(last + 1, n):
                v = parsed[pos]
                expected = parsed[last] + (pos - last)
                if v is not None and parsed[last] < v <= expected + 10:
                    out[pos] = str(v)
                else:
                    out[pos] = str(expected)

    repaired = [(pos, texts[pos], out[pos]) for pos in range(n) if out[pos] != texts[pos]]
    return out, repaired


def repair_chapter_numbers(texts):
    """Repair misread numeric chapter headings without overwriting valid ones when headings are missed.

    Also handles doubled-digit OCR misreads on early single-digit chapters (e.g. '11','22','33' -> 1,2,3)
    by comparing the raw anchor chain against one where doubled digits in positions 0..8 map to 1..9.
    """
    n = len(texts)
    if n < 2:
        return list(texts), []
    raw_parsed = []
    dedup_parsed = []
    for idx, t in enumerate(texts):
        m = re.fullmatch(r'([0-9０-９]+)[.・]?', t)
        v = int(m.group(1)) if m else None
        raw_parsed.append(v)
        # In the first 9 chapters, a doubled digit (11..99) matching idx+1 (within +-2) is a classic OCR quirk.
        if v is not None and idx < 9 and 11 <= v <= 99 and (v // 10 == v % 10) and abs((v % 10) - (idx + 1)) <= 2:
            dedup_parsed.append(v % 10)
        else:
            dedup_parsed.append(v)

    def _chain_len(p):
        dp = [1 if v is not None else 0 for v in p]
        for j in range(n):
            if p[j] is None:
                continue
            for i in range(j):
                if p[i] is not None and (j - i) <= p[j] - p[i] <= (j - i) + 3 and dp[i] + 1 > dp[j]:
                    dp[j] = dp[i] + 1
        return max(dp)

    if dedup_parsed != raw_parsed and _chain_len(dedup_parsed) >= _chain_len(raw_parsed):
        return _repair_chapter_chain(texts, dedup_parsed)
    return _repair_chapter_chain(texts, raw_parsed)


BRACKET_PAIRS = {'「': '」', '『': '』', '（': '）', '【': '】', '〖': '〗', '〈': '〉', '〔': '〕', '〝': '〟'}
BRACKET_CLOSE = {v: k for k, v in BRACKET_PAIRS.items()}


def check_brackets(out_lines):
    """Return list of (lineno, msg, context) for unmatched brackets (skipping multi-paragraph 「/【)."""
    issues = []
    cleaned = [re.sub(r'※?［＃[^］]+］', '', re.sub(r'｜([^《]+)《[^》]+》', r'\1', ln)) for ln in out_lines]
    for idx, clean in enumerate(cleaned):
        next_clean = cleaned[idx + 1] if idx + 1 < len(cleaned) else ''
        stack = []
        for pos, ch in enumerate(clean):
            if ch in BRACKET_PAIRS:
                stack.append((ch, pos))
            elif ch in BRACKET_CLOSE:
                if stack and stack[-1][0] == BRACKET_CLOSE[ch]:
                    stack.pop()
                else:
                    found = next((k for k in range(len(stack) - 1, -1, -1) if stack[k][0] == BRACKET_CLOSE[ch]), None)
                    if found is not None:
                        for u_ch, u_pos in stack[found + 1:]:
                            issues.append((idx + 1, f'unclosed {u_ch} before {ch}', clean[max(0, u_pos - 8):u_pos + 12]))
                        stack = stack[:found]
                    else:
                        top = stack[-1][0] if stack else None
                        issues.append((idx + 1, f'mismatch close {ch} (top={top})', clean[max(0, pos - 12):pos + 8]))
                        if stack and stack[-1][0] != '「':
                            stack.pop()
        for ch, pos in stack:
            if ch in ('「', '【') and next_clean.startswith(ch):
                continue
            issues.append((idx + 1, f'unclosed {ch}', clean[max(0, pos - 8):pos + 14]))
    return issues


def _format_heading_num(num_str):
    num_str = unicodedata.normalize('NFKC', num_str)
    if re.fullmatch(r'[0-9]{2}', num_str):
        return f'{num_str}［＃「{num_str}」は縦中横］'
    if re.fullmatch(r'[0-9]', num_str):
        return num_str.translate(str.maketrans('0123456789', '０１２３４５６７８９'))
    return format_vertical_text(num_str)


def format_chapter_heading(text):
    """Format '第一章ラマー' -> '第一章　ラマー' or '1高等政策' -> '１　高等政策'."""
    t = text.strip()
    m = CHAPTER_PREFIX_RE.fullmatch(t)
    if m:
        head = format_vertical_text(m.group(1))
        rest = m.group(2).strip()
        return f'{head}　{format_vertical_text(rest)}' if rest else head
    m = NUM_TITLE_RE.fullmatch(t)
    if m:
        num = _format_heading_num(m.group(1))
        rest = m.group(2).strip()
        return f'{num}　{format_vertical_text(rest)}'
    return None


def is_chapter_heading(line, med_y0, med_dx, dx_before, dx_after, is_first_on_page, is_last_on_page, alone=False):
    t = line['text'].strip()
    plain = shown(t)
    if not plain or len(plain) > 30:
        return False
    # Heading is indented down from body top and separated by large column gaps (or page edges).
    indented_down = line['y0'] >= med_y0 + 75
    has_after_gap = is_last_on_page or dx_after >= 1.5 * med_dx
    has_before_gap = is_first_on_page or dx_before >= 1.7 * med_dx
    # A known word opening the page needs no indent (訳者あとがき can sit near the top).
    norm_word = re.sub(r'[←→/／\s　]+', '', plain)
    if len(plain) <= 14 and norm_word in HEADING_WORDS and (indented_down or (is_first_on_page and has_after_gap)) and (has_after_gap or is_first_on_page):
        return True
    # Chapter number (often misread as '11', '22', '3.', '80', '81' on 1-2 digit numbers)
    if len(plain) <= 12 and indented_down and has_before_gap and has_after_gap and line['h'] <= 60 and re.fullmatch(r'[0-9０-９一二三四五六七八九十.・]+', t):
        return True
    # '第一章' / '第一章　ラマー' etc.
    if (CHAPTER_PREFIX_RE.fullmatch(plain) and '…' not in plain and '・・' not in plain
            and (alone or (has_before_gap and has_after_gap and (indented_down or line['y0'] >= med_y0 + 60)))):
        return True
    # '1高等政策' / '12 きわどい勝負' (numbered chapter with title, indented down with column gaps)
    if (len(plain) <= 25 and indented_down and has_before_gap and has_after_gap
            and NUM_TITLE_RE.fullmatch(plain) and plain[-1] not in '。、」』' and '…' not in plain):
        return True
    return False


def shown(text):
    """Text as printed, without ruby markup (line texts already carry ｜…《…》)."""
    return re.sub(r'《[^》]*》|｜', '', text)


def part_heading(line, is_first_on_page, alone=False):
    """Return the part title ('第一部　動員') when the line opens a part, else None."""
    t = line['text'].strip()
    if alone and ROMAN_PART_RE.fullmatch(t):
        return t
    m = PART_RE.fullmatch(t)
    if not m or not is_first_on_page or len(shown(t)) > 25 or '…' in t or '・・' in t:
        return None
    return f'{m[1]}　{format_vertical_text(m[2])}' if m[2] else m[1]


def toc_key(text):
    return re.sub(r'\s', '', unicodedata.normalize('NFKC', shown(text)))


def detect_toc_pages(by_page):
    """Auto-detect front-matter contents pages (within first 20 pages, starting with '目次')."""
    toc = set()
    for p in sorted(by_page):
        if p > 20:
            break
        ls = by_page[p]
        if any(re.fullmatch(r'目\s*次', l['raw_text'].strip()) for l in ls[:3]):
            toc.add(p)
            # Include immediately following continuation pages if they look like TOC (short lines, no long body)
            nxt = p + 1
            while nxt in by_page and nxt <= p + 4:
                nls = by_page[nxt]
                if not nls or any(l['vertical'] and l['h'] >= 1000 for l in nls):
                    break
                if any(re.search(r'[…‥・.]{2,}|[0-9０-９一二三四五六七八九十〇百]+$', l['raw_text'].strip()) for l in nls):
                    toc.add(nxt)
                    nxt += 1
                else:
                    break
            break
    return toc


def toc_titles(by_page, pages):
    """Chapter titles from contents pages: the text before the leader dots, without
    the page number (OCR often garbles both, so matching is fuzzy)."""
    titles = []
    for p in sorted(pages):
        for l in by_page.get(p, []):
            t = re.split(r'[…‥・.]{2,}', l['raw_text'])[0].strip()
            t = re.sub(r'[\s0-9０-９%口〃]+$', '', t)
            if len(t) < 2 or t == '目次' or t[0] in '―—' or re.fullmatch(r'[0-9IⅠⅡⅢl|\-.]+', t):
                continue
            titles.append(toc_key(t))
            # Also store variant with trailing kanji page numbers stripped (e.g. '1高等政策一〇' -> '1高等政策')
            t_no_kanji = re.sub(r'[一二三四五六七八九十〇百]+$', '', t).strip()
            if len(t_no_kanji) >= 2 and t_no_kanji != t:
                titles.append(toc_key(t_no_kanji))
    return titles


def matches_toc(text, titles):
    k = toc_key(text)
    return len(k) >= 2 and any(difflib.SequenceMatcher(None, k, t).ratio() >= 0.85 for t in titles)


def is_byline(line, med_y0, page_y1):
    """Author name set low under an afterword or essay title (川又千秋, 永瀬 唯)."""
    t = re.sub(r'\s', '', shown(line['text']))
    return (line['vertical'] and 0 < len(t) <= 8 and line['y0'] >= med_y0 + 900
            and line['y1'] >= page_y1 - 80)


FIGURE_MIN = 200   # px at 300 dpi (17 mm); smaller 図版 blocks are ornaments
FIGURE_DPI = 300   # NDLOCR-Lite reads the source PDF rendered at this resolution
# Longest side of an image in the EPUB: a reader shows a page about 1650 px high
# (Kindle Paperwhite, Kobo Libra); pages of text get more, for zooming in.
FIGURE_MAX = 1600
TEXT_PAGE_MAX = 2000
CAPTION_RE = re.compile(r'(図|写真|表|地図)\s*[0-9０-９]')


def format_caption(text):
    """図1シャトル… -> 図１　シャトル…; a horizontal caption's , . (not in 1,000 or 2.5) -> ，．"""
    text = re.sub(r'(?<![0-9A-Za-z]),\s*', '，', text)
    text = re.sub(r'(?<![0-9A-Za-z])\.', '．', text)
    # After the body formatting, which closes up spaces between Japanese.
    text = format_vertical_text(text)
    return re.sub(r'^((?:図|写真|表|地図)[0-9０-９]+(?:［＃「[0-9]+」は縦中横］)?)\s*', '\\1　', text)


def load_figures(xml_path):
    """Boxes (x0, y0, x1, y1) of the 図版 blocks on one OCR page."""
    if not xml_path.exists():
        return []
    boxes = []
    for b in ET.parse(xml_path).iter('BLOCK'):
        if b.get('TYPE') != '図版':
            continue
        x, y, w, h = (int(b.get(k)) for k in ('X', 'Y', 'WIDTH', 'HEIGHT'))
        if w >= FIGURE_MIN and h >= FIGURE_MIN:
            boxes.append((x, y, x + w, y + h))
    return boxes


def load_yomitoku_figures(json_path):
    """Boxes (x0, y0, x1, y1) of YomiToku figure blocks on one page (300 dpi, same as NDL)."""
    if not json_path or not json_path.exists():
        return []
    data = json.loads(json_path.read_text(encoding='utf-8'))
    boxes = []
    for fig in data.get('figures', []):
        box = fig.get('box')
        if not box or len(box) != 4:
            continue
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        if (x1 - x0) >= FIGURE_MIN and (y1 - y0) >= FIGURE_MIN:
            boxes.append((x0, y0, x1, y1))
    return boxes


def merge_figure_boxes(boxes, pad=20):
    """Merge overlapping or near-touching figure boxes into their bounding unions."""
    boxes = list(boxes)
    merged = True
    while merged:
        merged = False
        out = []
        while boxes:
            a = boxes.pop(0)
            i = 0
            while i < len(boxes):
                b = boxes[i]
                if not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1]):
                    a = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                    boxes.pop(i)
                    merged = True
                else:
                    i += 1
            out.append(a)
        boxes = out
    return boxes


def inside(line, box, pad=10):
    cx, cy = (line['x0'] + line['x1']) / 2, (line['y0'] + line['y1']) / 2
    return box[0] - pad <= cx <= box[2] + pad and box[1] - pad <= cy <= box[3] + pad


def take_caption(lines, box, used):
    """Caption lines next to a figure: one starting with 図N or 写真N within 250px
    of it, and the lines stacked against that one (a caption runs 2-3 lines).
    Body columns (vertical, 600px or longer) are never taken, even if one opens
    with 図N where the text refers to a figure."""
    lines = [l for l in lines if not (l['vertical'] and l['h'] >= 600)]
    def gap(l):
        dx = max(box[0] - l['x1'], l['x0'] - box[2], 0)
        dy = max(box[1] - l['y1'], l['y0'] - box[3], 0)
        return max(dx, dy)
    starts = [l for l in lines if id(l) not in used and CAPTION_RE.match(shown(l['text'])) and gap(l) <= 250]
    if not starts:
        return []
    cap = [min(starts, key=gap)]
    while True:
        last = cap[-1]
        if last['vertical']:  # next column to the left, top aligned
            nxt = [l for l in lines if id(l) not in used and l not in cap and l['vertical']
                   and 0 < last['x0'] - l['x1'] <= last['w'] and abs(l['y0'] - last['y0']) <= 40]
        else:  # next row below, left aligned (a misread line can span the caption: step by tops)
            step = 2 * min(c['h'] for c in cap)
            nxt = sorted((l for l in lines if id(l) not in used and l not in cap and not l['vertical']
                          and 0 < l['y0'] - last['y0'] <= step and abs(l['x0'] - cap[0]['x0']) <= 60),
                         key=lambda l: l['y0'])
        # Vertical captions stop at four lines (a guard against body columns); a
        # horizontal one stops when the rows end (Feynman's 図7 runs five rows).
        if not nxt or len(cap) >= (4 if last['vertical'] else 8):
            return cap
        cap.append(nxt[0])


def is_colophon_page(lines):
    joined = ' '.join(l['text'] for l in lines)
    hits = sum(w in joined for w in ('検印', '発行', '印刷', '発行所', '定価', '訳者紹介', '装幀', '装丁'))
    return hits >= 2


def extract_cover(pdf_path, out_jpg):
    doc = pypdfium2.PdfDocument(str(pdf_path))
    img = doc[0].render(scale=200 / 72).to_pil().convert('RGB')
    img.save(out_jpg, quality=90)
    doc.close()


FULL_WIDTH_LATIN = str.maketrans(
    'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-',
    'ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ０１２３４５６７８９\u2014')


# Who decided a ruby, strongest first, where rubies of different blocks cover the same
# characters. A ruby that runs over a line break and has opened on the line before always
# closes. A person's "keep" puts the pair they checked over the machine's.
HIRAGANA = re.compile(r'[ぁ-ゖ]')
PRIO = {'close': 9, 'human': 3, 'model': 2, 'keep': 1.5, 'machine': 1}


def trim_machine_ruby(base, ruby):
    """The machine's base and ruby with stray kana trimmed, or None for a likely misaligned
    ruby. A person's and the models' rubies are put as they are."""
    # Trim leading hiragana on pure-hiragana ruby (e.g. てて屯/たむろ -> 屯/たむろ)
    if re.fullmatch(r'[ぁ-ゖー]+', ruby):
        while len(base) >= 2 and ('\u3041' <= base[0] <= '\u3096') and not ruby.startswith(base[0]):
            base = base[1:]
    # Trim common trailing hiragana okurigana (e.g. 掻いた/かいた -> 掻/か, 穿った/うがつた -> 穿/うが) and stray trailing hiragana
    trimmed_tail = False
    while (len(base) >= 2 and len(ruby) >= 2 and ('\u3041' <= base[-1] <= '\u3096') and
           (base[-1] == ruby[-1] or (base[-1] != 'っ' and normalize_ruby(base[-1]) == ruby[-1]) or
            (trimmed_tail and base[-1] == 'っ' and ruby[-1] == 'つ'))):
        base, ruby = base[:-1], ruby[:-1]
        trimmed_tail = True
    while len(base) >= 2 and ('\u3041' <= base[-1] <= '\u3096') and not ruby.endswith(base[-1]):
        base = base[:-1]
    # Skip likely misaligned rubies whose base has no kanji or Latin letter, except
    # katakana ruby over a hiragana word (さよなら《グツドバイ》)
    if not any(('\u4e00' <= c <= '\u9fff') or c in '々〆ヶ' or ('A' <= c <= 'Z') or ('a' <= c <= 'z') or c.isdigit() for c in base) \
            and not (re.fullmatch(r'[ぁ-ゖ]{2,}', base) and re.fullmatch(r'[ァ-ヺー・Ａ-Ｚａ-ｚ]{3,}', ruby)):
        return None
    return base, ruby


def apply_ruby(text, entries, placed=None, missed=None):
    """Insert Aozora ruby ｜base《ruby》 at the occurrence closest to each entry's pos, and
    escape literal Aozora delimiters outside inserted ruby tags.

    entries are dicts (pos, base, ruby, tail, origin, src). The stronger origin (PRIO)
    goes first, so where two rubies cover the same characters the stronger one stays,
    whatever order they sit in. placed gets (start, end, entry) for each ruby put;
    missed gets (entry, blocker) for a person's or a model's ruby not put, blocker being
    the entry that holds its characters (None if its base is not in the line)."""
    if not entries:
        return escape_aozora(text)
    def near(e):
        """Span of the occurrence of e's base closest to its pos (within 8), or None."""
        hits = [i for i in range(len(text)) if text.startswith(e['base'], i) and abs(i - e['pos']) <= 8]
        i = min(hits, key=lambda i: abs(i - e['pos']), default=None)
        return None if i is None else (i, i + len(e['base']))

    # A model's fix on a piece of a word does not break the machine's ruby on the whole
    # word (超過激《ちようかげき》 stays when a piece read 激《げき》): it goes to a person.
    # A person's own fix always goes in.
    wholes = [(near(m), m) for m in entries if m['origin'] == 'machine' and m['tail'] == 0]
    wholes = [(s, m) for s, m in wholes if s]
    placements = []
    used = [None] * len(text)
    for e in sorted(entries, key=lambda e: (-PRIO[e['origin']], e['pos'])):
        if e['origin'] == 'model' and e['tail'] == 0:
            s = near(e)
            whole = next((m for w, m in wholes if w[0] <= s[0] and s[1] <= w[1] and w != s), None) if s else None
            if whole:
                if missed is not None:
                    missed.append((e, whole))
                continue
        base, ruby, tail = e['base'], e['ruby'], e['tail']
        if tail > 0:        # opens at the line end: ｜今 (日《きよう》 on the next line)
            head = base[:-tail]
            i0 = len(text) - len(head)
            if not any(used[i0:]):
                used[i0:] = [e] * len(head)
                placements.append((i0, len(text), head, None, e))
            elif missed is not None and e['origin'] in ('human', 'model'):
                missed.append((e, next(u for u in used[i0:] if u)))
            continue
        if tail < 0:        # the rest of a base from the line before: 日《きよう》
            if not any(used[:len(base)]):
                used[:len(base)] = [e] * len(base)
                placements.append((0, len(base), base, ('close', ruby), e))
            continue
        ruby = normalize_ruby(ruby)
        best_idx, best_dist, blocker = None, 10**9, None
        start = 0
        while True:
            idx = text.find(base, start)
            if idx < 0:
                break
            d = abs(idx - e['pos'])
            holder = next((u for u in used[idx:idx + len(base)] if u), None)
            if holder is None:
                if d < best_dist:
                    best_dist, best_idx = d, idx
            elif d <= 8 and blocker is None:
                blocker = holder
            start = idx + 1
        if best_idx is not None and best_dist <= 8:
            used[best_idx:best_idx + len(base)] = [e] * len(base)
            placements.append((best_idx, best_idx + len(base), base, ruby, e))
        elif missed is not None and e['origin'] in ('human', 'model'):
            missed.append((e, blocker))
    out = []
    pos = 0
    for i0, i1, base, ruby, e in sorted(placements, key=lambda p: p[0]):
        if placed is not None:
            placed.append((i0, i1, e))
        out.append(escape_aozora(text[pos:i0]))
        if re.fullmatch(r'[A-Za-z0-9０-９\-]+', base):
            # Latin letters under ruby stand upright, one to a ruby piece, as printed (ＯＥＤＩＰＡ《エデイパ》).
            base = base.translate(FULL_WIDTH_LATIN)
        if ruby is None:
            out.append(f'｜{escape_aozora(base)}')
        elif isinstance(ruby, tuple):
            out.append(f'{escape_aozora(base)}《{ruby[1]}》')
        else:
            out.append(f'｜{escape_aozora(base)}《{ruby}》')
        pos = i1
    out.append(escape_aozora(text[pos:]))
    return ''.join(out)


def load_ruby(ruby_path, decisions_path):
    """{(page, line_id): [entry]} from ruby-aligned.tsv and ruby-decisions.tsv, and the
    places where a person and the models decided differently on one block.

    A block gets the strongest decision made on it (a person's fix or drop, then the
    models', then a person's keep), matched by the OCR block (the id without the +N that align-ruby.py gives the
    pieces of a split block), where it sat and the base the machine had there: the +N and
    the bases move when align-ruby.py changes. A block with no decision, or only a person's
    "ok" or "keep", keeps the machine's ruby."""
    def tsv(path):
        if not path or not path.exists():
            return []
        with path.open(newline='') as handle:
            return list(csv.DictReader(handle, delimiter='\t'))

    rank = {'human': 3, 'model': 2}
    by_block, disputes = {}, []
    for d in tsv(decisions_path):
        if d['choice'] == 'confirm':
            # "ok" only marks a place checked. "keep" holds the ruby a person checked on
            # the print (後退《あとずさ》 where the dictionary says あとじさ), kept while its
            # base is the machine's, or holds it with no kana between: a base over a particle
            # (兜と鎧《かぶとよろい》) was two rubies joined by mistake, now aligned apart.
            if not (d['base'] and d['ruby'] and d['mbase'] and (d['base'] == d['mbase'] or
                    (d['mbase'] in d['base'] and not HIRAGANA.search(d['base'])))):
                continue
            strength = 1.5
        else:
            strength = rank[d['source']]
        key = (d['src_id'].split('+')[0], int(d['char_pos']), d['mbase'])
        by_block.setdefault(key, []).append((strength, d))
    decided = {}
    for key, ds in by_block.items():
        ds.sort(key=lambda x: -x[0])
        top = ds[0][1]
        decided[key] = top
        for _, d in ds[1:]:
            if d['source'] != top['source'] and \
                    (d['choice'], d['base'], normalize_ruby(d['ruby'])) != (top['choice'], top['base'], normalize_ruby(top['ruby'])):
                disputes.append((key, top, d))

    def entry(pos, base, ruby, tail, origin, src):
        return {'pos': pos, 'base': base, 'ruby': ruby, 'tail': tail, 'origin': origin, 'src': src}

    by_line = {}
    for r in tsv(ruby_path):
        page, lid, pos = int(r['page']), int(r['line_id']), int(r['char_pos'])
        mbase = '' if r.get('merged_into') else (r.get('base') or '')
        if (r.get('id', '').split('+')[0], pos, mbase) in decided:
            continue                            # the decision goes in below
        base, ruby = r.get('base', ''), ruby_script(r.get('raw_ruby', ''), r.get('ruby', ''))
        if not (base and ruby):
            continue
        tail = int(r.get('tail') or 0)
        if tail <= 0:
            trimmed = trim_machine_ruby(base, ruby)
            if not trimmed:
                continue
            base, ruby = trimmed
        by_line.setdefault((page, lid), []).append(entry(pos, base, ruby, tail, 'machine', r.get('id', '')))
    for (_, pos, _), d in decided.items():
        if d['choice'] == 'drop' or not (d['base'] and d['ruby']):
            continue
        origin = 'keep' if d['choice'] == 'confirm' else d['source']
        by_line.setdefault((int(d['page']), int(d['line_id'])), []).append(
            entry(pos, d['base'], normalize_ruby(d['ruby']), int(d['tail'] or 0), origin, d['src_id']))
    return by_line, disputes


def write_ruby_final(epub_dir, placed, missed, disputes):
    """ruby-final.tsv: every ruby the text got, and who decided it. ruby-disputes.tsv: the
    places where a person and the models disagree, or where a person's or a model's ruby
    could not go in (its base is not in the line, or a stronger ruby holds it)."""
    show = lambda e: f"{e['base']}《{e['ruby']}》"
    with (epub_dir / 'ruby-final.tsv').open('w', newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(['page', 'line_id', 'start', 'end', 'base', 'ruby', 'origin', 'src_id'])
        for page, lid, i0, i1, e in sorted(placed, key=lambda x: x[:3]):
            w.writerow([page, lid, i0, i1, e['base'], e['ruby'], e['origin'], e['src']])
    rows = []
    for _, top, other in disputes:
        page, lid = int(top['page']), int(top['line_id'])
        pair = lambda d: 'DROP' if d['choice'] == 'drop' else f"{d['base']}《{d['ruby']}》"
        rows.append([page, lid, 'same block', top['source'], top['src_id'], pair(top),
                     other['source'], other['src_id'], pair(other), ''])
    for page, lid, e, blocker, text in missed:
        if blocker is None:
            rows.append([page, lid, 'not in line', e['origin'], e['src'], show(e), '', '', '', text])
        elif blocker['origin'] != 'close' and show(blocker) != show(e):     # not the same ruby twice
            rows.append([page, lid, 'covered', e['origin'], e['src'], show(e),
                         blocker['origin'], blocker['src'], show(blocker), text])
    with (epub_dir / 'ruby-disputes.tsv').open('w', newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(['page', 'line_id', 'kind', 'origin', 'src_id', 'ruby', 'other_origin', 'other_src_id', 'other_ruby', 'line'])
        w.writerows(sorted(rows, key=lambda r: (r[0], r[1])))
    kinds = {}
    for r in rows:
        kinds[r[2]] = kinds.get(r[2], 0) + 1
    print(f'{len(placed)} rubies -> {epub_dir / "ruby-final.tsv"}')
    if rows:
        print(f'warning: {len(rows)} ruby dispute(s) -> {epub_dir / "ruby-disputes.tsv"}: '
              + ', '.join(f'{k} {n}' for k, n in sorted(kinds.items())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work_dir', type=Path, help='work/searchable/SLUG directory')
    parser.add_argument('output_txt', type=Path, help='output Aozora Bunko UTF-8 text file')
    parser.add_argument('--source', required=True, help='source PDF filename in data/bookscan-catalog.tsv')
    parser.add_argument('--cover-out', type=Path, help='save page 1 of source PDF as cover JPEG')
    parser.add_argument('--ruby', type=Path, help='ruby.tsv from bin/extract-ruby.py')
    parser.add_argument('--ruby-decisions', type=Path,
                        help="ruby-decisions.tsv (bin/import-ruby-decisions.py): a person's and the models' rubies")
    parser.add_argument('--start-page', type=int, help='first PDF page to include')
    parser.add_argument('--end-page', type=int, help='last PDF page to include')
    parser.add_argument('--no-figures', action='store_true', help='leave figures out (their text stays as body)')
    parser.add_argument('--toc', help="contents pages, e.g. '9-11': left out of the text, and lines "
                        "matching their titles at the top of a page become chapter headings")
    args = parser.parse_args()

    ruby_by_line, ruby_disputes = load_ruby(args.ruby, args.ruby_decisions)
    ruby_placed, ruby_missed = [], []

    meta = load_catalog(args.source)
    title = meta.get('title') or args.work_dir.name
    author = meta.get('author', '')
    translator = meta.get('translator', '')
    author_line = f'{author}　{translator}訳' if (author and translator) else (author or translator)

    # Load all lines from lines.tsv
    raw_rows = []
    with (args.work_dir / 'lines.tsv').open(newline='') as handle:
        for r in csv.DictReader(handle, delimiter='\t'):
            raw_rows.append((int(r['page']), int(r['line_id']), r['vertical'] == '1', r['box'], r['final'].strip()))

    fixed_raws, quirk_counts = fix_bracket_ocr_quirks([(p, txt, vert) for p, _, vert, _, txt in raw_rows])
    if quirk_counts['paren_gen'] or quirk_counts['angle_open']:
        print(f'fixed bracket OCR quirks: paren_gen={quirk_counts["paren_gen"]}, angle_open={quirk_counts["angle_open"]}')

    by_page = {}
    ruby_applied = 0
    carried = None      # entry for the rest of a base that ran over the line break
    for k, ((p, lid, vertical, box_str, _), raw_text) in enumerate(zip(raw_rows, fixed_raws)):
        x0, y0, x1, y1 = (float(v) for v in box_str.split(','))
        entries = sorted(ruby_by_line.get((p, lid), []), key=lambda e: -PRIO[e['origin']])
        if carried and raw_text.startswith(carried['base']):
            entries.append(carried)
        carried = None
        next_text = fixed_raws[k + 1] if k + 1 < len(fixed_raws) else ''
        # A base running over the break opens here (｜今) and closes on the next line
        # (日《きよう》); the lines of a paragraph are joined as they are.
        kept = []
        for e in entries:
            if e['tail'] > 0:
                head, rest = e['base'][:-e['tail']], e['base'][-e['tail']:]
                if not (head and raw_text.endswith(head) and next_text.startswith(rest)) or carried:
                    continue
                carried = dict(e, pos=0, base=rest, tail=-1, origin='close')
            kept.append(e)
        entries = kept
        if entries:
            placed, missed = [], []
            text = apply_ruby(raw_text, entries, placed=placed, missed=missed)
            ruby_applied += text.count('《')
            ruby_placed += [(p, lid, i0, i1, e) for i0, i1, e in placed]
            ruby_missed += [(p, lid, e, blocker, raw_text) for e, blocker in missed]
        else:
            text = escape_aozora(raw_text)
        by_page.setdefault(p, []).append({
            'page': p,
            'line_id': lid,
            'vertical': vertical,
            'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1,
            'w': x1 - x0, 'h': y1 - y0,
            'text': text,
            'raw_text': raw_text,
        })

    all_pages = sorted(by_page)
    ocr_dir = args.work_dir / 'ocr'
    ocr_jsons = sorted(ocr_dir.glob('*.json')) if ocr_dir.exists() else []
    yomitoku_dir = args.work_dir / 'yomitoku'
    yomitoku_by_page = {}
    if yomitoku_dir.is_dir():
        for jp in yomitoku_dir.glob('*.json'):
            pm = re.search(r'_p?(\d+)$', jp.stem)
            if pm:
                yomitoku_by_page[int(pm.group(1))] = jp
    if ocr_jsons:
        ocr_stem = ocr_jsons[0].stem.rsplit('_', 1)[0]
        skip = catalog_pages(ocr_dir, ocr_stem)
    else:
        skip = {
            p for p in all_pages[-20:]
            if len(by_page[p]) >= 30 and (sum(len(l['raw_text']) for l in by_page[p]) / len(by_page[p])) < 16
        }
    skip_file = args.work_dir / 'skip-pages.txt'
    if skip_file.exists():
        skip |= parse_pages(skip_file.read_text().strip())
    titles = []
    if args.toc and args.toc.lower() != 'none':
        toc_pages = parse_pages(args.toc)
        titles = toc_titles(by_page, toc_pages)
        skip |= toc_pages
    elif not args.toc:
        toc_pages = detect_toc_pages(by_page)
        if toc_pages:
            titles = toc_titles(by_page, toc_pages)
            skip |= toc_pages
    # Estimate body geometry from middle pages
    mid_lo = all_pages[len(all_pages) // 10]
    mid_hi = all_pages[len(all_pages) * 9 // 10]
    full_y0, full_y1, full_h, pitches = [], [], [], []
    for p in range(mid_lo, mid_hi + 1):
        if p in skip:
            continue
        ls = [l for l in by_page.get(p, []) if l['vertical']]
        for l in ls:
            if l['h'] > 800:
                full_y0.append(l['y0'])
                full_y1.append(l['y1'])
                full_h.append(l['h'])
        for i in range(1, len(ls)):
            dx = ls[i - 1]['x0'] - ls[i]['x0']
            if 30 < dx < 100:
                pitches.append(dx)

    med_y0 = statistics.median(full_y0)
    med_y1 = statistics.median(full_y1)
    med_dx = statistics.median(pitches)
    char_h = statistics.median(full_h) / 40.0  # approx 1-char vertical pitch (~35px)

    # Auto-detect start/end pages if not given
    start_page = args.start_page
    if not start_page:
        for p in all_pages:
            if p in skip:
                continue
            ls = by_page[p]
            if any((l['text'] in ('プロローグ', '序章', '1', '１', '一') or CHAPTER_PREFIX_RE.fullmatch(shown(l['text'])))
                   and l['y0'] >= med_y0 + 60 for l in ls):
                start_page = p
                break
        if not start_page:
            start_page = all_pages[0]

    end_page = args.end_page
    if not end_page:
        end_page = all_pages[-1]
        for p in reversed(all_pages):
            if p in skip or not by_page.get(p) or is_colophon_page(by_page[p]):
                end_page = p - 1
            else:
                break

    # Figures NDLOCR-Lite missed (a slide set as text): work/searchable/SLUG/figures.tsv,
    # columns page and box (x0,y0,x1,y1 at 300 dpi, as in lines.tsv). A box of `page`
    # makes the whole page one image and drops its text (a colour plate); `text` does the
    # same for a page that is mostly text (a handwritten form), cut from the 2x
    # super-resolved page work/600dpi/SLUG/sr_x2_c0/pNNN.png when there is one: sharper
    # letters, while art gains nothing from it. `none` drops the 図版 blocks on the page
    # and the text in them (a logo on chapter pages).
    extra_figures = {}
    plates = {}
    ornaments = set()
    figures_file = args.work_dir / 'figures.tsv'
    if figures_file.exists():
        with figures_file.open(newline='') as handle:
            for r in csv.DictReader(handle, delimiter='\t'):
                if r['box'].strip() in ('page', 'text'):
                    plates.update(dict.fromkeys(parse_pages(r['page']), r['box'].strip()))
                elif r['box'].strip() == 'none':
                    ornaments |= parse_pages(r['page'])
                else:
                    extra_figures.setdefault(int(r['page']), []).append(tuple(int(v) for v in r['box'].split(',')))
    sr_dir = ROOT / 'work/600dpi' / args.work_dir.name / 'sr_x2_c0'
    # Chapter titles OCR cannot read (white on black bars): work/searchable/SLUG/headings.tsv,
    # columns page and text; the heading opens that page.
    extra_headings = {}
    headings_file = args.work_dir / 'headings.tsv'
    if headings_file.exists():
        with headings_file.open(newline='') as handle:
            for r in csv.DictReader(handle, delimiter='\t'):
                extra_headings[int(r['page'])] = r['text']
    # Figures are cut from the PDF NDLOCR-Lite read (the original, not sanitized.pdf).
    image_dir = args.output_txt.parent / 'images'
    if image_dir.exists():
        shutil.rmtree(image_dir)
    source_doc = None
    figure_log = []

    # First pass: collect ordered lines with headings & gaps
    stream = []
    chapter_num_indices = []
    for p in range(start_page, end_page + 1):
        if p in skip:
            continue
        ls = by_page.get(p, [])
        if ls and is_colophon_page(ls):
            continue
        figures = []
        if p in plates and not args.no_figures:
            figures.append(((0, 0, 10 ** 6, 10 ** 6), ''))
            ls = []
        elif (ocr_jsons or yomitoku_by_page or extra_figures.get(p)) and not args.no_figures:
            auto_boxes = []
            if ocr_jsons:
                auto_boxes += load_figures(ocr_dir / f'{ocr_stem}_{p:05d}.xml')
            if p in yomitoku_by_page:
                auto_boxes += load_yomitoku_figures(yomitoku_by_page[p])
            raw_boxes = merge_figure_boxes(auto_boxes) + extra_figures.get(p, [])
            for box in raw_boxes:
                within = [l for l in ls if inside(l, box)]
                # A box over body columns is a misdetection: keep the text.
                if sum(1 for l in within if l['vertical'] and l['h'] >= 600) >= 5:
                    print(f'warning: p.{p}: 図版 {box} covers body text, left as text')
                    continue
                used = {id(l) for l in within}
                if p in ornaments:
                    ls = [l for l in ls if id(l) not in used]
                    continue
                caption = take_caption(ls, box, used)
                used |= {id(l) for l in caption}
                ls = [l for l in ls if id(l) not in used]
                # Cut out the text dropped with it whole (a title on the edge of the block).
                box = (min([box[0]] + [int(l['x0']) for l in within]), min([box[1]] + [int(l['y0']) for l in within]),
                       max([box[2]] + [int(l['x1']) for l in within]), max([box[3]] + [int(l['y1']) for l in within]))
                figures.append((box, ''.join(l['text'] for l in caption)))
            # On a full-page illustration (large figure, no long body columns), drop stray
            # short OCR fragments (<= 3 lines, <= 6 chars each) that are not headings or captions.
            has_large_fig = any((b[2] - b[0]) * (b[3] - b[1]) >= 400000 for b, _ in figures)
            has_body_col = any(l['vertical'] and l['h'] >= 600 for l in ls)
            if has_large_fig and not has_body_col and 0 < len(ls) <= 3:
                def _is_meaningful_short(l):
                    t = shown(l['text']).strip()
                    return (len(t) > 6 or t in HEADING_WORDS or bool(CAPTION_RE.match(t))
                            or bool(PART_RE.fullmatch(t)) or bool(CHAPTER_PREFIX_RE.fullmatch(t))
                            or bool(ROMAN_PART_RE.fullmatch(t)) or (titles and matches_toc(t, titles)))
                if not any(_is_meaningful_short(l) for l in ls):
                    ls = []
        if p in extra_headings:
            stream.append({'type': 'heading', 'page': p, 'text': extra_headings[p], 'chapter': True,
                           'numeric': False})
        if not ls and not figures:
            continue
        # Sort right-to-left (x0 descending) so horizontal chapter numbers sit in reading order
        ls_sorted = sorted(ls, key=lambda l: -l['x0'])
        # Estimate page-level non-indented top baseline (20th percentile of long vertical lines)
        v_tops = sorted(l['y0'] for l in ls_sorted if l['vertical'] and l['h'] > 600)
        page_y0 = v_tops[max(0, len(v_tops) // 5)] if v_tops else med_y0
        v_bots = sorted(l['y1'] for l in ls_sorted if l['vertical'] and l['h'] > 600)
        page_y1 = v_bots[min(len(v_bots) - 1, len(v_bots) * 4 // 5)] if v_bots else med_y1
        # Columns cut short by a figure start below it (or end above it): measure their
        # indent from the figure's edge, the top (bottom) of the shortest such columns.
        col_y0, col_y1 = {}, {}
        for box, _ in figures:
            beside = [l for l in ls_sorted if l['vertical'] and l['x0'] < box[2] and l['x1'] > box[0]]
            below = [l for l in beside if l['y0'] >= box[3] - 10]
            above = [l for l in beside if l['y1'] <= box[1] + 10]
            if below:
                tops = sorted(l['y0'] for l in below)
                for l in below:
                    col_y0[id(l)] = tops[len(tops) // 5]
            if above:
                bots = sorted(l['y1'] for l in above)
                for l in above:
                    col_y1[id(l)] = bots[min(len(bots) - 1, len(bots) * 4 // 5)]

        for i, l in enumerate(ls_sorted):
            if not l['text']:
                continue
            # A scene-break ornament (⚜ read as 11, 14, ◆◆, **): one small mark alone
            # in its column, well inside the text block.
            if (l['w'] <= 50 and l['h'] <= 50 and len(shown(l['text'])) <= 2
                    and l['y0'] > page_y0 + 250 and l['y1'] < page_y1 - 250
                    and not any(o is not l and o['x0'] < l['x1'] and o['x1'] > l['x0'] for o in ls_sorted)):
                stream.append({'type': 'blank', 'page': p})
                continue
            dx_before = (ls_sorted[i - 1]['x0'] - l['x0']) if i > 0 else 0
            dx_after = (l['x0'] - ls_sorted[i + 1]['x0']) if i + 1 < len(ls_sorted) else 0
            part = part_heading(l, i == 0, alone=len(ls_sorted) == 1)
            if part:
                stream.append({'type': 'heading', 'page': p, 'text': part, 'numeric': False, 'part': True})
                continue
            heading = is_chapter_heading(l, med_y0, med_dx, dx_before, dx_after, i == 0, i == len(ls_sorted) - 1, alone=len(ls_sorted) == 1)
            chapter = (not heading and titles and (i <= 1 or len(ls_sorted) <= 4) and len(shown(l['text'])) <= 40
                       and matches_toc(l['text'], titles))
            heading = heading or chapter
            # The title of an essay or afterword: opens the page, with a byline next.
            if (not heading and i == 0 and len(shown(l['text'])) <= 25 and l['y0'] >= med_y0 + 75
                    and i + 1 < len(ls_sorted) and is_byline(ls_sorted[i + 1], med_y0, page_y1)):
                heading = True
            if (not heading and stream and stream[-1]['type'] == 'heading' and stream[-1]['page'] == p
                    and is_byline(l, med_y0, page_y1)):
                stream.append({'type': 'byline', 'page': p, 'text': l['text']})
                continue
            # The columns either side of a figure are far apart but not a scene break.
            # Only a figure that fills the gap between the two columns and sits beside
            # them: a scene break between short columns under a wide figure stays.
            prev = ls_sorted[i - 1] if i > 0 else None
            across_figure = prev is not None and any(
                box[0] >= l['x1'] - 20 and box[2] <= prev['x0'] + 20
                and box[1] < max(l['y1'], prev['y1']) and box[3] > min(l['y0'], prev['y0'])
                for box, _ in figures)
            scene_break = ((not heading) and (i > 0) and (dx_before >= 1.8 * med_dx) and not across_figure
                           and (not stream or stream[-1]['type'] != 'heading'))
            if heading:
                plain_h = shown(l['text']).strip()
                is_ch_pref = bool(CHAPTER_PREFIX_RE.fullmatch(plain_h))
                is_num_title = bool(NUM_TITLE_RE.fullmatch(plain_h))
                entry = {'type': 'heading', 'page': p, 'text': l['text'], 'chapter': chapter or is_ch_pref or is_num_title,
                         'chapter_prefix': is_ch_pref,
                         'numeric': bool(re.fullmatch(r'[0-9０-９.・]+', l['text']))}
                if entry['numeric']:
                    chapter_num_indices.append(len(stream))
                stream.append(entry)
            else:
                # Skip stray non-vertical single lines that look like page numbers at page edges
                if not l['vertical'] and len(l['text']) <= 4 and re.fullmatch(r'[0-9０-９]+', l['text']):
                    continue
                if scene_break:
                    stream.append({'type': 'blank', 'page': p})
                # Indentation relative to page top (account for slight tilt across columns by comparing to nearest non-indented)
                dy0 = l['y0'] - col_y0.get(id(l), page_y0)
                dy1 = l['y1'] - col_y1.get(id(l), page_y1)
                stream.append({
                    'type': 'line', 'page': p, 'text': l['text'],
                    'raw_first': l['raw_text'][0] if l['raw_text'] else '',
                    'raw_last': l['raw_text'][-1] if l['raw_text'] else '',
                    'vertical': l['vertical'], 'dy0': dy0, 'dy1': dy1, 'h': l['h'],
                    'first_on_page': i == 0,
                })

        for k, (box, caption) in enumerate(figures, 1):
            if source_doc is None:
                source_doc = pypdfium2.PdfDocument(str(ROOT / 'input/bookscan-downloads' / args.source))
            sr_page = sr_dir / f'p{p:03d}.png'
            text_page = plates.get(p) == 'text'
            if text_page and sr_page.exists():
                img = Image.open(sr_page).convert('RGB')
                scale = img.width / (source_doc[p - 1].get_width() * FIGURE_DPI / 72)
            else:
                img = source_doc[p - 1].render(scale=FIGURE_DPI / 72).to_pil().convert('RGB')
                scale = 1
            pad = 8
            img = img.crop((max(round((box[0] - pad) * scale), 0), max(round((box[1] - pad) * scale), 0),
                            min(round((box[2] + pad) * scale), img.width), min(round((box[3] + pad) * scale), img.height)))
            limit = TEXT_PAGE_MAX if text_page else FIGURE_MAX
            img.thumbnail((limit, limit), Image.LANCZOS)
            name = f'images/p{p:03d}-{k}.jpg'
            image_dir.mkdir(parents=True, exist_ok=True)
            # Black-and-white art (most scans have a faint colour cast) is saved grey: a third the size.
            # Judged by the saturation 90% of the pixels stay under: about 40 for yellowed
            # paper, over 100 for colour plates.
            hist = img.reduce(8).convert('HSV').split()[1].histogram()
            if sum(hist[:70]) >= 0.9 * sum(hist):
                img = img.convert('L')
            img.save(args.output_txt.parent / name, quality=85)
            stream.append({'type': 'figure', 'page': p, 'path': name, 'caption': caption})
            figure_log.append(f'p.{p} {box[2] - box[0]}x{box[3] - box[1]}' + (f' 「{shown(caption)[:20]}」' if caption else ''))
    if source_doc is not None:
        source_doc.close()

    # Books in parts nest chapters under them: parts (and prologue, epilogue, notes)
    # become 大見出し and numbered chapters 中見出し, so the EPUB contents nest too.
    # Similarly, books with 第一章.. headings and numeric sub-sections nest the numbers under chapters.
    has_parts = any(it.get('part') for it in stream)
    has_ch_sections = (not has_parts) and any(it.get('chapter_prefix') for it in stream) and any(it.get('numeric') for it in stream)

    # Repair sequential numeric chapter headings (e.g. '11','22','3.','11','5.','66','7.','80','9.','10'..'24').
    # When numeric sections sit under 第一章/第一話 headings, repair each chapter's sections separately.
    if has_ch_sections:
        groups, cur_group = [], []
        for idx, it in enumerate(stream):
            if it['type'] == 'heading' and it.get('chapter_prefix'):
                if cur_group:
                    groups.append(cur_group)
                    cur_group = []
            elif it['type'] == 'heading' and it.get('numeric'):
                cur_group.append(idx)
        if cur_group:
            groups.append(cur_group)
        all_repaired = []
        for grp in groups:
            if len(grp) >= 2:
                orig_nums = [stream[idx]['text'] for idx in grp]
                fixed_nums, repaired = repair_chapter_numbers(orig_nums)
                for idx, new in zip(grp, fixed_nums):
                    stream[idx]['text'] = new
                all_repaired.extend((stream[grp[pos]]['page'], old, new) for pos, old, new in repaired)
        if all_repaired:
            print(f'repaired chapter numbers ({len(all_repaired)}): ' +
                  ', '.join(f'p.{p}: {old}->{new}' for p, old, new in all_repaired))
    elif len(chapter_num_indices) >= 3:
        orig_nums = [stream[idx]['text'] for idx in chapter_num_indices]
        fixed_nums, repaired = repair_chapter_numbers(orig_nums)
        for idx, new in zip(chapter_num_indices, fixed_nums):
            stream[idx]['text'] = new
        if repaired:
            print(f'repaired chapter numbers ({len(repaired)}): ' +
                  ', '.join(f'p.{stream[chapter_num_indices[pos]]["page"]}: {old}->{new}'
                            for pos, old, new in repaired))

    # Second pass: assemble paragraphs
    fw_digits_map = str.maketrans('0123456789', '０１２３４５６７８９')
    out_lines = [title, author_line, '', '']
    buf = ''
    buf_indent = False
    buf_block_indent = 0
    open_block_indent = 0
    prev_line = None
    after_block_or_bottom = False

    pending_figures = []

    def close_block_indent():
        nonlocal open_block_indent
        if open_block_indent:
            out_lines.append('［＃ここで字下げ終わり］')
            open_block_indent = 0

    def flush():
        nonlocal buf, buf_indent, buf_block_indent, open_block_indent
        if buf:
            if buf_block_indent != open_block_indent:
                close_block_indent()
                if buf_block_indent >= 2:
                    n_fw = str(buf_block_indent).translate(fw_digits_map)
                    out_lines.append(f'［＃ここから{n_fw}字下げ］')
                    open_block_indent = buf_block_indent
            formatted = format_vertical_text(buf)
            out_lines.append(('　' + formatted) if buf_indent else formatted)
            buf = ''
            buf_indent = False
            buf_block_indent = 0
        # A figure met mid-paragraph waits for the paragraph to end.
        if pending_figures:
            close_block_indent()
        for fig in pending_figures:
            out_lines.append(f'［＃挿絵（{fig["path"]}）入る］')
            if fig['caption']:
                out_lines.append(f'［＃キャプション］{format_caption(fig["caption"])}［＃キャプション終わり］')
        pending_figures.clear()

    prev_item = None
    for idx_item, item in enumerate(stream):
        if item['type'] == 'heading':
            flush()
            close_block_indent()
            after_block_or_bottom = True
            # A part title and the first chapter number can share a page.
            same_page = (prev_item is not None and prev_item['type'] == 'heading'
                         and prev_item['page'] == item['page'])
            prev_item = item
            # Break before the first heading too: AozoraEpub3 leaves the first file
            # (title and author) out of the contents, and a heading in it with it.
            if not same_page:
                out_lines.append('［＃改ページ］')
            htext = item['text']
            if re.fullmatch(r'[0-9]{2}', htext):
                htext = f'{htext}［＃「{htext}」は縦中横］'
            elif re.fullmatch(r'[0-9]', htext):
                htext = htext.translate(fw_digits_map)
            elif not item.get('part'):  # part titles are formatted in part_heading()
                fmt = format_chapter_heading(htext)
                htext = fmt if fmt is not None else format_vertical_text(htext)  # same width rules as the body (Ｊ・Ｐ)
            if has_parts and (item['numeric'] or item.get('chapter')):
                level = '中見出し'
            elif has_ch_sections and item['numeric']:
                level = '中見出し'
            else:
                level = '大見出し'
            out_lines.append(f'［＃{level}］{htext}［＃{level}終わり］')
            out_lines.append('')
            prev_line = None
            continue
        if item['type'] == 'figure':
            pending_figures.append(item)
            if not buf:
                flush()
            continue
        prev_item = item
        if item['type'] == 'byline':
            flush()
            close_block_indent()
            out_lines.append(f'［＃地付き］{format_vertical_text(item["text"])}')
            out_lines.append('')
            prev_line = None
            after_block_or_bottom = True
            continue
        if item['type'] == 'blank':
            flush()
            was_in_block = bool(open_block_indent)
            close_block_indent()
            if out_lines and out_lines[-1] != '':
                out_lines.append('')
            prev_line = None
            after_block_or_bottom = was_in_block or after_block_or_bottom
            continue

        t = item['text']
        raw_first = item['raw_first']
        starts_bracket = raw_first in OPEN_BRACKETS
        indent_f = (item['dy0'] / char_h) if item['vertical'] else 0.0
        plain_len = len(shown(t))

        # Bottom-aligned short standalone line (letter signature, epigraph attribution like ―ヨブ記).
        is_bottom_line = (
            item['vertical'] and 0 < plain_len <= 22 and item['h'] < 18 * char_h
            and indent_f >= 10.0 and item['dy1'] >= -3.5 * char_h
            and (open_block_indent >= 2 or buf_block_indent >= 2 or after_block_or_bottom
                 or raw_first in '―—' or prev_line is None)
        )
        if is_bottom_line:
            flush()
            close_block_indent()
            up = max(0, min(3, round(-item['dy1'] / char_h)))
            tag = '地付き' if up == 0 else f'地から{str(up).translate(fw_digits_map)}字上げ'
            out_lines.append(f'［＃{tag}］{format_vertical_text(t)}')
            prev_line = None
            after_block_or_bottom = True
            continue

        # Determine target block indent (2..10 chars) and whether this line has an extra 1-char paragraph indent.
        active_indent = buf_block_indent or open_block_indent
        in_same_block = False
        extra_para_indent = False
        if item['vertical'] and active_indent >= 2 and (active_indent - 0.35) <= indent_f <= (active_indent + 1.45):
            target_block_indent = active_indent
            in_same_block = True
            extra_para_indent = (not starts_bracket) and (indent_f >= active_indent + 0.55)
        elif item['vertical'] and 1.65 <= indent_f <= 10.5:
            # Look ahead one line: if this full line is 1 char deeper than the next line's
            # block indent (e.g. a 4-char paragraph opening inside a 3-char letter block),
            # use the next line's block indent and mark this line as a 1-char paragraph indent.
            nxt = stream[idx_item + 1] if idx_item + 1 < len(stream) else None
            nxt_indent_f = (nxt['dy0'] / char_h) if (nxt and nxt['type'] == 'line' and nxt['vertical']) else 0.0
            if (not starts_bracket and item['dy1'] > -1.3 * char_h
                    and 1.65 <= nxt_indent_f <= 10.5
                    and (nxt_indent_f + 0.55) <= indent_f <= (nxt_indent_f + 1.45)):
                target_block_indent = max(2, min(10, round(nxt_indent_f)))
                extra_para_indent = True
            else:
                target_block_indent = max(2, min(10, round(indent_f)))
        else:
            target_block_indent = 0

        # Paragraph start heuristics:
        # 1. No previous line (after heading / blank) or block-indent level changed
        # 2. Previous line ended clearly short of bottom margin (slack >= 1.3 chars)
        # 3. Current line is indented down relative to its block (dy0 >= 0.55 * char_h) and not a bracket
        # 4. Current line starts with dialogue bracket 「『 and previous line ended with end punctuation or short
        # 5. Horizontal block (e.g., bibliography list on p.310)
        new_para = False
        if prev_line is None:
            new_para = True
        elif target_block_indent != buf_block_indent:
            new_para = True
        elif not item['vertical'] or not prev_line['vertical']:
            new_para = True
        elif prev_line['dy1'] <= -1.3 * char_h:
            new_para = True
        elif target_block_indent >= 2:
            if extra_para_indent:
                new_para = True
            elif raw_first in '「『' and (prev_line['raw_last'] in END_PUNCT or prev_line['dy1'] <= -0.8 * char_h):
                new_para = True
        elif (not starts_bracket) and item['dy0'] >= 0.55 * char_h:
            new_para = True
        elif raw_first in '「『' and (prev_line['raw_last'] in END_PUNCT or prev_line['dy1'] <= -0.8 * char_h):
            new_para = True

        if new_para:
            flush()
            buf_block_indent = target_block_indent
            if target_block_indent >= 2:
                # Inside an indented block, add 1-char indent only when the line is indented deeper than the block.
                buf_indent = extra_para_indent
            else:
                # Normal narrative paragraph: add Japanese full-width indent (not dialogue/bracket-led or horizontal lists)
                buf_indent = item['vertical'] and (not starts_bracket)
            buf = t
        else:
            # Join with previous line; preserve space between Latin words/digits except split acronyms or split numbers
            both_alnum = bool(buf and buf[-1].isascii() and buf[-1].isalnum() and raw_first.isascii() and raw_first.isalnum())
            split_acronym = bool(re.search(r'(?<![a-z])[A-Z]+$', buf) and 'A' <= raw_first <= 'Z')
            split_number = bool(buf and buf[-1].isdigit() and raw_first.isdigit())
            if both_alnum and not split_acronym and not split_number:
                buf += ' ' + t
            else:
                buf += t
        prev_line = item
        after_block_or_bottom = (target_block_indent >= 2)

    flush()
    close_block_indent()
    args.output_txt.parent.mkdir(parents=True, exist_ok=True)
    args.output_txt.write_text('\n'.join(out_lines) + '\n', encoding='utf-8')

    if args.cover_out:
        pdf_path = ROOT / 'input/bookscan-downloads' / args.source
        args.cover_out.parent.mkdir(parents=True, exist_ok=True)
        if pdf_path.exists():
            extract_cover(pdf_path, args.cover_out)

    headings = [it['text'] for it in stream if it['type'] == 'heading']
    print(f'wrote {args.output_txt}: pages {start_page}-{end_page}, {len(out_lines)} lines, '
          f'{len(headings)} headings, {ruby_applied} rubies, {len(figure_log)} figures')
    if figure_log:
        print('figures: ' + ', '.join(figure_log))
    in_book = lambda page: start_page <= page <= end_page and page not in skip
    if args.ruby_decisions:
        write_ruby_final(args.ruby_decisions.parent, [x for x in ruby_placed if in_book(x[0])],
                         [x for x in ruby_missed if in_book(x[0])],
                         [x for x in ruby_disputes if in_book(int(x[1]['page']))])
    bracket_issues = check_brackets(out_lines)
    if bracket_issues:
        print(f'warning: {len(bracket_issues)} bracket mismatch(es):')
        for ln, msg, ctx in bracket_issues[:10]:
            print(f'  L{ln}: {msg} | ...{ctx}...')
        if len(bracket_issues) > 10:
            print(f'  ... ({len(bracket_issues) - 10} more)')


if __name__ == '__main__':
    main()
