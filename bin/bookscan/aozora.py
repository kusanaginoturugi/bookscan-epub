"""Pure Aozora formatting, chapter recognition and numbering rules."""
import difflib
import re
import statistics
import unicodedata

from .text import fix_brackets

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
