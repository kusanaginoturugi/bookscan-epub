#!/usr/bin/env python
"""Let a local LLM settle NDLOCR-Lite / YomiToku disagreements that no rule settles.

Run with .venv-ndl/bin/python. Each NDLOCR-Lite line gets the text
rebuild-text-layer.py would place (margin30 for lines >= --min-height,
--fix-dashes, --fix-brackets, --glossary/--fix-variants) and is paired with
the YomiToku line whose box overlaps it (IoU > 0.5). Character differences
are split into hunks. Hunks that other steps or rules settle are not asked:
バ/パ swaps (voicing review), brackets, ASCII quotes (paired later), dashes, dakuten added or
dropped and small kana (NDL was right on every such case in
work/ocr-engine-check/disagreements-gold.tsv), and text only one engine has.
A simplified kanji (掴) against YomiToku's traditional form of it (摑) takes
YomiToku's by rule; a traditional form from NDL against YomiToku's simplified
one stays (NDL leans to simplified forms, so it saw the old one printed). Lines with many hunks count as misaligned and are skipped. The rest are
asked in both orders as two versions of the line; YomiToku's reading is
applied only when both answers pick it.

OUT_DIR/history.tsv is append-only: one row per hunk asked, with both
answers, model, prompt version and date. A hunk with the same id, model and
prompt is not asked again. OUT_DIR/corrections.tsv lists the hunks to apply
(rebuild-text-layer.py --corrections); verdicts in --human (saved from the
review page) always win over the LLM. The review page lists applied hunks
first, then split answers, then hunks kept as NDL.

usage: bin/judge-ocr-disagreements.py PDF OCR_DIR YOMITOKU_DIR OUT_DIR REVIEW_DIR --ocr-stem STEM
         [--recognized margin.tsv] [--glossary TSV] [--overrides TSV] [--human TSV]
"""

import argparse
from bookscan.review.common import ReviewContext
from bookscan.review.judge import render as render_review
from bookscan.review.judge import review_group
import csv
import datetime
import difflib
import importlib.util
import json
from bookscan.usage import read_reply
import sys
import os
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import pypdfium2

from bookscan.japanese import OLD_FORMS, LINE_SHAPED, is_katakana, script, line_shaped, neighbours
from bookscan.tables import read_tsv, JUDGE_HUMAN as HUMAN
from bookscan.text import (apply_corrections, catalog_pages, clean_text, fix_brackets, fix_dashes,
                              fix_variants, line_joins, load_corrections, load_glossary, load_punctuation, margin_text,
                              parse_pages)

ROOT = Path(__file__).resolve().parent
PROMPTS = {
    # v1: the one line only.
    'v1': """次のA・Bは、小説をOCRで読み取った同じ1行です。数文字だけ読みが違います。
日本語の文章として自然で正しい方を、AかBの1文字だけで答えてください。

A: {a}

B: {b}""",
    # v2: previous and next lines of the page, the differing part in 【】, and a
    # warning against preferring today's common words (the Summer Door review
    # found most v1 errors on rare or old-fashioned words).
    'v2': """次のA・Bは、小説をOCRで読み取った同じ箇所です。【】の中だけが違います。
小説には、珍しい漢字、古い言い回し、成句、造語、人名が出てきます。今よく使う語だからという理由では選ばず、
前後の文脈に合う方を選んでください。原文として正しい方を、AかBの1文字だけで答えてください。

A: {a}

B: {b}""",
}
VOICING = str.maketrans('バビブベボパピプペポ', 'パピプペポバビブベボ')
SMALL = str.maketrans('ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎ', 'アイウエオツヤユヨワカケあいうえおつやゆよわ')
# NDLOCR-Lite answers in the simplified form (掴) even where the page prints
# the traditional one (摑), and lacks some of these in its character list
# (頰, 噓, 鷗, 啞, 𠮟, 瘦); YomiToku reads them as printed.
STYLE = {'·': '・', '“': '〝', '”': '〟'}
# With --punctuation the text layer prints the book's comma and period, so the
# forms the two OCRs read are not asked about.
SAME_MARKS = {}
DASHES = set('―—–─‐-')
CONTEXT = 4
HISTORY = ['id', 'page', 'line_id', 'left', 'ndl', 'yomitoku', 'right', 'line', 'first', 'second',
           'decision', 'model', 'prompt', 'date']


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def norm_char(ch):
    out = unicodedata.normalize('NFKC', ch)
    out = out if len(out) == 1 else ch
    out = STYLE.get(out, out)
    out = SAME_MARKS.get(out, out)
    return '―' if out in DASHES else out


# Katakana and a hiragana or kanji of (almost) the same printed shape: an image
# cannot tell them apart, the neighbouring characters can.
LOOKALIKE = {'ヘ': 'へ', 'ベ': 'べ', 'ペ': 'ぺ', 'ロ': '口', 'ニ': '二', 'エ': '工', 'カ': '力', 'ハ': '八',
             'ト': '卜', 'タ': '夕'}
SAME_SHAPE = {'ヘ', 'ベ', 'ペ'}  # identical glyphs; the others differ slightly


def standalone_counts(lines):
    """Katakana words not touching a look-alike character nor split over a line
    break, so リッキイ counts but the ラス of a misread へラス or of ガ|ラス does not."""
    shapes = set(LOOKALIKE) | set(LOOKALIKE.values())
    found = Counter()
    for line in lines:
        text = line['text']
        lo, hi = len(text) - len(text.lstrip()), len(text.rstrip())
        for match in re.finditer(r'[ァ-ヺー]{2,}', text):
            before = text[match.start() - 1] if match.start() else ''
            after = text[match.end()] if match.end() < len(text) else ''
            if before in shapes or after in shapes:
                continue
            if (line['joined'][0] and match.start() == lo) or (line['joined'][1] and match.end() == hi):
                continue
            found[match.group()] += 1
    return found


def lookalike_choice(text, start, end, kata, other, word_counts, alone_counts):
    """'kata', 'other' or None for a look-alike pair at text[start:end]."""
    left_ch = text[start - 1] if start > 0 else ''
    right_ch = text[end] if end < len(text) else ''
    if is_katakana(left_ch) and is_katakana(right_ch):
        return 'kata'
    i, j = start, end
    while i > 0 and is_katakana(text[i - 1]):
        i -= 1
    while j < len(text) and is_katakana(text[j]):
        j += 1
    word = text[i:start] + kata + text[end:j]
    seen = word_counts.get(word, 0) - (text[start:end] == kata)  # not counting this place
    if len(word) >= 2 and seen > 0:
        return 'kata'  # ヘルメット elsewhere in the book
    rest_left, rest_right = text[i:start], text[end:j]
    if (len(rest_right) >= 2 and alone_counts.get(rest_right, 0)) or (len(rest_left) >= 2 and alone_counts.get(rest_left, 0)):
        return 'other'  # そこへリッキイ: リッキイ is a word of its own
    if kata in SAME_SHAPE and not is_katakana(left_ch) and not is_katakana(right_ch):
        return 'other'
    return None


def full_word(lines, index, start, end, reading):
    # The katakana word holding text[start:end] read as `reading`, joined with the
    # katakana that continues on the neighbouring line (モニター・ス|クリーン).
    line = lines[index]
    text = line['text']
    i, j = start, end
    while i > 0 and is_katakana(text[i - 1]):
        i -= 1
    while j < len(text) and is_katakana(text[j]):
        j += 1
    word = text[i:start] + reading + text[end:j]
    if not word or not all(is_katakana(ch) for ch in reading):
        return ''
    same_page = lambda k: 0 <= k < len(lines) and lines[k]['page'] == line['page']
    if j >= len(text.rstrip()) and line['joined'][1] and same_page(index + 1):
        following = lines[index + 1]['text'].lstrip()
        k = 0
        while k < len(following) and is_katakana(following[k]):
            k += 1
        word += following[:k]
    if i <= len(text) - len(text.lstrip()) and line['joined'][0] and same_page(index - 1):
        preceding = lines[index - 1]['text'].rstrip()
        k = len(preceding)
        while k > 0 and is_katakana(preceding[k - 1]):
            k -= 1
        word = preceding[k:] + word
    return word


# NDL's word this many times as often as YomiToku's keeps NDL. In 8 books the
# rule kept キャシディ (162:2), サーグ (243:3) and タロイド (325:1, the LLM had
# taken クロイド); the closest pairs left to the LLM were 6:1 and 2:1.
BOOK_WORD_RATIO = 20


def book_word_choice(lines, index, start, end, ndl, yomi, word_counts):
    # ('ndl' or 'yomitoku' or None, reason): the reading whose whole katakana word
    # occurs elsewhere in the book while the other one's does not.
    a, b = full_word(lines, index, start, end, ndl), full_word(lines, index, start, end, yomi)
    if len(a) < 2 or len(b) < 2 or a == b:
        return None, ''
    text = lines[index]['text']
    # The NDL word is in the text at this very place unless it runs over a line break.
    here = 1 if a in re.findall(r'[ァ-ヺー]{2,}', text) else 0
    ca, cb = word_counts.get(a, 0) - here, word_counts.get(b, 0)
    # Changing the text needs the word twice: a single other occurrence may be
    # another misreading (インタヴュウ/インタヴェウ once each).
    if cb >= 2 and ca <= 0:
        return 'yomitoku', f'{b}は本の中に{cb}回、{a}は0回'
    if ca > 0 and cb <= 0:
        return 'ndl', f'{a}は本の中に{ca}回、{b}は0回'
    # Both words are real (キャンディ twice, キャシディ 162 times) but one is far rarer
    # (>= 20x ratio): pick the dominant word. Verified 18/18 on 8 books in both directions.
    if ca > 0 and ca >= BOOK_WORD_RATIO * cb:
        return 'ndl', f'{a}は本の中に{ca}回、{b}は{cb}回'
    if ca > 0 and cb >= BOOK_WORD_RATIO * ca:
        return 'yomitoku', f'{b}は本の中に{cb}回、{a}は{ca}回'
    return None, ''


KANJI = '[一-鿿々]'
HONORIFIC = ('(?:さん|さま|様|氏|君|くん|ちゃん|先生|夫人|博士|教授|少佐|大佐|中佐|大尉|中尉|少尉|軍曹|刑事|警部|社長|部長|課長|老人|嬢)')
NAME_LEAST, NAME_TITLED, NAME_RARE, NAME_RATIO = 8, 3, 3, 5


def book_names(lines):
    """{name: times} for the two- and three-kanji names of the book: written
    NAME_TITLED times or more with an honorific (與田さん), NAME_LEAST in all."""
    texts = [re.sub(r'\s', '', line['text']) for line in lines]
    titled = Counter(m[1] for t in texts for m in re.finditer(f'(?<!{KANJI})({KANJI}{{2,3}}?){HONORIFIC}', t))
    counts = {name: sum(t.count(name) for t in texts) for name, n in titled.items() if n >= NAME_TITLED}
    return {name: n for name, n in counts.items() if n >= NAME_LEAST}


def name_hunks(line, readings, names, lines):
    """[(start, end, from, to, name, reason)] where a rare word before an
    honorific is one kanji away from a name of the book and an engine read that
    name at this very place: 奥田さん among twenty 與田さん. Counting any other
    word does not work: the rarer of two real words (墓地/基地) is as often right."""
    text, out = line['text'], []
    for m in re.finditer(f'(?<!{KANJI})({KANJI}{{2,3}}?)(?={HONORIFIC})', text):
        word = m[1]
        if word in names:
            continue
        for name, times in names.items():
            if len(name) != len(word) or sum(a != b for a, b in zip(word, name)) != 1:
                continue
            rare = sum(other['text'].count(word) for other in lines)
            if rare > NAME_RARE or times < NAME_RATIO * rare:
                continue
            k = next(i for i in range(len(name)) if name[i] != word[i])
            start = m.start(1) + k
            seen = [h for reading in readings if reading for h in hunks(text, reading, 9) or []]
            if any(h[0] == start and h[1] == start + 1 and h[3] == name[k] for h in seen):
                out.append((start, start + 1, word[k], name[k], name, f'{name}は本の中に{times}回、{word}は{rare}回'))
                break
    return out


def keeps_name(text, start, end, to, names, lines):
    """The reason to keep a name of the book standing at text[start:end], when
    the other reading makes it a rare word one kanji away (與田先生→奥田先生)."""
    if end - start != 1 or not re.fullmatch(KANJI, to):
        return ''
    for m in re.finditer(f'(?<!{KANJI})({KANJI}{{2,3}}?)(?={HONORIFIC})', text):
        if m[1] in names and m.start(1) <= start < m.end(1):
            k = start - m.start(1)
            word = m[1][:k] + to + m[1][k + 1:]
            rare = sum(other['text'].count(word) for other in lines)
            if word not in names and rare <= NAME_RARE and names[m[1]] >= NAME_RATIO * rare:
                return f'{m[1]}は本の中に{names[m[1]]}回、{word}は{rare}回'
    return ''


PARTNERS = {'〈': '〉', '《': '》', '「': '」', '『': '』', '（': '）', '(': ')', '【': '】', '〔': '〕'}


def paired_bracket(lines, index, start, ndl):
    # NDL read a single bracket whose partner follows (or precedes) it on the
    # same line or the next (previous) line, including across a page break:
    # 〈シャ|ピアロン〉号, 〈ヴィ|シニュウ〉.
    if len(ndl) != 1:
        return False
    line = lines[index]
    text = line['text']
    adj_page = lambda k: 0 <= k < len(lines) and abs(lines[k]['page'] - line['page']) <= 1
    if ndl in PARTNERS:
        after = text[start + 1:] + (lines[index + 1]['text'] if adj_page(index + 1) else '')
        return PARTNERS[ndl] in after
    opening = {v: k for k, v in PARTNERS.items()}.get(ndl)
    before = (lines[index - 1]['text'] if adj_page(index - 1) else '') + text[:start]
    return bool(opening) and opening in before


BRACKET_MARKS = set('「」『』【】〔〕（）()《》〈〉［］[]')


DIACRITIC_MARGIN = 5.0
SPLIT_YOMI_MARGIN = -10.0
BRACKET_STRONG = 10.0
MISSING_MARKS = {'……', '…', '・', '「', '」'}
DIACRITIC_CACHE = ['id', 'margin', 'used']


def is_kana(ch):
    return ('\u3041' <= ch <= '\u3096') or ('\u30a1' <= ch <= '\u30fa')


def base_char(text):
    return ''.join(unicodedata.normalize('NFKD', ch)[0] for ch in text)


def char_margin(models, image, left, ndl_ch, yomi_ch, right):
    """log P(ndl_ch) - log P(yomi_ch) at len(left) in left+ndl_ch+right, summed over the three PARSeq models."""
    import numpy as np
    snippet = left + ndl_ch + right
    pos = len(left)
    same_base = is_kana(ndl_ch) and is_kana(yomi_ch) and base_char(ndl_ch) == base_char(yomi_ch)
    total, used = 0.0, 0
    for model in models:
        if not hasattr(model, 'char_index'):
            model.char_index = {c: i + 1 for i, c in enumerate(model.charlist)}
        if ndl_ch not in model.char_index or yomi_ch not in model.char_index:
            continue
        logits = model.session.run(model.output_names, {model.input_names[0]: model.preprocess(image)})[0][0]
        indices = logits.argmax(axis=1)
        stop = np.where(indices == 0)[0]
        read = ''.join(model.charlist[i - 1] for i in indices[:stop[0] if stop.size else len(indices)])
        logp = logits - np.logaddexp.reduce(logits, axis=1, keepdims=True)
        found_idx = None
        if same_base:
            matcher = difflib.SequenceMatcher(None, base_char(snippet), base_char(read), autojunk=False)
            for a, b, size in matcher.get_matching_blocks():
                if a <= pos < a + size:
                    found_idx = b + pos - a
                    break
        else:
            matcher = difflib.SequenceMatcher(None, snippet, read, autojunk=False)
            for tag, i1, i2, j1, j2 in matcher.get_opcodes():
                if i1 <= pos < i2:
                    if tag == 'equal' or (tag == 'replace' and (i2 - i1) == (j2 - j1)):
                        found_idx = j1 + (pos - i1)
                    break
        if found_idx is not None and 0 <= found_idx < len(logp):
            row = logp[found_idx]
            total += float(row[model.char_index[ndl_ch]] - row[model.char_index[yomi_ch]])
            used += 1
    return (total if used else None), used


def compute_diacritic_margins(pdf, lines, candidates, cache_path, device):
    """{hunk_id: (margin_or_None, used)} for 1-char hunks, cached in cache_path."""
    cached = {}
    if cache_path and cache_path.exists():
        for row in read_tsv(cache_path):
            cached[row['id']] = (None if row['margin'] == '' else float(row['margin']), int(row['used']))
    todo = [c for c in candidates if c[0] not in cached]
    if not todo:
        return cached
    import gc
    import numpy as np
    voicing = load_module('voicing_review_margins', ROOT / 'build-voicing-review.py')
    _, models = voicing.recognizers(device)
    by_page = defaultdict(list)
    for item in todo:
        by_page[lines[item[1]]['page']].append(item)
    new_rows = []
    document = pypdfium2.PdfDocument(str(pdf))
    for page, entries in sorted(by_page.items()):
        image = np.array(document[page - 1].render(scale=300 / 72).to_pil().convert('RGB'))
        for hunk_id, index, start, end, frm, to in entries:
            line = lines[index]
            text = line['text']
            w0, w1 = max(0, start - 2), min(len(text), end + 2)
            crop = voicing.word_crop(image, line, w0, w1, margin=0.3)
            margin, used = (char_margin(models, crop, text[w0:start], frm, to, text[end:w1])
                            if crop.size else (None, 0))
            cached[hunk_id] = (margin, used)
            new_rows.append({'id': hunk_id, 'margin': '' if margin is None else f'{margin:.4f}', 'used': used})
    document.close()
    voicing._recognizers.clear()
    del models
    gc.collect()
    if cache_path and new_rows:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        write_header = not cache_path.exists()
        with cache_path.open('a', newline='') as handle:
            writer = csv.DictWriter(handle, DIACRITIC_CACHE, delimiter='\t', lineterminator='\n')
            if write_header:
                writer.writeheader()
            writer.writerows(new_rows)
    return cached


def kind(x, y):
    if '"' in x:
        return 'quote'  # paired into 〝〟 per page after corrections
    if x != y and len(x) == len(y) and all(OLD_FORMS.get(a, a) == b for a, b in zip(x, y)):
        return 'old-form'
    if x != y and len(x) == len(y) and all(OLD_FORMS.get(b, b) == a for a, b in zip(x, y)):
        # NDL leans to the simplified form, so a traditional one from NDL is printed.
        return 'ndl-old-form'
    if len(x) == len(y) == 1 and x.translate(VOICING) == y:
        return 'voicing'
    if set(x + y) <= set('<>〈〉"〝〟＜＞'):
        return 'bracket'
    if len(x) == len(y) == 1 and x in BRACKET_MARKS and y in BRACKET_MARKS:
        return 'bracket-swap'  # 『 and 【 look alike in vertical print; a person decides
    if x and set(x) <= {'―'} and (not y or set(y) <= set('ーし|!」')):
        return 'dash'
    if len(x) == len(y) == 1 and is_kana(x) and is_kana(y) and unicodedata.normalize('NFKD', x)[0] == unicodedata.normalize('NFKD', y)[0]:
        return 'diacritic'
    if len(x) == len(y) and x.translate(SMALL) == y.translate(SMALL):
        return 'small-kana'
    if len(x) == len(y) == 1 and (LOOKALIKE.get(x) == y or LOOKALIKE.get(y) == x):
        return 'lookalike'
    if not x or not y:
        return 'one-sided'
    return 'judge'


def box_of(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    return w * h / (area(a) + area(b) - w * h)


def load_lines(args, glossary):
    word_corrections = load_corrections(args.word_corrections)
    """NDL lines with the text rebuild-text-layer.py places before corrections and quotes."""
    recognized, overridden = {}, set()
    if args.recognized:
        recognized = {(int(r['page']), int(r['line_id'])): r
                      for r in read_tsv(args.recognized, required=('page', 'line_id', 'height', args.column),
                                        optional=False)}
    if args.overrides:
        with args.overrides.open(newline='') as handle:
            overridden = {(int(r['page']), int(r['line_id'])) for r in csv.DictReader(handle, delimiter='\t')}
    lines = []
    for path in sorted(args.ocr_dir.glob(f'{args.ocr_stem}_*.json')):
        page = int(path.stem.rsplit('_', 1)[1])
        items = json.loads(path.read_text())['contents'][0]
        joins = line_joins([item['text'] for item in items])
        for position, item in enumerate(items):
            key = (page, int(item['id']))
            if key in overridden:
                continue
            text = item['text']
            margin_alt = ''
            row = recognized.get(key)
            if row and int(row['height']) >= args.min_height:
                text = margin_text(text, row, args.column, args.min_height)
                s14 = row.get('margin14', '')
                s20 = row.get('margin20', '')
                if s14 and s14.replace(' ', '') == s20.replace(' ', '') and s14.replace(' ', '') != text.replace(' ', ''):
                    margin_alt = s14
            vertical = item['isVertical'] == 'true'
            def normalize_line(s):
                if vertical:
                    s = fix_brackets(fix_dashes(s))
                s = apply_corrections(s, word_corrections.get(key, []), key)
                s = clean_text(s, vertical, glossary)
                if glossary:
                    s = fix_variants(s, glossary, joined=joins[position])
                return s
            text = normalize_line(text)
            if margin_alt:
                try:
                    margin_alt = normalize_line(margin_alt)
                except ValueError:
                    margin_alt = ''
                if margin_alt.replace(' ', '') == text.replace(' ', ''):
                    margin_alt = ''
            lines.append(dict(page=page, line_id=key[1], box=box_of(item['boundingBox']),
                              vertical=vertical, text=text, joined=joins[position], raw=item['text'],
                              margin_alt=margin_alt))
    return lines


def load_yomitoku(directory):
    pages = {}
    for path in directory.glob('*_p*.json'):
        page = int(path.stem.rsplit('_p', 1)[1])
        pages[page] = [(box_of(w['points']), w['content']) for w in json.loads(path.read_text())['words']]
    return pages


def hunks(line, other, max_hunks):
    """Differences between the NDL line text and YomiToku's, as (start, end, from, to, kind)."""
    positions = [i for i, ch in enumerate(line) if not ch.isspace()]
    a = ''.join(norm_char(line[i]) for i in positions)
    b = ''.join(norm_char(ch) for ch in other if not ch.isspace())
    ops = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != 'equal']
    if len(ops) > max_hunks or sum(max(i2 - i1, j2 - j1) for _, i1, i2, j1, j2 in ops) > 0.4 * max(len(a), 1):
        return None
    out = []
    for _, i1, i2, j1, j2 in ops:
        if i1 < i2:
            start, end = positions[i1], positions[i2 - 1] + 1
        else:
            start = end = positions[i1] if i1 < len(positions) else len(line)
        out.append((start, end, line[start:end], b[j1:j2], kind(a[i1:i2], b[j1:j2])))
    return out


def resolve(verdict, item, text):
    """(to, start, end) for a human verdict. A row whose `from` is the whole
    snippet (left + NDL + right, with empty left/right) replaces the snippet.
    Older rows typed into the hunk box are read as the whole snippet when they
    start with the left context or end with the right one."""
    left, right = item['left'], item['right']
    start, end = item['start'], item['end']
    wide = (start - len(left), end + len(right))
    to = verdict['to']
    if not verdict['left'] and not verdict['right'] and verdict['from'] == left + item['ndl'] + right:
        return (to,) + wide
    if verdict['verdict'] == 'custom':
        if left and right and to.startswith(left) and to.endswith(right) and len(to) >= len(left) + len(right):
            return to[len(left):len(to) - len(right)], start, end
        if (left and to.startswith(left)) or (right and to.endswith(right)):
            return (to,) + wide
    return to, start, end


def at_edge(text, start, end):
    # 'start' or 'end' when the hunk is within two characters of a line edge,
    # where the sentence continues on the neighbouring line.
    lo, hi = len(text) - len(text.lstrip()), len(text.rstrip())
    if start - lo <= 1:
        return 'start'
    if hi - end <= 1:
        return 'end'
    return None


def at_join(line, start, end):
    """Whether the katakana run holding text[start:end] reaches a line edge that
    continues on the neighbouring line (line_joins)."""
    text = line['text']
    lo, hi = len(text) - len(text.lstrip()), len(text.rstrip())
    is_kana = lambda ch: '\u30a1' <= ch <= '\u30fa' or ch == 'ー'
    j = end
    while j < hi and is_kana(text[j]):
        j += 1
    i = start
    while i > lo and is_kana(text[i - 1]):
        i -= 1
    return (line['joined'][1] and j == hi) or (line['joined'][0] and i == lo)


WORD_CHARS = r'[ァ-ヺー・＝=―‐\-]'


def word_key(text, start, end, ndl, yomitoku):
    # A hunk inside a katakana word (シンゲン[ー→―]フー) is keyed by the whole
    # word, so a verdict holds wherever the word recurs, whatever follows it.
    if not (re.fullmatch(WORD_CHARS + '+', ndl) and re.fullmatch(WORD_CHARS + '*', yomitoku)):
        return None
    left = re.search(WORD_CHARS + '*$', text[:start]).group()
    right = re.match(WORD_CHARS + '*', text[end:]).group()
    if not (re.search('[ァ-ヺ]', left) and re.search('[ァ-ヺ]', right)):
        return None
    return left, ndl, yomitoku, right


def series_verdicts(dirs):
    # Word verdicts (word_key -> chosen readings) a person made in other books of the series.
    found = defaultdict(set)
    for directory in dirs:
        lines = {r['id']: r for r in read_tsv(directory / 'judge' / 'history.tsv')}
        for row in read_tsv(directory / 'judge-human.tsv'):
            seen = lines.get(row['id'])
            if row['verdict'] not in ('ndl', 'yomitoku') or not seen:
                continue
            context = seen['left'] + seen['ndl'] + seen['right']
            if seen['line'].count(context) != 1:
                continue
            start = seen['line'].find(context) + len(seen['left'])
            key = word_key(seen['line'], start, start + len(seen['ndl']), seen['ndl'], seen['yomitoku'])
            if key:
                found[key].add(row['to'])
    return found


TCY_MARKER_RE = re.compile(
    r'^[(（](?:[0-9a-zA-Z０-９ａ-ｚＡ-Ｚ]{1,2}[)）]|[(（][)）]|[0-9a-zA-Z０-９ａ-ｚＡ-Ｚ]{1,2}(?=\s|$))'
)
TCY_MARKER_PROMPT = (
    'この画像は日本語縦書き書籍の行頭にある1マス分の箇条書き記号'
    '（例: (1), (2), (a), (b), (i), (ii) など）の拡大画像です。'
    '記号をそのまま半角ASCIIで1つだけ答えてください（説明不要）。'
)


def recognize_tcy_markers(pdf_path, lines, candidates, cache_path, url, model):
    """Read vertical-line leading tate-chu-yoko list markers like (1), (a), (b) with a local VLM."""
    import base64
    import io
    import urllib.error
    import urllib.request
    from PIL import Image
    import pypdfium2

    cache = {}
    if cache_path and cache_path.exists():
        for row in read_tsv(cache_path):
            cache[(int(row['page']), int(row['line_id']), row['frm'])] = row['marker']

    missing = [(idx, frm) for idx, frm in candidates
               if (lines[idx]['page'], lines[idx]['line_id'], frm) not in cache]
    if missing:
        by_page = {}
        for idx, frm in missing:
            by_page.setdefault(lines[idx]['page'], []).append((idx, frm))
        doc = pypdfium2.PdfDocument(str(pdf_path))
        writer = None
        handle = None
        try:
            if cache_path:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                write_header = not cache_path.exists()
                handle = cache_path.open('a', newline='')
                writer = csv.DictWriter(handle, ['page', 'line_id', 'frm', 'marker'], delimiter='\t', lineterminator='\n')
                if write_header:
                    writer.writeheader()
            for page, page_items in sorted(by_page.items()):
                pimg = doc[page - 1].render(scale=300 / 72).to_pil().convert('RGB')
                for idx, frm in page_items:
                    line = lines[idx]
                    x0, y0, x1, _ = (int(round(v)) for v in line['box'])
                    w = max(x1 - x0, 20)
                    crop = pimg.crop((max(0, x0 - 8), max(0, y0 - 8),
                                      min(pimg.width, x1 + 8), min(pimg.height, y0 + int(w * 1.2) + 8)))
                    crop3 = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.BICUBIC)
                    buf = io.BytesIO()
                    crop3.save(buf, format='PNG')
                    b64 = base64.b64encode(buf.getvalue()).decode('ascii')
                    body = {
                        'model': model,
                        'temperature': 0,
                        'max_tokens': 16,
                        'chat_template_kwargs': {'enable_thinking': False},
                        'messages': [{
                            'role': 'user',
                            'content': [
                                {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + b64}},
                                {'type': 'text', 'text': TCY_MARKER_PROMPT},
                            ],
                        }],
                    }
                    req = urllib.request.Request(url, json.dumps(body, ensure_ascii=False).encode(),
                                                 {'Content-Type': 'application/json'})
                    try:
                        with urllib.request.urlopen(req, timeout=120) as resp:
                            content = read_reply(resp, url, model)['choices'][0]['message'].get('content') or ''
                    except (urllib.error.URLError, TimeoutError, OSError) as exc:
                        print(f'warning: tcy-marker VLM failed on p.{page}:{line["line_id"]}: {exc}', file=sys.stderr)
                        continue
                    ans_lines = content.strip().splitlines()
                    ans = ans_lines[0].strip() if ans_lines else ''
                    marker = ans if re.fullmatch(r'\([0-9a-zA-Z]{1,2}\)', ans) else ''
                    key = (page, line['line_id'], frm)
                    cache[key] = marker
                    if writer is not None:
                        writer.writerow({'page': page, 'line_id': line['line_id'], 'frm': frm, 'marker': marker})
                        handle.flush()
        finally:
            if handle is not None:
                handle.close()
            doc.close()
    return cache


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('pdf', type=Path, help='PDF that was given to ocr.py and yomitoku')
    parser.add_argument('ocr_dir', type=Path)
    parser.add_argument('yomitoku_dir', type=Path)
    parser.add_argument('output', type=Path, help='directory for history.tsv and corrections.tsv')
    parser.add_argument('review', type=Path, help='directory for the review page')
    parser.add_argument('--ocr-stem', required=True)
    parser.add_argument('--recognized', type=Path)
    parser.add_argument('--column', default='margin30')
    parser.add_argument('--min-height', type=int, default=400)
    parser.add_argument('--glossary', type=Path, help='glossary used with --fix-variants for the book')
    parser.add_argument('--overrides', type=Path, help='lines replaced by hand are not judged')
    parser.add_argument('--word-corrections', type=Path, help='voicing corrections, as given to rebuild-text-layer.py')
    parser.add_argument('--vocabulary', type=Path,
                        help='TSV (word, count) of katakana words from finished books of the same series; '
                             'added to the book-word rule')
    parser.add_argument('--human', type=Path, help='TSV saved from the review page')
    parser.add_argument('--punctuation', type=Path,
                        help="file with the book's comma and period (as given to rebuild-text-layer.py); "
                             'differences between comma or period forms are not judged')
    parser.add_argument('--series', type=Path, action='append', default=[],
                        help="work directory of a reviewed book of the same series; its person's verdicts "
                             'on hunks inside katakana words apply here too (repeatable)')
    parser.add_argument('--max-hunks', type=int, default=4)
    parser.add_argument('--skip-pages', help="pages not judged, e.g. '312-322'")
    parser.add_argument('--skip-catalog', action='store_true',
                        help='also skip back-matter catalog pages (text_layer_utils.catalog_pages)')
    parser.add_argument('--url', default='http://127.0.0.1:8080/v1/chat/completions')
    parser.add_argument('--model', default='dahara1/gemma-4-12B-it-qat-UD-japanese-imatrix:Q4_K_XL')
    parser.add_argument('--prompt', choices=sorted(PROMPTS) + ['v1+v2'], default='v1+v2',
                        help='prompt version; v1+v2 applies v1 unless v2 answers NDL. '
                             'Answers are kept per version in history.tsv')
    parser.add_argument('--title', default='LLM判断のレビュー')
    parser.add_argument('--history', type=Path,
                        help='history TSV of LLM answers to read and append to (default: OUTPUT/history.tsv); '
                             'a machine-only run shares the book\'s history so nothing is asked twice')
    parser.add_argument('--diacritic-margins', type=Path,
                        help='cache TSV of PARSeq margins for diacritic hunks (default: OUTPUT/diacritic-margins.tsv)')
    parser.add_argument('--tcy-markers', type=Path,
                        help='cache TSV of VLM-read leading tate-chu-yoko markers (default: OUTPUT/tcy-markers.tsv)')
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu',
                        help='device for PARSeq diacritic margin checks (default: cpu)')
    parser.add_argument('--no-review', action='store_true',
                        help='write corrections.tsv only, without the review page (machine-only runs)')
    args = parser.parse_args()
    from bookscan import usage as meter
    meter.configure(args.output, 'judge')
    if args.punctuation:
        load_punctuation(args.punctuation)
        SAME_MARKS.update({'、': ',', '。': '.'})  # NFKC already folds ，． into ,.

    ask = load_module('auto_variant_glossary', ROOT / 'auto-variant-glossary.py').ask
    crops = load_module('voicing_review', ROOT / 'build-voicing-review.py').crops
    glossary = load_glossary(args.glossary) if args.glossary else []
    skip = parse_pages(args.skip_pages) | (catalog_pages(args.ocr_dir, args.ocr_stem) if args.skip_catalog else set())
    lines = [line for line in load_lines(args, glossary) if line['page'] not in skip]
    if skip:
        print(f'pages not judged: {",".join(map(str, sorted(skip)))}')
    yomitoku = load_yomitoku(args.yomitoku_dir)
    args.output.mkdir(parents=True, exist_ok=True)
    history_path = args.history or args.output / 'history.tsv'
    done = {(r['id'], r['model'], r['prompt']): dict(r, page=int(r['page']), line_id=int(r['line_id']))
            for r in read_tsv(history_path)}
    human = {r['id']: r for r in read_tsv(args.human)}
    today = datetime.date.today().isoformat()

    items, counts = [], defaultdict(int)
    word_counts = Counter(w for line in lines for w in re.findall(r'[ァ-ヺー]{2,}', line['text']))
    alone_counts = standalone_counts(lines)
    if args.vocabulary:
        # Words from reviewed books of the series count as seen in this book.
        for row in read_tsv(args.vocabulary):
            word_counts[row['word']] += int(row['count'])
    new_history = []
    # Pass 1: collect matched lines and hunks, then score diacritic hunks with PARSeq
    # before any LLM request so CUDA memory is never shared between ONNX and llama-server.
    tcy_candidates = []
    for index, line in enumerate(lines):
        if line['vertical']:
            m = TCY_MARKER_RE.match(line['text'])
            if m:
                tcy_candidates.append((index, m.group(0)))

    line_hunks = []
    diacritic_candidates = []
    names, name_reasons = book_names(lines), {}
    for index, line in enumerate(lines):
        words = [text for box, text in yomitoku.get(line['page'], []) if iou(line['box'], box) > 0.5]
        if len(words) != 1:
            counts['unpaired lines'] += 1
            found = []
        else:
            found = hunks(line['text'], words[0], args.max_hunks)
            if found is None:
                counts['misaligned lines'] += 1
                found = []
        # 3-A: catch hidden errors where margin30 differs from agreeing margin14 == margin20
        # by a single character (even when YomiToku agreed with margin30 or failed to align).
        if line.get('margin_alt'):
            alt_hunks = hunks(line['text'], line['margin_alt'], 2)
            if alt_hunks:
                for s, e, f, t, c in alt_hunks:
                    overlaps = any(s < fe and fs < e for fs, fe, _, _, _ in found)
                    if not overlaps and len(f) == 1 and len(t) == 1 and c not in ('quote', 'bracket', 'dash', 'ndl-old-form'):
                        found.append((s, e, f, t, 'margin-outlier'))
        # A misread name of the book: replaces whatever hunk is at the place.
        for start, end, frm, to, name, reason in name_hunks(line, [line['raw']] + words, names, lines) if names else []:
            found = sorted([h for h in found if h[1] <= start or h[0] >= end] + [(start, end, frm, to, 'book-name')])
            name_reasons[(index, start)] = reason
        if found:
            line_hunks.append((index, line, found))
            text = line['text']
            for start, end, frm, to, category in found:
                if category == 'diacritic':
                    left, right = text[max(0, start - CONTEXT):start], text[end:end + CONTEXT]
                    hunk_id = f'{line["page"]}:{line["line_id"]}:{left}[{frm}→{to}]{right}'
                    diacritic_candidates.append((hunk_id, index, start, end, frm, to))

    margin_cache = args.diacritic_margins or (args.output / 'diacritic-margins.tsv')
    diacritic_scores = (compute_diacritic_margins(args.pdf, lines, diacritic_candidates, margin_cache, args.device)
                        if diacritic_candidates else {})

    # Run VLM tcy-marker recognition after ONNX PARSeq finishes so GPU memory is not shared.
    tcy_cache_path = args.tcy_markers or (args.output / 'tcy-markers.tsv')
    tcy_map = (recognize_tcy_markers(args.pdf, lines, tcy_candidates, tcy_cache_path, args.url, args.model)
               if tcy_candidates else {})
    tcy_by_index = {}
    for index, frm in tcy_candidates:
        marker = tcy_map.get((lines[index]['page'], lines[index]['line_id'], frm), '')
        if marker and marker != frm:
            tcy_by_index[index] = (frm, marker)
    tcy_replaced_ids = set()
    if tcy_by_index:
        by_idx = {idx: pos for pos, (idx, _, _) in enumerate(line_hunks)}
        for index, (frm, marker) in sorted(tcy_by_index.items()):
            line = lines[index]
            text = line['text']
            if index in by_idx:
                _, _, found = line_hunks[by_idx[index]]
                end_tcy = len(frm) + len(text[len(frm):]) - len(text[len(frm):].lstrip())
                kept = []
                for h in found:
                    s, e, f, t, _ = h
                    if s < len(frm) or (s <= end_tcy and s == e and t in (')', '）')):
                        left, right = text[max(0, s - CONTEXT):s], text[e:e + CONTEXT]
                        tcy_replaced_ids.add(f'{line["page"]}:{line["line_id"]}:{left}[{f}→{t}]{right}')
                    else:
                        kept.append(h)
                kept.insert(0, (0, len(frm), frm, marker, 'tcy-marker'))
                line_hunks[by_idx[index]] = (index, line, kept)
            else:
                line_hunks.append((index, line, [(0, len(frm), frm, marker, 'tcy-marker')]))
        line_hunks.sort(key=lambda x: x[0])

    for index, line, found in line_hunks:
        for start, end, frm, to, category in found:
            text = line['text']
            if category == 'margin-outlier':
                counts['margin-outlier'] += 1
                category = 'judge'
            if category == 'voicing' and at_join(line, start, end):
                # The voicing step skips a word running over the line break
                # (ピー|ル); the LLM decides it with the neighbouring lines (v2).
                category = 'joined-voicing'
            left, right = text[max(0, start - CONTEXT):start], text[end:end + CONTEXT]
            hunk_id = f'{line["page"]}:{line["line_id"]}:{left}[{frm}→{to}]{right}'
            if category == 'diacritic':
                margin, _ = diacritic_scores.get(hunk_id, (None, 0))
                if margin is not None and margin < DIACRITIC_MARGIN:
                    category = 'judge'
                    counts['diacritic-low-margin'] += 1
            elif category == 'one-sided' and not frm and to in MISSING_MARKS:
                dup = to in ('「', '」', '・') and ((start > 0 and text[start - 1] == to) or (end < len(text) and text[end] == to))
                if not dup and text.count(left + right) == 1:
                    category = 'judge'
                    counts['missing-mark'] += 1
            counts[category] += 1
            if category == 'tcy-marker':
                items.append(dict(id=hunk_id, page=line['page'], line_id=line['line_id'], left=left,
                                  ndl=frm, yomitoku=to, right=right, line=text, first='vlm-tcy',
                                  second='vlm-tcy', decision='yomitoku', model='vlm:tcy-marker',
                                  prompt='', date=today, index=index, start=start, end=end,
                                  reason='行頭の縦中横箇条書き記号をVLMで読み直した'))
                continue
            keep = names and category != 'book-name' and keeps_name(text, start, end, to, names, lines)
            if category == 'book-name' or keep:
                items.append(dict(id=hunk_id, page=line['page'], line_id=line['line_id'], left=left,
                                  ndl=frm, yomitoku=to, right=right, line=text, first='rule-name',
                                  second='rule-name', decision='ndl' if keep else 'yomitoku', model='rule:book-name',
                                  prompt='', date=today, index=index, start=start, end=end,
                                  reason=keep or name_reasons[(index, start)]))
                counts['book-name'] += bool(keep)
                continue
            if (frm, to) == ('一', '「') and not text[:start].strip() and line['raw'].lstrip().startswith('「'):
                # The margin re-read turned the line's opening 「 into 一 and
                # YomiToku reads 「 too: in 8 books all 21 such places were 「.
                items.append(dict(id=hunk_id, page=line['page'], line_id=line['line_id'], left=left,
                                  ndl=frm, yomitoku=to, right=right, line=text, first='rule-start',
                                  second='rule-start', decision='yomitoku', model='rule:start-bracket',
                                  prompt='', date=today, index=index, start=start, end=end,
                                  reason='行頭の「は余白なしのNDLとYomiTokuが「と読んだ'))
                counts['start-bracket'] += 1
                continue
            if category == 'judge' and paired_bracket(lines, index, start, frm):
                # 〈シャピアロン〉号: YomiToku read 〉 as ソ and the LLM liked the
                # result; a bracket whose partner is on the line is printed.
                category = 'paired-bracket'
            if category in ('judge', 'lookalike', 'joined-voicing'):
                choice, reason = book_word_choice(lines, index, start, end, frm, to, word_counts)
                if choice:
                    items.append(dict(id=hunk_id, page=line['page'], line_id=line['line_id'], left=left,
                                      ndl=frm, yomitoku=to, right=right, line=text, first='rule-word',
                                      second='rule-word', decision=choice, model='rule:book-word', prompt='',
                                      date=today, index=index, start=start, end=end, reason=reason))
                    counts['book-word'] += 1
                    continue
            if category == 'lookalike':
                kata, other = (frm, to) if is_katakana(frm) else (to, frm)
                choice = lookalike_choice(text, start, end, kata, other, word_counts, alone_counts)
                if choice:
                    pick = kata if choice == 'kata' else other
                    items.append(dict(id=hunk_id, page=line['page'], line_id=line['line_id'], left=left,
                                      ndl=frm, yomitoku=to, right=right, line=text, first='rule-shape',
                                      second='rule-shape', decision='ndl' if pick == frm else 'yomitoku',
                                      model='rule:lookalike', prompt='', date=today,
                                      index=index, start=start, end=end))
                    continue
                if kata in SAME_SHAPE:
                    category = 'lookalike-undecided'  # the LLM only guesses here; keep NDL
                else:
                    category = 'judge'  # ロ/口, カ/力: context can decide
            if category == 'bracket-swap':
                items.append(dict(id=hunk_id, page=line['page'], line_id=line['line_id'], left=left,
                                  ndl=frm, yomitoku=to, right=right, line=text, first='review',
                                  second='review', decision='split', model='rule:bracket-swap', prompt='',
                                  date=today, index=index, start=start, end=end))
                continue
            if category not in ('judge', 'old-form', 'joined-voicing'):
                # Rules keep NDL here, but a human verdict on the hunk still wins.
                if hunk_id in human:
                    items.append(dict(id=hunk_id, page=line['page'], line_id=line['line_id'], left=left,
                                      ndl=frm, yomitoku=to, right=right, line=text, first='skip',
                                      second='skip', decision='ndl', model=f'rule:{category}', prompt='',
                                      date=today, index=index, start=start, end=end))
                continue
            if category == 'old-form':
                items.append(dict(id=hunk_id, page=line['page'], line_id=line['line_id'], left=left, ndl=frm,
                                  yomitoku=to, right=right, line=text, first='rule', second='rule',
                                  decision='yomitoku', model='rule:old-form', prompt='', date=today,
                                  index=index, start=start, end=end))
                continue
            edge = at_edge(text, start, end)

            def asked(version):
                # At a line edge v1 also sees the line the sentence continues on.
                if version == 'v1' and edge:
                    version = 'v1-edge'
                record = done.get((hunk_id, args.model, version))
                if record is not None:
                    return record
                if version == 'v1':
                    mine, theirs = text, text[:start] + to + text[end:]
                elif version == 'v1-edge':
                    prev, nxt = neighbours(lines, index)
                    before = prev if edge == 'start' else ''
                    after = nxt if edge == 'end' else ''
                    mine = before + text + after
                    theirs = before + text[:start] + to + text[end:] + after
                else:
                    same_page = lambda i: 0 <= i < len(lines) and lines[i]['page'] == line['page']
                    before = lines[index - 1]['text'] if same_page(index - 1) else ''
                    after = lines[index + 1]['text'] if same_page(index + 1) else ''
                    mine = before + text[:start] + '【' + frm + '】' + text[end:] + after
                    theirs = before + text[:start] + '【' + to + '】' + text[end:] + after
                prompt = PROMPTS['v1' if version == 'v1-edge' else version]
                first = ask(args.url, args.model, prompt.format(a=mine, b=theirs))
                second = ask(args.url, args.model, prompt.format(a=theirs, b=mine))
                one = {'A': 'ndl', 'B': 'yomitoku'}.get(first)
                two = {'A': 'yomitoku', 'B': 'ndl'}.get(second)
                record = dict(id=hunk_id, page=line['page'], line_id=line['line_id'], left=left, ndl=frm,
                              yomitoku=to, right=right, line=text, first=first, second=second,
                              decision=one if one and one == two else 'split', model=args.model,
                              prompt=version, date=today)
                new_history.append(record)
                done[(hunk_id, args.model, version)] = record
                return record

            if category == 'joined-voicing':
                record = dict(asked('v2'))
            elif args.prompt == 'v1+v2':
                # v1 decides; v2 (context and caution) can veto a change to YomiToku.
                # On the Summer Door review this kept 40 of v1's 41 fixes and cut
                # its breakages from 6 to 2.
                one, two = asked('v1'), asked('v2')
                decision = one['decision']
                if decision == 'yomitoku' and two['decision'] == 'ndl':
                    decision = 'split'
                record = dict(one, decision=decision, prompt='v1+v2', first2=two['first'], second2=two['second'])
            else:
                record = asked(args.prompt)
            items.append(dict(record, index=index, start=start, end=end))

    # Settle 1-char split hunks and bracket-swaps using PARSeq word-crop margins.
    # Across 6 reviewed books (218 hunks), margin <= -10 picked YomiToku 74/74 (100%)
    # and bracket-swap pairs separated 16/16 (100%) by their group margin.
    crop_targets = [(it['id'], it['index'], it['start'], it['end'], it['ndl'], it['yomitoku'])
                    for it in items
                    if it['decision'] == 'split' and len(it['ndl']) == 1 and len(it['yomitoku']) == 1]
    if crop_targets:
        crop_scores = compute_diacritic_margins(args.pdf, lines, crop_targets, margin_cache, args.device)
        # Group bracket-swaps by (ndl, yomitoku) pair.
        bs_groups = defaultdict(list)
        for it in items:
            if it.get('model') == 'rule:bracket-swap':
                m, _ = crop_scores.get(it['id'], (None, 0))
                if m is not None:
                    bs_groups[(it['ndl'], it['yomitoku'])].append(m)
        bs_decision = {}
        for pair, vals in bs_groups.items():
            if all(v >= BRACKET_STRONG for v in vals):
                bs_decision[pair] = ('ndl', f'画像確率差がすべて+{BRACKET_STRONG:.0f}以上（最小{min(vals):+.1f}）')
            elif sum(vals) < 0 and min(vals) <= -5.0 and max(vals) < BRACKET_STRONG:
                bs_decision[pair] = ('yomitoku', f'画像確率差の合計{sum(vals):+.1f}（最小{min(vals):+.1f}）')
        for it in items:
            if it['decision'] != 'split' or len(it['ndl']) != 1 or len(it['yomitoku']) != 1:
                continue
            if it.get('model') == 'rule:bracket-swap':
                dec = bs_decision.get((it['ndl'], it['yomitoku']))
                if dec:
                    it['decision'], it['reason'] = dec
                    it['first'] = it['second'] = 'rule-crop'
                    counts['crop-bracket'] += 1
            else:
                m, _ = crop_scores.get(it['id'], (None, 0))
                if m is not None and m <= SPLIT_YOMI_MARGIN:
                    it['decision'] = 'yomitoku'
                    it['first'] = it['second'] = 'rule-crop'
                    it['reason'] = f'切り出し画像のPARSeq確率差 {m:+.1f}'
                    counts['crop-split'] += 1

    # A human verdict that no longer matches a hunk (the text before it changed,
    # e.g. after a new voicing glossary) would be dropped silently; stop instead.
    overridden_keys = ({(int(r['page']), int(r['line_id'])) for r in read_tsv(args.overrides)}
                       if args.overrides else set())
    # A verdict whose result is already in the line (an earlier step, such as the
    # Stockmark-OCR バ/パ step, made the same fix) is settled, not lost.
    # The context to the right may itself have been fixed by that step (ただ[ぺ→べ]んぺんと
    # after ぺんぺん→べんべん), so it is compared without voicing marks.
    line_text = {(line['page'], line['line_id']): line['text'].replace(' ', '') for line in lines}
    bare = lambda s: ''.join(c for c in unicodedata.normalize('NFD', s) if c not in '゙゚')
    def settled(v):
        text, head = line_text.get((int(v['page']), int(v['line_id'])), ''), (v['left'] + v['to']).replace(' ', '')
        right = bare(v['right'].replace(' ', ''))
        return any(bare(text[i + len(head):i + len(head) + len(right)]) == right
                   for i in range(len(text)) if text.startswith(head, i))
    orphans = sorted(hid for hid in (set(human) - {item['id'] for item in items})
                     if hid not in tcy_replaced_ids
                     and (int(human[hid]['page']), int(human[hid]['line_id'])) not in overridden_keys
                     and not settled(human[hid]))
    # The same name or phrase recurs (フォーサイス＝スコット): a verdict on one hunk
    # applies to unreviewed hunks with the same readings and the same 4 characters
    # on each side, unless verdicts on such hunks disagree.
    signature = lambda it: (it['left'], it['ndl'], it['yomitoku'], it['right'])
    by_signature = defaultdict(set)
    for item in items:
        verdict = human.get(item['id'])
        if verdict:
            by_signature[signature(item)].add((verdict['verdict'], verdict['to'], verdict['from'], verdict['left'], verdict['right']))
    propagated = {}
    for item in items:
        found = by_signature.get(signature(item))
        if item['id'] not in human and found and len(found) == 1:
            v, to, frm, left, right = next(iter(found))
            propagated[item['id']] = dict(id=item['id'], page=item['page'], line_id=item['line_id'], left=left,
                                          to=to, right=right, verdict=v, propagated='yes', **{'from': frm})
    # A verdict on a hunk inside a katakana word applies wherever the word recurs
    # (シンゲン[ー→―]フー before は, の, や ...), here or in reviewed books of the series.
    by_word = series_verdicts(args.series)
    for item in items:
        verdict = human.get(item['id'])
        if verdict and verdict['verdict'] in ('ndl', 'yomitoku'):
            key = word_key(lines[item['index']]['text'], item['start'], item['end'], item['ndl'], item['yomitoku'])
            if key:
                by_word[key].add(verdict['to'])
    words_applied = 0
    for item in items:
        if item['id'] in human or item['id'] in propagated:
            continue
        found = by_word.get(word_key(lines[item['index']]['text'], item['start'], item['end'],
                                     item['ndl'], item['yomitoku']))
        if found and len(found) == 1 and (to := next(iter(found))) in (item['ndl'], item['yomitoku']):
            propagated[item['id']] = dict(id=item['id'], page=item['page'], line_id=item['line_id'],
                                          left=item['left'], to=to, right=item['right'], propagated='word',
                                          verdict='ndl' if to == item['ndl'] else 'yomitoku', **{'from': item['ndl']})
            words_applied += 1
    print(f'verdicts applied by word: {words_applied}')
    # A book sets one bracket style (its log entries in 【】, not 『』): a swap
    # decided by a person applies to the other swaps of the same two marks.
    by_marks = defaultdict(set)
    for item in items:
        verdict = human.get(item['id'])
        if verdict and item.get('model') == 'rule:bracket-swap' and verdict['verdict'] in ('ndl', 'yomitoku', 'ok'):
            by_marks[(item['ndl'], item['yomitoku'])].add(verdict['to'])
    for item in items:
        found = by_marks.get((item['ndl'], item['yomitoku']))
        if (item.get('model') == 'rule:bracket-swap' and item['id'] not in human
                and item['id'] not in propagated and found and len(found) == 1):
            propagated[item['id']] = dict(id=item['id'], page=item['page'], line_id=item['line_id'],
                                          left=item['left'], to=next(iter(found)), right=item['right'],
                                          verdict='ok', propagated='yes', **{'from': item['ndl']})
    if orphans:
        raise SystemExit(f'{len(orphans)} human verdicts match no hunk (text changed?): {orphans[:5]}')
    human.update(propagated)
    write_header = not history_path.exists()
    with history_path.open('a', newline='') as handle:
        writer = csv.DictWriter(handle, HISTORY, delimiter='\t', lineterminator='\n', extrasaction='ignore')
        if write_header:
            writer.writeheader()
        writer.writerows(new_history)

    corrections = []
    for item in items:
        verdict = human.get(item['id'])
        if verdict:
            text = lines[item['index']]['text']
            to, start, end = resolve(verdict, item, text)
            item['human_snippet'] = text[item['start'] - len(item['left']):start] + to + text[end:item['end'] + len(item['right'])]
            if to != text[start:end]:
                corrections.append((dict(item, start=start, end=end), to, 'human'))
        elif item['decision'] == 'yomitoku':
            corrections.append((item, item['yomitoku'], 'rule' if item['first'] == 'rule' else 'llm'))
    # Hunks closer than their context would overlap when applied; merge them.
    merged = []
    for item, to, source in sorted(corrections, key=lambda c: (c[0]['index'], c[0]['start'])):
        last = merged[-1] if merged else None
        if last and last['index'] == item['index'] and item['start'] - last['end'] < 2 * CONTEXT:
            text = lines[item['index']]['text']
            last.update(to=last['to'] + text[last['end']:item['start']] + to, end=item['end'],
                        id=last['id'] + ' + ' + item['id'], source=','.join(sorted({last['source'], source})))
            continue
        merged.append(dict(index=item['index'], start=item['start'], end=item['end'], to=to,
                           id=item['id'], source=source, page=item['page'], line_id=item['line_id']))
    with (args.output / 'corrections.tsv').open('w', newline='') as handle:
        writer = csv.writer(handle, delimiter='\t', lineterminator='\n')
        writer.writerow(['id', 'page', 'line_id', 'left', 'from', 'to', 'right', 'source'])
        for c in merged:
            text = lines[c['index']]['text']
            writer.writerow([c['id'], c['page'], c['line_id'], text[max(0, c['start'] - CONTEXT):c['start']],
                             text[c['start']:c['end']], c['to'], text[c['end']:c['end'] + CONTEXT], c['source']])
    if args.no_review:
        print(f'{len(new_history)} hunks asked now, {len(merged)} corrections: {args.output / "corrections.tsv"}')
        return

    # Split answers need a person; answers the LLM gave twice alike (and rule
    # decisions) are mostly right and go to a folded section; human-decided last.
    group = lambda it: review_group(it, human)
    order = {'yomitoku': 0, 'split': 1, 'ndl': 2}
    items.sort(key=lambda it: (group(it), order[it['decision']], it['page'], it['line_id']))
    images = args.review / 'img'
    images.mkdir(parents=True, exist_ok=True)
    document = pypdfium2.PdfDocument(str(args.pdf))
    by_page = defaultdict(list)
    for n, item in enumerate(items):
        by_page[item['page']].append((n, item))
    for page, entries in sorted(by_page.items()):
        image = document[page - 1].render(scale=300 / 72).to_pil().convert('L')
        for n, item in entries:
            for name, picture in zip(('thumb', 'line', 'zoom'),
                                     crops(image, lines[item['index']], item['start'], max(item['end'], item['start'] + 1))):
                if name == 'zoom' and line_shaped(item):
                    picture = picture.resize((picture.width * 2, picture.height * 2))  # 6x for thin marks
                picture.save(images / f'{n}-{name}.jpg', quality=85)
    document.close()

    page = render_review(ReviewContext(args.title, args.review, args.human),
                         items=items, human=human, lines=lines, counts=counts, model=args.model)
    (args.review / 'index.html').write_text(page.html, encoding='utf-8')
    summary = page.summary
    print(summary)
    unreviewed = [i for i in items if i['id'] not in human]
    print(f'{len(new_history)} hunks asked now, {len(merged)} corrections: {args.output / "corrections.tsv"}')
    print(f'unreviewed LLM/rule decisions: {len(unreviewed)} '
          f'(applied {sum(i["decision"] == "yomitoku" for i in unreviewed)}); review: {args.review / "index.html"}')


if __name__ == '__main__':
    main()
