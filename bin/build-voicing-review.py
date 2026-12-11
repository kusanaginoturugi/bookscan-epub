#!/usr/bin/env python
"""Settle dakuten/handakuten katakana spellings (バ/パ) and build a review page.

Run with .venv-ndl/bin/python. The NDLOCR-Lite text is what
bin/build-searchable-book.sh places (margin30 for lines >= --min-height,
--fix-dashes, --fix-brackets). A pair of katakana words that differ by one
バ行/パ行 kana is a candidate when both forms occur in the book (as in
bin/auto-variant-glossary.py), or when YomiToku (--yomitoku-dir) or
Stockmark-OCR (--stockmark-dir, bin/stockmark-read.py) reads the other form on
the same page.

--auto-crop re-reads every occurrence cropped from the page at full
resolution with the NDLOCR-Lite recognizers (the line-wide read shrinks the
marks away) and scores both spellings at the mark: log P of the one read minus
log P of the other, summed over the three recognizers. Places with a margin of
STRONG or more decide the pair: one spelling when the strong places agree (up to
MINORITY against them; with fewer than FEW, no place may lean the other way;
with none, two or more weak places all leaning one way and adding up to STRONG),
"both" when strong places point both ways. With
--llm-url, a pair left undecided is asked place by place (passage of three
lines, both orders, answers kept in --llm-history): an answer counts when both
orders agree and the weak margin (LEAN or more) does not lean the other way; all places
answered alike decide the pair, different answers make it "both".
Pairs still undecided wait for a person. A pair that is "both", decided so or
chosen by a person, is fixed place by place: a strong place takes what its
image shows, a weaker one the LLM's answer, and a place neither settles keeps
NDL's read. Checked against the pairs settled by
the user in six books (bin/study/check-voicing-judges.py, docs/progress.md).
A word over a line or page break (line_joins) is no candidate; its tail and
head crops put together are scored as one word, and a kana flips when the
margin is STRONG for the other mark, or leans that way while the book backs
the other spelling: the pair is decided for it, or only it is a whole word
elsewhere in the book (joined_fixes).

The page shows each pair with a few occurrences (YomiToku disagreements first):
page thumbnail with a red box, the line, and the word at 3x. The reviewer picks
a spelling, "both" (two real words), or leaves the automatic decision; the page
exports the explicit choices as TSV (a, b, choice) for --human. --glossary-out
writes the glossary for rebuild-text-layer.py --glossary --fix-variants from
human choices, then automatic ones. A word kept as "both" is listed as verified
when it is a one-kana variant of a chosen term, so --fix-variants leaves it.
An older --human file in glossary form (term, variants, note keep:a/b) is read
as pair choices too.

Hiragana (ぼつん/ぽつん, 火ぶくれ) are not words of pairs. With --stockmark-dir and
--auto-crop, each hiragana バ行/パ行 kana that Stockmark-OCR reads with the
other mark (aligned over the page) is scored on a crop of the kana with two
characters on each side (stockmark_places): a margin of STRONG or more for
Stockmark's mark fixes it ('stockmark-margin'), one as strong for NDL's keeps
it, and with --llm-url a weaker one is asked as the pairs are ('stockmark-llm');
a weak one whose twin in a repeated word (ばらばら) was fixed by image follows
it ('stockmark-twin').
On the 46 places of five reviewed books where Stockmark-OCR and the finished
text differed, the image margin fixed 25 of the 32 the text had wrong and
overruled none of the 13 it had right (docs/ocr-engines.md). Stockmark-OCR's
own text never goes in: it rewrites wording and modernizes old kanji. Places
left undecided keep NDL's read and are listed in the log.

usage: bin/build-voicing-review.py PDF OCR_DIR OUT_DIR --ocr-stem STEM
         [--recognized margin.tsv] [--yomitoku-dir DIR] [--stockmark-dir DIR]
         [--auto-crop --device cuda]
         [--human pairs.tsv] [--glossary-out glossary.tsv] [--title NAME]
"""

import argparse
import csv
import difflib
import html
import importlib.util
import json
import os
import shlex
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pypdfium2
from PIL import ImageDraw

from text_layer_utils import catalog_pages, fix_brackets, fix_dashes, line_joins, margin_text, parse_pages

TOKEN = re.compile(r"(?<![ァ-ヴー])(?![ァィゥェォッャュョヮヵヶー])[ァ-ヴ][ァ-ヴー]*")  # no ー or small kana first
HIRA_VOICED = set('ばびぶべぼぱぴぷぺぽ')
VOICED = set('バビブベボパピプペポ') | HIRA_VOICED
VOICING = str.maketrans('バビブベボパピプペポばびぶべぼぱぴぷぺぽ', 'パピプペポバビブベボぱぴぷぺぽばびぶべぼ')
HIRAGANA = re.compile('[ぁ-ゖ]')
WS = re.compile(r'\s+')


def variants(word):
    for index, char in enumerate(word):
        if char in VOICED:
            yield word[:index] + char.translate(VOICING) + word[index + 1:]


def load_lines(args):
    recognized = {}
    if args.recognized:
        with args.recognized.open(newline='') as handle:
            recognized = {(int(r['page']), int(r['line_id'])): r for r in csv.DictReader(handle, delimiter='\t')}
    lines = []
    for path in sorted(args.ocr_dir.glob(f'{args.ocr_stem}_*.json')):
        page = int(path.stem.rsplit('_', 1)[1])
        items = json.loads(path.read_text())['contents'][0]
        joins = line_joins([item['text'] for item in items])
        for position, item in enumerate(items):
            text = item['text']
            text = margin_text(text, recognized.get((page, int(item['id']))), args.column, args.min_height)
            vertical = item['isVertical'] == 'true'
            if vertical:
                text = fix_brackets(fix_dashes(text))
            xs = [p[0] for p in item['boundingBox']]
            ys = [p[1] for p in item['boundingBox']]
            lines.append(dict(page=page, line_id=int(item['id']), box=(min(xs), min(ys), max(xs), max(ys)),
                              vertical=vertical, text=text, joined=joins[position]))
    # A word also runs over the page break (〈シャビ|アロン〉号 on pages 353 and 354);
    # page numbers are not OCR lines, so the last line meets the next page's first.
    for before, after in zip(lines, lines[1:]):
        if after['page'] == before['page'] + 1 and line_joins([before['text'], after['text']])[0][1]:
            before['joined'] = (before['joined'][0], True)
            after['joined'] = (True, after['joined'][1])
    return lines


def load_yomitoku(directory):
    pages = {}
    for path in directory.glob('*_p*.json'):
        page = int(path.stem.rsplit('_p', 1)[1])
        data = json.loads(path.read_text())
        pages[page] = WS.sub('', ''.join(p['contents'] or '' for p in data['paragraphs']))
    return pages


def load_stockmark(directory):
    """{page: text} from bin/stockmark-read.py (OUT/pNNNN.json), spaces removed."""
    spec = importlib.util.spec_from_file_location('stockmark_read', Path(__file__).resolve().parent / 'stockmark-read.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {int(path.stem[1:]): WS.sub('', module.page_text(path.read_text()))
            for path in directory.glob('p[0-9]*.json')}


def find_pairs(lines, yomitoku, min_length, stockmark=None):
    occurrences = defaultdict(list)  # word -> [(line index, start, end)]
    for index, line in enumerate(lines):
        text = line['text']
        lo, hi = len(text) - len(text.lstrip()), len(text.rstrip())
        for match in TOKEN.finditer(text):
            # A word running over the line break (パター|ン) is not a word of its
            # own at either side; a lone kana is usually such a piece too, and as
            # a glossary term it would rewrite every standalone ボ in the book.
            if (line['joined'][0] and match.start() == lo) or (line['joined'][1] and match.end() == hi):
                continue
            if len(match.group()) >= 2 and VOICED & set(match.group()):
                occurrences[match.group()].append((index, match.start(), match.end()))
    pairs = {}
    for word, places in occurrences.items():
        for other in variants(word):
            key = tuple(sorted((word, other)))
            if other in occurrences and len(word) >= min_length:
                pairs.setdefault(key, {'yomi': {}, 'stock': {}})
            for index, start, end in places:
                for source, pages in (('yomi', yomitoku), ('stock', stockmark or {})):
                    text = pages.get(lines[index]['page'])
                    if text and word not in text and other in text:
                        pairs.setdefault(key, {'yomi': {}, 'stock': {}})[source][(index, start)] = other
    for info in pairs.values():
        info.setdefault('stock', {})
    return occurrences, pairs


def voicing_margins(models, image, word):
    """{k: margin} for each バ行/パ行 kana word[k]: log P(word[k]) - log P(the other
    mark) at its position, summed over the three recognizers. Positive means the
    image looks like the spelling read, negative like the other one. Each model's
    read is aligned to word without the marks; a model whose read does not cover
    word[k] says nothing about it."""
    margins = defaultdict(float)
    for model in models:
        if not hasattr(model, 'char_index'):
            model.char_index = {c: i + 1 for i, c in enumerate(model.charlist)}  # class 0 ends the text
        logits = model.session.run(model.output_names, {model.input_names[0]: model.preprocess(image)})[0][0]
        indices = logits.argmax(axis=1)
        stop = np.where(indices == 0)[0]
        read = ''.join(model.charlist[i - 1] for i in indices[:stop[0] if stop.size else len(indices)])
        logp = logits - np.logaddexp.reduce(logits, axis=1, keepdims=True)
        matcher = difflib.SequenceMatcher(None, base(word), base(read), autojunk=False)
        for a, b, size in matcher.get_matching_blocks():
            for k in range(a, a + size):
                other = word[k].translate(VOICING)
                if word[k] in VOICED and word[k] in model.char_index and other in model.char_index:
                    row = logp[b + k - a]
                    margins[k] += float(row[model.char_index[word[k]]] - row[model.char_index[other]])
    return dict(margins)


_recognizers = {}


def recognizers(device):
    """(ocr-sensitivity module, the three NDLOCR-Lite recognizers), loaded once."""
    if device not in _recognizers:
        spec = importlib.util.spec_from_file_location('ocr_sensitivity', Path(__file__).resolve().parent / 'ocr-sensitivity.py')
        sensitivity = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sensitivity)
        _recognizers[device] = sensitivity, sensitivity.recognizers(device)
    return _recognizers[device]


def word_crop(image, line, start, end, margin=0.3):
    """The characters start:end of line cut from the page image (300 dpi), with
    margin characters more at both ends; the character pitch is the box length
    over the text length."""
    x0, y0, x1, y1 = line['box']
    size = max(len(line['text']), 1)
    if line['vertical']:
        per = (y1 - y0) / size
        box = (x0 - 4, y0 + (start - margin) * per, x1 + 4, y0 + (end + margin) * per)
    else:
        per = (x1 - x0) / size
        box = (x0 + (start - margin) * per, y0 - 4, x0 + (end + margin) * per, y1 + 4)
    bx0, by0, bx1, by1 = (int(v) for v in box)
    return image[max(0, by0):by1, max(0, bx0):bx1]


def crop_readings(lines, places, pdf, device, margin=0.3):
    """({(line index, start, end): text}, {place: voicing_margins}) from
    re-reading each word crop alone."""
    sensitivity, models = recognizers(device)
    by_page = defaultdict(list)
    for place in sorted(places):
        by_page[lines[place[0]]['page']].append(place)
    readings, margins = {}, {}
    document = pypdfium2.PdfDocument(str(pdf))
    for page, items in sorted(by_page.items()):
        image = np.array(document[page - 1].render(scale=300 / 72).to_pil().convert('RGB'))
        crops_ = [(n, word_crop(image, lines[index], start, end, margin), end - start)
                  for n, (index, start, end) in enumerate(items)]
        texts = sensitivity.recognize(models, crops_)
        for n, place in enumerate(items):
            readings[place] = texts[n]
            if crops_[n][1].size:
                margins[place] = voicing_margins(models, crops_[n][1], line_word(lines, place))
    document.close()
    return readings, margins


def line_word(lines, place):
    index, start, end = place
    return lines[index]['text'][start:end]


# A place whose margin is at least STRONG counts as the image deciding it. On
# six reviewed books (357 settled pairs) every pair with a strong place was
# decided right this way; the margins of wrong single places were mostly below 8.
STRONG = 8.0
# Strong places against the majority up to this share are misreads of one
# word (ブローヒリオ, 183 to 1); more make the pair two words of the book.
MINORITY = 0.05
# A spelling backed by fewer strong places than this is not chosen when any
# place leans the other way, however weakly (バック 1 strong, パック 1 weak: both).
FEW = 3
# A weaker margin than this is about as often wrong as right (18 to 28 on the
# six books), so it does not overrule an LLM answer.
LEAN = 3.0


def margin_decide(key, occurrences, margins):
    """(choice, note) for a pair from the word-crop margins. choice is a
    spelling, 'both' (both words are in the book: ビッグ・バン and パン), or None
    when no place is strong (unless two or more weak places all lean one way
    and add up to STRONG) or a few strong places meet one leaning the other
    way."""
    a, b = key
    k = next(i for i in range(len(a)) if a[i] != b[i])
    votes = {}  # place -> (word read there, margin toward a)
    for word in key:
        for place in occurrences.get(word, []):
            if k in margins.get(place, {}):
                votes[place] = (word, margins[place][k] if word == a else -margins[place][k])
    strong_a = sum(v >= STRONG for _, v in votes.values())
    strong_b = sum(v <= -STRONG for _, v in votes.values())
    note = f'画像 {a}:{strong_a} {b}:{strong_b}（弱い {len(votes) - strong_a - strong_b}）'
    if not strong_a and not strong_b:
        # Weak places that all lean one way add up (シャピ: 6.8, 7.8 and 7.5).
        total = sum(v for _, v in votes.values())
        if len(votes) >= 2 and abs(total) >= STRONG and all((v > 0) == (total > 0) for _, v in votes.values()):
            return (a if total > 0 else b), note + f'。弱い箇所がそろって {a if total > 0 else b}'
        return None, note
    if strong_a and strong_b and min(strong_a, strong_b) / (strong_a + strong_b) > MINORITY:
        return 'both', note
    winner, strong, against = (a, strong_a, b) if strong_a > strong_b else (b, strong_b, a)
    if strong < FEW and any((v < 0) == (winner == a) for _, v in votes.values()):
        return None, note + f'。{against}寄りの箇所あり'
    return winner, note


LLM_PROMPT = """次のA・Bは、小説をOCRで読み取った同じ箇所です。{what}の濁点・半濁点だけが違います。
OCRは「バ」と「パ」のような濁点・半濁点をよく読み違えます。日本語の文章として自然で正しい方を、AかBの1文字だけで答えてください。

A: {a}

B: {b}"""


def passages(lines, place, key):
    """{spelling: the previous, current and next line of the same page with that
    spelling at place}, the text shown to the LLM."""
    index, start, end = place
    page = lines[index]['page']
    same_page = lambda i: 0 <= i < len(lines) and lines[i]['page'] == page
    before = lines[index - 1]['text'] if same_page(index - 1) else ''
    after = lines[index + 1]['text'] if same_page(index + 1) else ''
    text = lines[index]['text']
    return {w: before + text[:start] + w + text[end:] + after for w in key}


class LlmVoicing:
    """Asks the LLM (bin/auto-variant-glossary.ask) which spelling reads right,
    in both orders; answers are kept in a TSV (first, second, answer) and never
    asked twice."""

    def __init__(self, url, model, history):
        spec = importlib.util.spec_from_file_location(
            'auto_variant_glossary', Path(__file__).resolve().parent / 'auto-variant-glossary.py')
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.url, self.model, self.history = url, model, history
        self.answers = {}
        if history and history.exists():
            with history.open(newline='') as handle:
                self.answers = {(r['first'], r['second']): r['answer']
                                for r in csv.DictReader(handle, delimiter='\t', quoting=csv.QUOTE_NONE)}
        self.asked = 0

    def ask(self, first, second, what='カタカナ語1語'):
        if (first, second) not in self.answers:
            answer = self.module.ask(self.url, self.model, LLM_PROMPT.format(what=what, a=first, b=second))
            self.answers[(first, second)] = answer
            self.asked += 1
            if self.history:
                new = not self.history.exists()
                with self.history.open('a', newline='') as handle:
                    writer = csv.writer(handle, delimiter='\t', lineterminator='\n', quoting=csv.QUOTE_NONE,
                                        escapechar='\\')
                    if new:
                        writer.writerow(['first', 'second', 'answer'])
                    writer.writerow([first, second, answer])
        return self.answers[(first, second)]

    def choose(self, lines, place, key, what='カタカナ語1語'):
        """The spelling the LLM picks in both orders, or None."""
        a, b = key
        text = passages(lines, place, key)
        one = {'A': a, 'B': b}.get(self.ask(text[a], text[b], what))
        two = {'A': b, 'B': a}.get(self.ask(text[b], text[a], what))
        return one if one and one == two else None


def llm_place(key, place, word, margins, lines, llm, what='カタカナ語1語'):
    """The spelling the LLM picks at place (NDL read word there), or None: both
    orders must agree and the weak image margin (LEAN or more) must not lean
    the other way."""
    a, b = key
    k = next(i for i in range(len(a)) if a[i] != b[i])
    answer = llm.choose(lines, place, key, what)
    m = margins.get(place, {}).get(k)
    if answer and m and abs(m) >= LEAN and answer != (word if m > 0 else (b if word == a else a)):
        return None
    return answer


def llm_decide(key, occurrences, margins, lines, llm):
    """(choice, note) for a pair no place decided by image. Every place is asked
    (llm_place). With every place answered, one spelling everywhere decides the
    pair and different ones make it 'both'; else None."""
    a, b = key
    picked = Counter(llm_place(key, place, word, margins, lines, llm)
                     for word in key for place in occurrences.get(word, []))
    note = f'LLM {a}:{picked[a]} {b}:{picked[b]} 決まらない:{picked[None]}'
    if not picked or picked[None]:
        return None, note
    return (next(iter(picked)) if len(picked) == 1 else 'both'), note


def place_fixes(key, occurrences, margins, lines, llm):
    """{place: (spelling, source)} for a pair that is both words (chosen by a
    person or decided automatically): each place takes what its image shows
    when the margin is STRONG ('auto-margin'), else the LLM's answer
    (llm_place, 'llm'), and is fixed where that differs from NDL's read.
    Places neither settles keep NDL's read."""
    a, b = key
    k = next(i for i in range(len(a)) if a[i] != b[i])
    fixes = {}
    for word in key:
        other = b if word == a else a
        for place in occurrences.get(word, []):
            m = margins.get(place, {}).get(k)
            if m is not None and abs(m) >= STRONG:
                to, source = (word if m > 0 else other), 'auto-margin'
            elif llm:
                to, source = llm_place(key, place, word, margins, lines, llm), 'llm'
            else:
                continue
            if to and to != word:
                fixes[place] = (to, source)
    return fixes


def stockmark_places(lines, stockmark):
    """{(line index, k): kana} for each hiragana バ行/パ行 kana k of the NDL text
    that Stockmark-OCR reads with the other mark: the page's lines (spaces
    removed, NFKC per character) aligned to its page text, one-for-one
    replacements only."""
    by_page = defaultdict(list)
    for index, line in enumerate(lines):
        by_page[line['page']].append(index)
    out = {}
    for page, indexes in by_page.items():
        theirs = stockmark.get(page)
        if not theirs:
            continue
        ours, owner = [], []
        for index in indexes:
            for k, ch in enumerate(lines[index]['text']):
                if not ch.isspace():
                    for c in unicodedata.normalize('NFKC', ch):
                        ours.append(c)
                        owner.append((index, k))
        theirs = unicodedata.normalize('NFKC', theirs)
        matcher = difflib.SequenceMatcher(None, ours, theirs, autojunk=False)
        for op, i1, i2, j1, j2 in matcher.get_opcodes():
            if op != 'replace' or i2 - i1 != j2 - j1:
                continue
            for i, j in zip(range(i1, i2), range(j1, j2)):
                if ours[i] in HIRA_VOICED and ours[i].translate(VOICING) == theirs[j]:
                    out[owner[i]] = theirs[j]
    return out


def hiragana_span(text, k):
    """(start, end) around text[k]: the run of hiragana it is in, up to two
    characters on each side, so a fix reads as a word (ぼつん→ぽつん)."""
    start, end = k, k + 1
    while start > k - 2 and start > 0 and HIRAGANA.match(text[start - 1]):
        start -= 1
    while end < k + 3 and end < len(text) and HIRAGANA.match(text[end]):
        end += 1
    return start, end


def stockmark_fixes(lines, places, pdf, device, llm):
    """({place: (spelling, source)}, notes) for the hiragana places Stockmark-OCR
    reads with the other mark (stockmark_places). The kana with two characters
    on each side is cut from the page and scored as in crop_readings (positive:
    NDL's mark): STRONG or more against NDL fixes it ('stockmark-margin'),
    STRONG or more for NDL keeps it, and a weaker one goes to the LLM as a pair
    place does (llm_place, 'stockmark-llm'). A place still open whose twin in a
    repeated word (ばらばら, ぺんぺん: the same kana two or three characters
    away) was fixed by image to the same mark follows it ('stockmark-twin').
    Fixes of one word, or closer than the four characters of context a
    correction carries, are joined into one place. A place nothing settles keeps
    NDL's read and is noted."""
    sensitivity, models = recognizers(device)
    by_page = defaultdict(list)
    for (index, k), to in sorted(places.items()):
        by_page[lines[index]['page']].append((index, k, to))
    decided, margins, notes = {}, {}, []  # (index, k) -> (kana, source)
    document = pypdfium2.PdfDocument(str(pdf))
    for page, items in sorted(by_page.items()):
        image = np.array(document[page - 1].render(scale=300 / 72).to_pil().convert('RGB'))
        for index, k, to in items:
            text = lines[index]['text']
            lo, hi = max(0, k - 2), min(len(text), k + 3)
            crop = word_crop(image, lines[index], lo, hi)
            margins[(index, k)] = voicing_margins(models, crop, text[lo:hi]).get(k - lo) if crop.size else None
    document.close()
    open_places = []
    for (index, k), to in sorted(places.items()):
        m = margins[(index, k)]
        if m is not None and m <= -STRONG:
            decided[(index, k)] = (to, 'stockmark-margin')
        elif m is None or m < STRONG:
            open_places.append((index, k, to))
    for index, k, to in open_places:
        text = lines[index]['text']
        m = margins[(index, k)]
        twin = any(decided.get((index, k + d)) == (to, 'stockmark-margin') and text[k + d] == text[k]
                   for d in (-3, -2, 2, 3) if 0 <= k + d < len(text))
        if twin:
            decided[(index, k)] = (to, 'stockmark-twin')
            continue
        start, end = hiragana_span(text, k)
        word = text[start:end]
        other = word[:k - start] + to + word[k - start + 1:]
        if llm:
            key = tuple(sorted((word, other)))
            place = (index, start, end)
            answer = llm_place(key, place, word, {place: {k - start: m}} if m is not None else {}, lines, llm,
                               what='1文字')
            if answer == other:
                decided[(index, k)] = (to, 'stockmark-llm')
                continue
        notes.append(f'{lines[index]["page"]}:{lines[index]["line_id"]} {word}→{other} (margin {m})')
    # One place per word: spans that overlap in a line are joined.
    fixes = {}
    by_line = defaultdict(list)
    for (index, k), value in sorted(decided.items()):
        by_line[index].append((k, value))
    for index, items in by_line.items():
        text = lines[index]['text']
        groups = []
        for k, (to, source) in items:
            start, end = hiragana_span(text, k)
            # Corrections carry four characters of context on each side, so
            # fixes closer than that would break each other's context.
            if groups and start < groups[-1][1] + 4:
                groups[-1][1] = max(groups[-1][1], end)
                groups[-1][2].append((k, to, source))
            else:
                groups.append([start, end, [(k, to, source)]])
        for start, end, changes in groups:
            word = list(text[start:end])
            for k, to, _ in changes:
                word[k - start] = to
            sources = {source for _, _, source in changes}
            source = 'stockmark-llm' if 'stockmark-llm' in sources else (
                'stockmark-margin' if 'stockmark-margin' in sources else 'stockmark-twin')
            fixes[(index, start, end)] = (''.join(word), source)
    return fixes, notes


def base(word):
    """The word with dakuten and handakuten removed (バルブ, パルプ -> ハルフ)."""
    return ''.join(unicodedata.normalize('NFD', ch)[0] for ch in word)


def agreed_fixes(occurrences, readings, yomitoku, lines, settled, stockmark=None):
    """{place: spelling} where the word-crop re-read and YomiToku (or
    Stockmark-OCR) agree on another spelling that differs from NDL's only in
    dakuten/handakuten. Places of pairs already settled (auto or human) are
    left to the glossary."""
    fixes = {}
    for word, places in occurrences.items():
        for place in places:
            if place in settled:
                continue
            page = lines[place[0]]['page']
            witnesses = (yomitoku.get(page, ''), (stockmark or {}).get(page, ''))
            for token in TOKEN.findall(readings.get(place, '')):
                if (token != word and len(token) == len(word) and base(token) == base(word)
                        and any(token in text for text in witnesses)):
                    fixes[place] = token
                    break
    return fixes


def joined_words(lines):
    """[(tail place, head place)] for the katakana words with バ行/パ行 kana that
    run over a line or page break (line_joins): the tail of one line and the
    head of the next, which find_pairs leaves out as fragments."""
    out = []
    for index, (line, after) in enumerate(zip(lines, lines[1:])):
        if not (line['joined'][1] and after['joined'][0] and after['page'] in (line['page'], line['page'] + 1)):
            continue
        text, next_text = line['text'], after['text']
        end = len(text.rstrip())
        lo = len(next_text) - len(next_text.lstrip())
        # The flags come from the first OCR text; the margin re-read may end or
        # start differently.
        tail, head = re.search(r'[ァ-ヴー]+$', text[:end]), re.match(r'[ァ-ヴー]+', next_text[lo:])
        if not tail or not head:
            continue
        start, head = tail.start(), lo + head.end()
        if VOICED & set(text[start:end] + next_text[lo:head]):
            out.append(((index, start, end), (index + 1, lo, head)))
    return out


def stitch(first, second, vertical):
    """Two crops of a word in reading order as one image, centred across the
    line and padded with white."""
    axis = 1 if vertical else 0  # the axis across the line
    size = max(first.shape[axis], second.shape[axis])

    def pad(crop):
        extra = size - crop.shape[axis]
        widths = [(0, 0)] * 3
        widths[axis] = (extra // 2, extra - extra // 2)
        return np.pad(crop, widths, constant_values=255)
    return np.concatenate([pad(first), pad(second)], axis=0 if vertical else 1)


def joined_margins(lines, joins, pdf, device, margin=0.3):
    """{(tail place, head place): voicing_margins of the whole word} from the
    tail crop and the head crop put together."""
    _, models = recognizers(device)
    document = pypdfium2.PdfDocument(str(pdf))
    images = {}

    def page_image(page):
        if page not in images:
            if len(images) > 2:  # joins come in page order
                images.clear()
            images[page] = np.array(document[page - 1].render(scale=300 / 72).to_pil().convert('RGB'))
        return images[page]
    margins = {}
    for tail, head in joins:
        first = word_crop(page_image(lines[tail[0]]['page']), lines[tail[0]], tail[1], tail[2], margin)
        second = word_crop(page_image(lines[head[0]]['page']), lines[head[0]], head[1], head[2], margin)
        if first.size and second.size:
            image = stitch(first, second, lines[tail[0]]['vertical'])
            margins[tail, head] = voicing_margins(models, image, line_word(lines, tail) + line_word(lines, head))
    document.close()
    return margins


def joined_fixes(lines, joins, margins, occurrences, decisions):
    """{place: (spelling, 'joined')} for the halves of words over a line break.
    A kana flips when its stitched image is STRONG for the other mark, or leans
    that way at all while the book backs the other spelling: the pair is
    decided for it (プロー|ヒリオ, -1.4: ブローヒリオ, though NDL reads プローヒリオ
    92 times), or it is a whole word elsewhere and the spelling read is not
    (プロンギッ|ド). A strong margin for the read keeps it against the book's
    words (メイプ|ル +10.8, メイブル once)."""
    fixes = {}
    for tail, head in joins:
        if (tail, head) not in margins:
            continue
        word = line_word(lines, tail) + line_word(lines, head)
        to = list(word)
        for k, m in margins[tail, head].items():
            other = word[:k] + word[k].translate(VOICING) + word[k + 1:]
            backed = (decisions.get(tuple(sorted((word, other)))) == other
                      or (occurrences.get(other) and not occurrences.get(word)))
            if m <= -STRONG or (m < 0 and backed):
                to[k] = word[k].translate(VOICING)
        to = ''.join(to)
        cut = tail[2] - tail[1]
        for place, half in ((tail, to[:cut]), (head, to[cut:])):
            index, start, end = place
            text = lines[index]['text']
            # The text layer finds a fix by its 4 characters around; skip one
            # that would match twice.
            if half != text[start:end] and text.count(text[max(0, start - 4):end + 4]) == 1:
                fixes[place] = (half, 'joined')
    return fixes


def load_human(path):
    """{(a, b): choice} from the page TSV (a, b, choice) or an older glossary TSV."""
    decisions = {}
    if not path or not path.exists():
        return decisions
    with path.open(newline='') as handle:
        rows = list(csv.DictReader(handle, delimiter='\t'))
    for row in rows:
        if 'choice' in row and row['a'].startswith('fix:'):
            decisions[('fix:', row['a'][4:])] = row['choice']  # keep / reject an automatic fix
            continue
        if 'choice' in row:
            decisions[tuple(sorted((row['a'], row['b'])))] = row['choice']
            continue
        for variant in filter(None, (row.get('variants') or '').split(' ')):
            decisions[tuple(sorted((row['term'], variant.split('(')[0])))] = row['term']
        for note in filter(None, (row.get('note') or '').split(',')):
            if note.startswith('keep:'):
                decisions[tuple(sorted(note[5:].split('/')))] = 'both'
    return decisions


def final_winners(decisions):
    # word -> the words it finally loses to. Chains of half-right choices
    # (バーセブトロン < パーセブトロン < パーセプトロン) end at a word that never
    # loses; a loop has no such word and gives an empty set.
    beaten = defaultdict(set)
    for k, c in decisions.items():
        if c != 'both':
            beaten[k[0] if c == k[1] else k[1]].add(c)

    def final(word, seen=()):
        if word not in beaten:
            return {word}
        if word in seen:
            return set()
        return set().union(*(final(w, seen + (word,)) for w in beaten[word]))
    return {word: final(word) for word in beaten}


def glossary_rows(decisions, sources, occurrences):
    winners = {}
    for key, choice in decisions.items():
        if choice == 'both':
            continue
        loser = key[0] if choice == key[1] else key[1]
        winners.setdefault(choice, []).append(f'{loser}({len(occurrences.get(loser, []))}):{sources[key]}')
    finals = final_winners(decisions)
    losers = set(finals)
    # A word that loses somewhere is not a term, even if it beat a worse reading.
    # Only loops clash.
    clash = sorted(w for w in set(winners) & losers if not finals[w])
    for w in set(winners) & losers:
        winners.pop(w)
    rows = {term: [term, len(occurrences.get(term, [])), ' '.join(v), 'yes', '']
            for term, v in winners.items() if len(term) >= 2}
    for key, choice in decisions.items():
        if choice != 'both':
            continue
        for word in key:
            if any(t != word and word in variants(t) for t in winners) and word not in rows:
                rows[word] = [word, len(occurrences.get(word, [])), '', 'yes', f'keep:{key[0]}/{key[1]}']
    return list(rows.values()), clash


def pick_examples(pair, info, occurrences, limit):
    chosen = [(index, start, end) for word in pair for index, start, end in occurrences.get(word, [])
              if (index, start) in info['yomi'] or (index, start) in info['stock']][:limit - 2]
    pools = [[o for o in occurrences.get(word, []) if o not in chosen] for word in pair]
    while len(chosen) < limit and any(pools):
        for pool in pools:
            if pool and len(chosen) < limit:
                # spread picks over the book
                chosen.append(pool.pop(len(pool) // 2 if len(pool) > 2 else 0))
    return sorted(chosen)


def crops(image, line, start, end):
    x0, y0, x1, y1 = line['box']
    size = max(len(line['text']), 1)
    if line['vertical']:
        per = (y1 - y0) / size
        word = (x0 - 8, y0 + start * per - per * 0.6, x1 + 8, y0 + end * per + per * 0.6)
        context = (x0 - 30, y0 + (start - 7) * per, x1 + 30, y0 + (end + 7) * per)
    else:
        per = (x1 - x0) / size
        word = (x0 + start * per - per * 0.6, y0 - 8, x0 + end * per + per * 0.6, y1 + 8)
        context = (x0 + (start - 7) * per, y0 - 30, x0 + (end + 7) * per, y1 + 30)
    clip = lambda r: tuple(int(v) for v in (max(0, r[0]), max(0, r[1]), min(image.width, r[2]),
                                            min(image.height, r[3])))
    zoom = image.crop(clip(word))
    zoom = zoom.resize((zoom.width * 3, zoom.height * 3))
    thumb = image.convert('RGB')
    ImageDraw.Draw(thumb).rectangle(clip(word), outline=(220, 0, 0), width=12)
    thumb.thumbnail((240, 340))
    return thumb, image.crop(clip(context)), zoom


PAGE = """<!doctype html>
<html lang="ja"><meta charset="utf-8"><title>{title}</title>
<style>
body{{font:15px sans-serif;margin:1.5em;color:#222;background:#fff}}
section{{border-top:2px solid #999;padding:.8em 0}}
h2{{font-size:1.25em;margin:.2em 0}} .opts label{{margin-right:1.2em;font-size:1.1em}}
.ex{{display:flex;flex-wrap:wrap;gap:14px;margin-top:.6em}}
figure{{margin:0;border:1px solid #ccc;padding:6px;display:flex;gap:6px;align-items:flex-start}}
figcaption{{font-size:13px;writing-mode:horizontal-tb;max-width:9em}}
.disagree{{border-color:#d33}} textarea{{width:100%;height:14em;font-family:monospace}}
#out{{position:sticky;bottom:0;background:#f4f4f4;padding:.6em;border-top:2px solid #999}}
.done h2{{color:#777}}
</style>
<p><a href="{toc}">← 目次</a></p>
<h1>{title}</h1>
<p>濁点・半濁点だけが違うカタカナ語の組。各組で原本画像と同じつづりを選ぶ。<b>赤枠</b>はYomiTokuが別のつづりで読んだ箇所。
「両方正しい」は別の語として両方を残す。「どちらも違う」は横の欄に正しい綴りを書く（その組の全箇所を直す）。画面下の「次の未確認」（キーは n、戻るは p）で、自動判定のない組を順に回れる。<b>自動</b>と書いた組は、語を切り出して読み直した結果で決めてある（選ばなければそのまま使う）。
人が選んだものだけが下のTSV（a、b、choice）にまとまるので、コピーして <code>{human}</code> に保存し、作り直す。
人の選択は常に自動判定より優先する。選択はこのブラウザにも一時保存される。</p>
<p>{summary}</p>
{sections}
<div id="out"><a href="{toc}">目次</a> <button id="prev">↑ 前の未確認（p）</button> <button id="next">次の未確認 ↓（n）</button> <label><input type="checkbox" id="advance" checked>選んだら次の未確認へ進む</label> <button id="savecmd">保存コマンドをコピー</button>（端末に貼って実行すると {human} に保存） <button id="copy">TSVだけコピー</button> <span id="status"></span>
<textarea id="tsv" readonly></textarea></div>
<script>
const PAIRS = {pairs};
const KEY = 'voicing-review:' + document.title;
let saved = {{}};
try {{ saved = JSON.parse(localStorage.getItem(KEY) || '{{}}'); }} catch (e) {{}}
function choice(i) {{
  const el = document.querySelector('input[name="p' + i + '"]:checked');
  return el ? el.value : 'undecided';
}}
function render() {{
  // Only explicit choices are stored and exported, keyed by the pair.
  const store = {{}};
  const lines = ['a\\tb\\tchoice'];
  const winners = new Set(), losers = new Set();
  PAIRS.forEach((p, i) => {{
    const v = choice(i);
    document.getElementById('s' + i).classList.toggle('done', v !== 'undecided' || !!p.auto);
    if (v === 'undecided') return;
    if (p.kind === 'fix') {{
      store['fix:' + p.id] = v;
      lines.push(['fix:' + p.id, '', v].join('\\t'));
      return;
    }}
    const typed = document.getElementById('c' + i).value.trim();
    if (v === 'custom' && !typed) return;
    store[p.a + '/' + p.b] = v === 'custom' ? 'custom:' + typed : v;
    const word = v === 'a' ? p.a : v === 'b' ? p.b : v === 'custom' ? typed : 'both';
    lines.push([p.a, p.b, word].join('\\t'));
    if (v === 'a' || v === 'b') {{ winners.add(word); losers.add(word === p.a ? p.b : p.a); }}
  }});
  try {{ localStorage.setItem(KEY, JSON.stringify(store)); }} catch (e) {{}}
  document.getElementById('tsv').value = lines.join('\\n') + '\\n';
  const clash = [...winners].filter(t => losers.has(t));
  document.getElementById('status').textContent = (lines.length - 1) + ' 組を人が選択（'
    + PAIRS.filter(p => p.auto).length + ' 組は自動判定あり、' + PAIRS.filter(p => p.kind !== 'fix').length + ' 組中）'
    + (clash.length ? '。矛盾（正しいと誤りの両方に選んだ語）: ' + clash.join('、') : '');
}}
PAIRS.forEach((p, i) => {{
  let v = saved[p.kind === 'fix' ? 'fix:' + p.id : p.a + '/' + p.b] || p.human;
  if (v && v.startsWith('custom:') && p.kind !== 'fix') {{ document.getElementById('c' + i).value = v.slice(7); v = 'custom'; }}
  if (v) {{ const el = document.querySelector('input[name="p' + i + '"][value="' + v + '"]'); if (el) el.checked = true; }}
}});
document.addEventListener('change', render);
document.addEventListener('input', render);
const COUNT = PAIRS.length;
const OPEN = i => choice(i) === 'undecided' && !PAIRS[i].auto;
function isOpen(i) {{ return OPEN(i); }}
function jump(from, dir) {{
  for (let i = from + dir; i >= 0 && i < COUNT; i += dir) {{
    if (isOpen(i)) {{ document.getElementById('s' + i).scrollIntoView({{behavior: 'smooth', block: 'start'}}); return; }}
  }}
  document.getElementById('status').textContent = dir > 0 ? 'この先に未確認はない' : 'この前に未確認はない';
}}
function current() {{
  let at = -1;
  for (let i = 0; i < COUNT; i++) {{
    if (document.getElementById('s' + i).getBoundingClientRect().top <= 12) at = i; else break;
  }}
  return at;
}}
document.getElementById('next').addEventListener('click', () => jump(current(), 1));
document.getElementById('prev').addEventListener('click', () => jump(Math.max(current(), 0), -1));
document.querySelectorAll('a.go').forEach(a => a.addEventListener('click', e => {{ e.preventDefault(); jump(Number(a.dataset.n), 1); }}));
document.addEventListener('keydown', e => {{
  if (e.target.tagName === 'INPUT' && e.target.type === 'text' || e.target.tagName === 'TEXTAREA') return;
  if (e.key === 'n') jump(current(), 1);
  if (e.key === 'p') jump(Math.max(current(), 0), -1);
}});
document.addEventListener('change', e => {{
  // After a choice, move on to the next item that still needs a look.
  const m = e.target.name && e.target.name.match(/^[hp](\\d+)$/);
  if (m && e.target.value !== 'undecided' && document.getElementById('advance').checked) setTimeout(() => jump(Number(m[1]), 1), 150);
}});

const SAVE_PATH = {save_path};
document.getElementById('savecmd').addEventListener('click', async () => {{
  // One click: a shell command with the TSV inside (base64, so tabs and
  // Japanese survive the terminal paste) that writes the file.
  const tsv = document.getElementById('tsv').value;
  const b64 = btoa(String.fromCharCode(...new TextEncoder().encode(tsv)));
  const cmd = "echo '" + b64 + "' | base64 -d > " + SAVE_PATH;
  try {{ await navigator.clipboard.writeText(cmd); }}
  catch (e) {{ const area = document.getElementById('tsv'); area.value = cmd; area.select(); document.execCommand('copy'); render(); }}
  document.getElementById('status').textContent += '（保存コマンドをコピーした。端末に貼って実行）';
}});
document.getElementById('copy').addEventListener('click', async () => {{
  const area = document.getElementById('tsv');
  try {{ await navigator.clipboard.writeText(area.value); }}
  catch (e) {{ area.select(); document.execCommand('copy'); }}
  document.getElementById('status').textContent += '（コピーした）';
}});
render();
</script>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('pdf', type=Path, help='PDF that was given to ocr.py (same pixel coordinates)')
    parser.add_argument('ocr_dir', type=Path)
    parser.add_argument('output', type=Path, help='directory for index.html and images')
    parser.add_argument('--ocr-stem', required=True)
    parser.add_argument('--recognized', type=Path, help='TSV from bin/margin-recognize.py')
    parser.add_argument('--column', default='margin30')
    parser.add_argument('--min-height', type=int, default=400)
    parser.add_argument('--yomitoku-dir', type=Path, help='yomitoku -f json output for the same PDF')
    parser.add_argument('--stockmark-dir', type=Path, help='bin/stockmark-read.py output for the same PDF')
    parser.add_argument('--min-length', type=int, default=3,
                        help='shortest word for pairs found only inside the NDL text')
    parser.add_argument('--examples', type=int, default=6)
    parser.add_argument('--title', default='濁点・半濁点のレビュー')
    parser.add_argument('--auto-crop', action='store_true', help='decide safe pairs from word-crop re-reads')
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cpu')
    parser.add_argument('--llm-url', help='chat completions URL; with --auto-crop, pairs no place decides by image '
                                          'are asked place by place (e.g. http://127.0.0.1:8080/v1/chat/completions)')
    parser.add_argument('--llm-model', default='dahara1/gemma-4-12B-it-qat-UD-japanese-imatrix:Q4_K_XL')
    parser.add_argument('--llm-history', type=Path, help='TSV of LLM answers to read and append to')
    parser.add_argument('--human', type=Path, help='pair choices saved from the page (a, b, choice)')
    parser.add_argument('--glossary-out', type=Path, help='glossary TSV for --glossary --fix-variants')
    parser.add_argument('--machine-out', type=Path,
                        help='directory for voicing-glossary.tsv and voicing-corrections.tsv made without '
                             'any human choice (machine processing only, for scoring)')
    parser.add_argument('--corrections-out', type=Path,
                        help='per-place corrections (crop and YomiToku agree; "both wrong" choices) '
                             'for rebuild-text-layer.py --word-corrections')
    parser.add_argument('--skip-pages', help="pages left out of the review, e.g. '312-322'")
    parser.add_argument('--skip-catalog', action='store_true',
                        help="also leave out back-matter catalog pages (text_layer_utils.catalog_pages)")
    args = parser.parse_args()

    skip = parse_pages(args.skip_pages) | (catalog_pages(args.ocr_dir, args.ocr_stem) if args.skip_catalog else set())
    lines = [line for line in load_lines(args) if line['page'] not in skip]
    if skip:
        print(f'pages left out: {",".join(map(str, sorted(skip)))}')
    yomitoku = load_yomitoku(args.yomitoku_dir) if args.yomitoku_dir else {}
    stockmark = load_stockmark(args.stockmark_dir) if args.stockmark_dir else {}
    occurrences, pairs = find_pairs(lines, yomitoku, args.min_length, stockmark)
    human = load_human(args.human)
    fix_verdicts = {k[1]: human.pop(k) for k in [k for k in human if k[0] == 'fix:']}
    # Candidates only change with the code (e.g. words split over a line break
    # stopped being pairs); report choices for pairs that are gone and skip them.
    unknown = [k for k in human if k not in pairs]
    for key in unknown:
        print(f'warning: human choice for a pair that is no longer a candidate: {"/".join(key)} -> {human.pop(key)}')
    auto, notes, fixes, both_fixes, auto_source = {}, {}, {}, {}, {}
    hira_fixes = {}
    joins, join_margins = [], {}
    def fix_id(place, to):
        index, start, end = place
        line = lines[index]
        text = line['text']
        return f'{line["page"]}:{line["line_id"]}:{text[max(0, start - 4):start]}[{text[start:end]}→{to}]{text[end:end + 4]}'

    def fix_word(place, to):
        # Fixes of the same word go together (プローヒリオ→ブローヒリオ, 73 places).
        index, start, end = place
        return f'{lines[index]["text"][start:end]}→{to}'

    def choose(human, fix_verdicts):
        """Decisions, glossary sources and per-place fixes from the automatic
        judgements and the person's choices (empty for machine processing only)."""
        custom = {k: c for k, c in human.items() if c != 'both' and c not in k}
        decisions = {k: c for k, c in auto.items() if c}
        sources = {k: auto_source[k] for k in decisions}
        decisions.update({k: c for k, c in human.items() if k not in custom})
        sources.update({k: 'human' for k in human if k not in custom})
        for key in custom:
            decisions.pop(key, None)
        settled = {place for key in list(decisions) + list(custom) for word in key
                   for place in occurrences.get(word, [])}
        agreed, fixes = {}, {}
        if args.auto_crop:
            agreed = {place: (to, 'auto-agree')
                      for place, to in agreed_fixes(occurrences, readings, yomitoku, lines, settled,
                                                    stockmark).items()}
            # The same goes for a hiragana fix within four characters of another fix.
            taken = defaultdict(list)
            for index, start, end in agreed:
                taken[index].append((start, end))
            agreed.update({place: fix for place, fix in hira_fixes.items()
                           if all(place[1] >= e + 4 or place[2] + 4 <= s for s, e in taken[place[0]])})
            for key, places in both_fixes.items():
                if decisions.get(key) == 'both':  # a person's "both" too
                    agreed.update(places)
            agreed.update(joined_fixes(lines, joins, join_margins, occurrences, decisions))
            fixes = {place: (to, source) for place, (to, source) in agreed.items()
                     if 'reject' not in (fix_verdicts.get(fix_id(place, to)), fix_verdicts.get(fix_word(place, to)))}
        for key, to in custom.items():
            for word in key:
                for place in occurrences.get(word, []):
                    fixes[place] = (to, 'human')
        # The text layer fixes readings one kana away from a term; a reading that
        # reaches its term only through a chain (バーセブトロン -> パーセプトロン) is
        # fixed here at each place.
        for word, final in final_winners(decisions).items():
            if len(final) == 1 and (to := next(iter(final))) not in variants(word) and len(word) == len(to):
                for place in occurrences.get(word, []):
                    fixes.setdefault(place, (to, 'chain'))
        return decisions, sources, custom, agreed, fixes

    def write_corrections(path, fixes):
        with path.open('w', newline='') as handle:
            writer = csv.writer(handle, delimiter='\t', lineterminator='\n')
            writer.writerow(['id', 'page', 'line_id', 'left', 'from', 'to', 'right', 'source'])
            for (index, start, end), (to, source) in sorted(fixes.items()):
                line = lines[index]
                text = line['text']
                left, right = text[max(0, start - 4):start], text[end:end + 4]
                writer.writerow([fix_id((index, start, end), to),
                                 line['page'], line['line_id'], left, text[start:end], to, right, source])

    def write_glossary(path, decisions, sources):
        rows, clash = glossary_rows(decisions, sources, occurrences)
        if clash:
            raise SystemExit(f'a word is both chosen and rejected: {clash}')
        with path.open('w', newline='') as handle:
            writer = csv.writer(handle, delimiter='\t', lineterminator='\n')
            writer.writerow(['term', 'occurrences', 'variants', 'verified', 'note'])
            writer.writerows(rows)

    readings = None
    if args.auto_crop:
        # Every katakana word with dakuten/handakuten is re-read from a full-size
        # crop: the line-wide read shrinks the marks away.
        places = {place for word in occurrences for place in occurrences[word]}
        readings, margins = crop_readings(lines, places, args.pdf, args.device)
        for key in pairs:
            auto[key], notes[key] = margin_decide(key, occurrences, margins)
            auto_source[key] = 'auto'
        llm = LlmVoicing(args.llm_url, args.llm_model, args.llm_history) if args.llm_url else None
        if llm:
            for key in pairs:
                if auto[key] is None:
                    auto[key], note = llm_decide(key, occurrences, margins, lines, llm)
                    notes[key] += '。' + note
                    auto_source[key] = 'llm'
        # Pairs that are both words, by the automatic decision or a person's
        # choice, are fixed place by place.
        for key in pairs:
            if auto[key] == 'both' or human.get(key) == 'both':
                both_fixes[key] = place_fixes(key, occurrences, margins, lines, llm)
        # Words over a line break are not candidates; the two crops put together
        # are scored as one word instead.
        joins = joined_words(lines)
        join_margins = joined_margins(lines, joins, args.pdf, args.device)
        if stockmark:
            hira_places = stockmark_places(lines, stockmark)
            hira_fixes, hira_notes = stockmark_fixes(lines, hira_places, args.pdf, args.device, llm)
            print(f'Stockmark hiragana: {len(hira_places)} places read with the other mark, '
                  f'{len(hira_fixes)} words fixed ({Counter(s for _, s in hira_fixes.values())}), '
                  f'{len(hira_notes)} undecided')
            for note in hira_notes:
                print(f'stockmark undecided: {note}')
        if llm:
            print(f'LLM: {sum(1 for k in pairs if auto_source[k] == "llm")} pairs without a strong place, '
                  f'{sum(1 for k in pairs if auto_source[k] == "llm" and auto[k])} decided; {llm.asked} questions asked now')
    decisions, sources, custom, agreed, fixes = choose(human, fix_verdicts)
    proposed = {fix_id(p, to) for p, (to, _) in agreed.items()} | {fix_word(p, to) for p, (to, _) in agreed.items()}
    for gone in set(fix_verdicts) - proposed:
        print(f'warning: human verdict for an automatic fix that is no longer proposed: {gone}')
    if args.corrections_out:
        write_corrections(args.corrections_out, fixes)
    sources_count = Counter(source for _, source in fixes.values())
    print(f'corrections: {sources_count["auto-agree"]} where crop and YomiToku agree, '
          f'{sources_count["auto-margin"]} at strong places of pairs that are both words, '
          f'{sources_count["llm"]} by the LLM in pairs that are both words, '
          f'{sources_count["joined"]} in words over a line break, '
          f'{sources_count["stockmark-margin"] + sources_count["stockmark-twin"] + sources_count["stockmark-llm"]} hiragana words read otherwise by Stockmark-OCR, '
          f'{sources_count["human"]} from "both wrong" choices, {sources_count["chain"]} through chains of choices')
    if args.glossary_out:
        write_glossary(args.glossary_out, decisions, sources)
    if args.machine_out:
        # The same outputs without any human choice, to measure machine processing alone.
        args.machine_out.mkdir(parents=True, exist_ok=True)
        m_decisions, m_sources, _, _, m_fixes = choose({}, {})
        write_corrections(args.machine_out / 'voicing-corrections.tsv', m_fixes)
        write_glossary(args.machine_out / 'voicing-glossary.tsv', m_decisions, m_sources)
    order = sorted(pairs, key=lambda k: (-len(pairs[k]['yomi']) - len(pairs[k]['stock']),
                                         -sum(len(occurrences.get(w, [])) for w in k), k))
    examples = {key: pick_examples(key, pairs[key], occurrences, args.examples) for key in order}
    # Automatic fixes are shown after the pairs, one item per word, to keep or reject.
    fix_groups, fix_sources = defaultdict(list), defaultdict(set)
    for place, (to, _) in sorted(agreed.items()):
        fix_groups[fix_word(place, to)].append(place)
        fix_sources[fix_word(place, to)].add(agreed[place][1])
    fix_items = sorted(fix_groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    for word_key, places in fix_items:
        spread = places if len(places) <= args.examples else [places[i * len(places) // args.examples]
                                                               for i in range(args.examples)]
        examples[('fix:', word_key)] = spread
    order_all = order + [('fix:', word_key) for word_key, _ in fix_items]

    images = args.output / 'img'
    images.mkdir(parents=True, exist_ok=True)
    by_page = defaultdict(list)
    for n, key in enumerate(order_all):
        for k, (index, start, end) in enumerate(examples[key]):
            by_page[lines[index]['page']].append((n, k, index, start, end))
    document = pypdfium2.PdfDocument(str(args.pdf))
    for page, items in sorted(by_page.items()):
        image = document[page - 1].render(scale=300 / 72).to_pil().convert('L')
        for n, k, index, start, end in items:
            for kind, picture in zip(('thumb', 'line', 'zoom'), crops(image, lines[index], start, end)):
                picture.save(images / f'{n}-{k}-{kind}.jpg', quality=85)
    document.close()

    # Section ids follow the page order: pairs first, then the automatic fixes.
    sections, data, fix_data = [], [], []
    for n, (word_key, places) in enumerate(fix_items, len(order)):
        word, to = word_key.split('→')
        verdict = fix_verdicts.get(word_key, '')
        fix_data.append({'kind': 'fix', 'id': word_key, 'a': word, 'b': to, 'auto': '', 'human': verdict})
        options = ''.join(f'<label><input type="radio" name="p{n}" value="{value}">{label}</label>'
                          for value, label in (('keep', f'直す（{html.escape(to)}）'),
                                               ('reject', f'直さない（{html.escape(word)}のまま）'),
                                               ('undecided', '未確認（直したまま）')))
        figures = ''.join(
            f'<figure><img src="img/{n}-{k}-thumb.jpg"><img src="img/{n}-{k}-line.jpg">'
            f'<img src="img/{n}-{k}-zoom.jpg"><figcaption>{lines[index]["page"]}ページ</figcaption></figure>'
            for k, (index, _, _) in enumerate(examples[('fix:', word_key)]))
        pages = sorted({lines[index]['page'] for index, _, _ in places})
        sections.append(
            f'<section id="s{n}" class="fix"><h2>#{n + 1} 自動修正 {html.escape(word)} → {html.escape(to)}'
            f'（{len(places)}か所）{"【LLM】" if fix_sources[word_key] & {"llm", "stockmark-llm"} else ""}'
            f'{"【Stockmark】" if fix_sources[word_key] & {"stockmark-margin", "stockmark-twin", "stockmark-llm"} else ""}</h2><p>'
            + ('Stockmark-OCRが別の濁点・半濁点に読んだひらがな。前後2字ごと切り出した画像の差が'
               'はっきりしているか、LLMが前後の文からその綴りを選んだので直した。'
               if fix_sources[word_key] <= {'stockmark-margin', 'stockmark-twin', 'stockmark-llm'} else
               '両方の語が本に出る組で、LLMが前後の文からNDLと違う綴りを選んだので直した。'
               if fix_sources[word_key] == {'llm'} else
               '行（ページ）をまたぐ語の片割れ。前後の行の切り出しをつないで読み直し、画像の差がはっきりしているか、'
               '組の判定か本の中に1語として出る綴りの向きに傾いたので直した。'
               if fix_sources[word_key] == {'joined'} else
               '語を切り出して読み直した結果が、NDLと違う綴りを示したので直した'
               '（YomiTokuも同じ綴りを読んだか、両方の語が本に出る組で画像の差がはっきりしている）。')
            + f'原本と違えば「直さない」を選ぶ（{len(places)}か所すべてに当たる）。ページ: '
            f'{html.escape(", ".join(map(str, pages[:20])))}{" ほか" if len(pages) > 20 else ""}</p>'
            f'<div class="opts">{options} <a href="#" class="go" data-n="{n}">次の未確認へ ↓</a></div>'
            f'<div class="ex">{figures}</div></section>')
    fix_count = len(sections)
    sections_pairs = []
    for n, key in enumerate(order):
        a, b = key
        ca, cb = len(occurrences.get(a, [])), len(occurrences.get(b, []))
        choice = human.get(key)
        data.append({'a': a, 'b': b, 'ca': ca, 'cb': cb, 'auto': auto.get(key) or '',
                     'human': {a: 'a', b: 'b', 'both': 'both'}.get(choice, f'custom:{choice}' if choice else '')})
        fixed_to = sorted({fixes[place][0] for w in key for place in occurrences.get(w, []) if place in fixes})
        figures = []
        for k, (index, start, end) in enumerate(examples[key]):
            line = lines[index]
            word = line['text'][start:end]
            other = pairs[key]['yomi'].get((index, start))
            theirs = pairs[key]['stock'].get((index, start))
            caption = (f'{line["page"]}ページ<br>NDL: {html.escape(word)}'
                       + (f'<br>YomiToku: {html.escape(other)}' if other else '')
                       + (f'<br>Stockmark: {html.escape(theirs)}' if theirs else ''))
            figures.append(f'<figure class="{"disagree" if other or theirs else ""}">'
                           f'<img src="img/{n}-{k}-thumb.jpg"><img src="img/{n}-{k}-line.jpg">'
                           f'<img src="img/{n}-{k}-zoom.jpg"><figcaption>{caption}</figcaption></figure>')
        decided = auto.get(key)
        rest = (f'自動判定に任せる（{"両方正しい" if decided == "both" else html.escape(decided)}）'
                if decided else '保留（自動判定なし）')
        options = ''.join(f'<label><input type="radio" name="p{n}" value="{value}">{label}</label>'
                          for value, label in (('a', html.escape(a)), ('b', html.escape(b)),
                                               ('both', '両方正しい'), ('custom', 'どちらも違う:'),
                                               ('undecided', rest)))
        options += f'<input id="c{n}" size="10" placeholder="正しい綴り"> '
        if fixed_to:
            rest_note = f'画像の読み直しかLLMで違う綴りに決まった箇所は {html.escape("・".join(fixed_to))} に直す。'
        else:
            rest_note = ''
        sections_pairs.append(f'<section id="s{n}"><h2>#{n + 1} {html.escape(a)}（{ca}）／{html.escape(b)}（{cb}）'
                        f'{("【LLM】" if auto_source.get(key) == "llm" else "【自動】") if decided else ""}</h2><p>YomiTokuと割れた箇所: {len(pairs[key]["yomi"])}、Stockmarkと割れた箇所: {len(pairs[key]["stock"])}。{html.escape(notes.get(key, ""))}{rest_note}</p>'
                        f'<div class="opts">{options} <a href="#" class="go" data-n="{n}">次の未確認へ ↓</a></div>'
                        f'<div class="ex">{"".join(figures)}</div></section>')
    data.extend(fix_data)
    auto_count = sum(1 for k in order if auto.get(k))
    llm_count = sum(1 for k in order if auto.get(k) and auto_source.get(k) == 'llm')
    summary = (f'{len(order)}組。うちYomiTokuと割れた組 {sum(bool(pairs[k]["yomi"]) for k in order)}、'
               f'Stockmarkと割れた組 {sum(bool(pairs[k]["stock"]) for k in order)}。'
               f'自動判定 {auto_count}組（うちLLM {llm_count}組、両方 {sum(1 for k in order if auto.get(k) == "both")}組）、人の選択 {len(human)}組、どちらもない {sum(1 for k in order if not auto.get(k) and k not in human)}組。'
               f'自動修正 {sum(len(p) for _, p in fix_items)}か所・{fix_count}語（最後に並ぶ）。本文の行 {len(lines)}、YomiTokuのページ {len(yomitoku)}、Stockmarkのページ {len(stockmark)}。')
    toc = html.escape(os.path.relpath(Path(__file__).resolve().parents[1] / 'artifacts.html', args.output.resolve()), quote=True)
    (args.output / 'index.html').write_text(PAGE.format(
        title=html.escape(args.title), toc=toc, summary=summary, sections='\n'.join(sections_pairs + sections),
        human=html.escape(str(args.human.resolve() if args.human else '人の選択TSV')),
        save_path=json.dumps(shlex.quote(str(args.human.resolve() if args.human else 'human.tsv'))), pairs=json.dumps(data, ensure_ascii=False)), encoding='utf-8')
    print(summary)
    print(f'{len(order)} pairs, {sum(len(v) for v in examples.values())} examples: {args.output / "index.html"}')


if __name__ == '__main__':
    main()
