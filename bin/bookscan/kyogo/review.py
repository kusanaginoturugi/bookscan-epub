"""Write the review page: the line on the page image beside the input and the OCR reading."""
import html
import json
import shlex

import pypdfium2
from PIL import ImageDraw

from ..review.common import ReviewPage, template, toc_link
from .align import bare

FONT = 22
AROUND = 10     # characters shown before and after the place in question
COLUMN = 21     # characters in one column, for the image and the text alike
PAD = 0.3       # of a character, above and below each piece of the image
CONTEXT = 130   # characters of the text shown on either side when the reader asks for more
WIDE = 6        # printed lines shown on either side of the page image then
RED = (217, 48, 37)
HUMAN = ('id', 'start', 'end', 'before', 'after', 'choice')
NAMES = {'text': '字の違い', 'shape': '濁点・小書き・似た字', 'lost': '対応不明', 'form': '新字と旧字',
         'mark': '句読点・記号', 'split': '一致（OCR の途中で割れた）', 'context': '一致（形の似た字）', 'sample': '一致（抜き取り）',
         'backed': 'たぶん OCR の誤読'}


def item_id(item):
    return f'{item.kind}:{item.start}-{item.end}'


def _window(item, alignment):
    """[(page, line, first, last + 1, marked positions)]: the part of each printed line to show."""
    spots = {}
    for page, line, k in item.refs:
        spots.setdefault((page, line), []).append(k)
    out = []
    for (page, line), at in list(spots.items())[:4]:
        length = len(bare(alignment.lines[page, line]['final']))
        if item.kind == 'sample':
            out.append((page, line, 0, length, []))
        else:
            out.append((page, line, max(0, min(at) - AROUND), min(length, max(at) + 1 + AROUND), at))
    return out


def _images(item, alignment, pages, folder, n):
    """Cut the printed lines into pieces of at most COLUMN characters, each as tall as
    the same characters set beside them; and the lines around when one side has nothing."""
    pieces = []
    for page, line, lo, hi, at in _window(item, alignment):
        row = alignment.lines[page, line]
        x0, y0, x1, y1 = (float(v) for v in row['box'].split(','))
        per = (y1 - y0) / max(len(bare(row['final'])), 1)
        image = pages(page)
        for a in range(lo, hi, COLUMN):
            b = min(a + COLUMN, hi)
            top, bottom = int(max(0, y0 + (a - PAD) * per)), int(min(image.height, y0 + (b + PAD) * per))
            crop = image.crop((int(max(0, x0 - 14)), top, int(min(image.width, x1 + 10)), bottom)).convert('RGB')
            here = [k for k in at if a <= k < b]
            if here:
                ImageDraw.Draw(crop).rectangle((0, y0 + min(here) * per - top, 5, y0 + (max(here) + 1) * per - top), fill=RED)
            scale = FONT / per
            pieces.append((crop.resize((max(1, int(crop.width * scale)), max(1, int(crop.height * scale)))), page, line))
    around = None
    if not item.input or not item.ocr:
        page, line, at = item.refs[0]
        row = alignment.lines[page, line]
        x0, y0, x1, y1 = (float(v) for v in row['box'].split(','))
        per, wide = (y1 - y0) / max(len(bare(row['final'])), 1), x1 - x0
        image = pages(page)
        ys = [float(v) for (p, _), r in alignment.lines.items() if p == page for v in r['box'].split(',')[1::2]]
        left, top = int(max(0, x0 - 4.5 * wide)), int(max(0, min(ys) - 2 * per))
        around = image.crop((left, top, int(min(image.width, x1 + 2.5 * wide)),
                             int(min(image.height, max(ys) + 2 * per)))).convert('RGB')
        ImageDraw.Draw(around).rectangle((x0 - left - 12, y0 + at * per - top, x0 - left - 6,
                                          y0 + (at + 1) * per - top), fill=RED)
        scale = 640 / around.height
        around = around.resize((max(1, int(around.width * scale)), 640))
    out = []
    for m, (crop, page, line) in enumerate(pieces):
        crop.save(folder / f'{n}-{m}.jpg', quality=88)
        out.append((f'{n}-{m}.jpg', crop.height, page, line))
    if around:
        around.save(folder / f'{n}-around.jpg', quality=85)
    return out, f'{n}-around.jpg' if around else None


def _wide(item, alignment, pages, folder, n):
    """The page around the place, large enough to read whole sentences."""
    page, line, _ = item.refs[0]
    boxes = {k: [float(v) for v in r['box'].split(',')] for k, r in alignment.lines.items() if k[0] == page}
    row = alignment.lines[page, line]
    x0, y0, x1, y1 = boxes[page, line]
    per, image = (y1 - y0) / max(len(bare(row['final'])), 1), pages(page)
    pitch = 1.7 * per
    left, right = int(max(0, x0 - WIDE * pitch)), int(min(image.width, x1 + WIDE * pitch))
    top = int(max(0, min(b[1] for b in boxes.values()) - 2 * per))
    crop = image.crop((left, top, right, int(min(image.height, max(b[3] for b in boxes.values()) + 2 * per)))).convert('RGB')
    draw = ImageDraw.Draw(crop)
    for p, l, at in item.refs:
        if p != page or item.kind == 'sample':
            continue
        a0, b0, _, b1 = boxes[p, l]
        size = (b1 - b0) / max(len(bare(alignment.lines[p, l]['final'])), 1)
        draw.rectangle((a0 - left - 9, b0 + at * size - top, a0 - left - 3, b0 + (at + 1) * size - top), fill=RED)
    scale = 860 / crop.height
    crop.resize((max(1, int(crop.width * scale)), 860)).save(folder / f'{n}-wide.jpg', quality=85)


def _passage(source, a, b):
    """source.plain[a:b] with the line breaks of the text, as HTML."""
    out = []
    for i in range(max(a, 0), min(b, len(source.plain))):
        if i > max(a, 0) and '\n' in source.text[source.spans[i - 1][1]:source.spans[i][0]]:
            out.append('<br>')
        out.append(html.escape(source.plain[i]))
    return ''.join(out)


def _own_line(source, item):
    """Whether the input has these characters on a line of their own, such as a ○ between scenes."""
    if not item.input:
        return False
    a, b = source.spans[item.start][0], source.spans[item.end - 1][1]
    line = source.text[source.text.rfind('\n', 0, a) + 1:(source.text + '\n').index('\n', b)]
    return line.strip() == item.input


def write(output, title, human, pdf, source, alignment, items, saved=(), again=()):
    """saved: rows of an earlier kyogo-human.tsv, shown as answered where place and input are the same.
    again: starts of places to put before the person once more, with those on hold or unanswered."""
    plain, folder = source.plain, output / 'img'
    folder.mkdir(parents=True, exist_ok=True)
    for stale in folder.glob('*-*.jpg'):
        stale.unlink()
    document = pypdfium2.PdfDocument(str(pdf))
    cache = {}

    def pages(page):
        if page not in cache:
            cache.clear()
            cache[page] = document[page - 1].render(scale=300 / 72).to_pil().convert('L')
        return cache[page]

    drawn = {}
    for n, item in sorted(enumerate(items), key=lambda p: p[1].refs[0]):   # one render per page
        drawn[n] = _images(item, alignment, pages, folder, n)
        _wide(item, alignment, pages, folder, n)
    document.close()

    earlier = {(r['start'], r['end'], r['before']): r for r in saved}
    data, sections, heading = [], [], None
    for n, item in enumerate(items):
        if item.kind != heading:
            heading = item.kind
            count = sum(i.kind == heading for i in items)
            sections.append(f'<h2>{NAMES[heading]}（{count}）</h2>')
        window = _window(item, alignment)
        pieces, around = drawn[n]
        # The same characters before and after as on the image, so the columns run in step.
        lead = min(window[0][4]) - window[0][2] if window[0][4] else 0
        trail = window[-1][3] - max(window[-1][4]) - 1 if window[-1][4] else 0
        if not item.ocr and item.kind != 'sample':   # the marks are on the neighbours of the empty place
            lead, trail = lead + 1, trail + (len(item.refs) > 1)
        before = html.escape(plain[max(0, item.start - lead):item.start])
        after = html.escape(plain[item.end:item.end + trail])
        height = max(h for _, h, _, _ in pieces)

        def reading(text, cls):
            shown = html.escape(text) or '<b class="none">なし</b>'
            return (f'<span class="v" style="height:{height}px;padding-top:{PAD * FONT:.0f}px">'
                    f'{before}<span class="{cls}">{shown}</span>{after}</span>')
        agree = item.kind in ('split', 'context', 'sample')
        images = '<div class="lines">' + ''.join(
            f'<img src="img/{name}" alt="原本 {page}ページ 行{line}">' for name, _, page, line in pieces) + '</div>'
        if around:
            images += f'<figure><img src="img/{around}" alt="周りの紙面"><figcaption>周りの紙面</figcaption></figure>'
        old = earlier.get((str(item.start), str(item.end), item.input))
        other = ('' if agree else
                 f'<button class="cand" data-n="{n}" data-c="ocr"><small>OCR</small>{reading(item.ocr, "diff")}</button>')
        note = f'<br>{html.escape(item.note)}' if item.note else ''
        if not item.input:
            note += '<br><b>入力にない字</b>を OCR が読んだ。底本にあれば OCR を、なければ入力を選ぶ'
        elif not item.ocr:
            note += '<br>入力にある字を <b>OCR が読めなかった</b>。底本にあれば入力を、なければ OCR を選ぶ'
        if _own_line(source, item):
            note += '<br>入力では<b>独立した行</b>（ここでは空行と字下げを省いて表示）'
        if item.kind == 'split':
            note += f'：{html.escape(item.ocr)}'
        sections.append(
            f'<section id="s{n}"><div class="head"><b>#{n + 1}</b><br>{item.refs[0][0]}ページ<br>行{item.refs[0][1]}{note}'
            f'<br><span class="state" id="st{n}"></span></div>{images}'
            f'<button class="cand" data-n="{n}" data-c="keep"><small>入力</small>{reading(item.input, "chg")}</button>{other}'
            f'<div class="more"><button class="write" data-n="{n}">どれも違う（書く）</button>'
            f'<input class="custom" id="c{n}" value="{html.escape(item.input, quote=True)}" hidden>'
            f'<button class="hold" data-n="{n}">保留</button></div>'
            f'<details><summary>前後を見る</summary><div class="wide">'
            f'<figure><img loading="lazy" src="img/{n}-wide.jpg" alt="前後の紙面"><figcaption>底本</figcaption></figure>'
            f'<figure><div class="passage">{_passage(source, item.start - CONTEXT, item.start)}'
            f'<mark>{_passage(source, item.start, item.end) or "＿"}</mark>'
            f'{_passage(source, item.end, item.end + CONTEXT)}</div><figcaption>入力</figcaption></figure>'
            f'</div></details></section>')
        data.append({'id': item_id(item), 'input': item.input, 'ocr': item.ocr,
                     'at': [[item.start, item.end], *item.same],
                     'again': item.start in again,
                     'saved': old and {'choice': old['choice'], 'text': old['after']}})
    # The texts are other people's: keep "</script>" in them from ending the script.
    blob = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')
    page = template('kyogo')
    for key, value in {'title': html.escape(title), 'toc': toc_link(output), 'font': str(FONT), 'count': str(len(items)),
                       'human': html.escape(str(human)), 'save_path': json.dumps(shlex.quote(str(human))),
                       'items': blob, 'sections': '\n'.join(sections)}.items():
        page = page.replace('{{' + key + '}}', value)
    (output / 'index.html').write_text(page, encoding='utf-8')
    return ReviewPage(page, f'{len(items)} places')
