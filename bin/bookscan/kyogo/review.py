"""Write the review page: the line on the page image beside the input and the OCR reading."""
import html
import json
import shlex

import pypdfium2
from PIL import ImageDraw

from ..review.common import ReviewPage, template, toc_link
from .align import bare

FONT = 22
AROUND = 12     # characters shown before and after the place in question
HUMAN = ('id', 'start', 'end', 'before', 'after', 'choice')
NAMES = {'text': '字の違い', 'shape': '濁点・小書き・似た字', 'lost': '対応不明', 'form': '新字と旧字',
         'mark': '句読点・記号', 'split': '一致（OCR の途中で割れた）', 'context': '一致（形の似た字）', 'sample': '一致（抜き取り）',
         'backed': 'たぶん OCR の誤読'}


def item_id(item):
    return f'{item.kind}:{item.start}-{item.end}'


def _images(item, alignment, pages, folder, n):
    """Cut the line around the characters, with a mark beside them; one image per line."""
    spots = {}
    for page, line, k in item.refs:
        spots.setdefault((page, line), []).append(k)
    names = []
    for m, ((page, line), at) in enumerate(list(spots.items())[:4]):
        row = alignment.lines[page, line]
        x0, y0, x1, y1 = (float(v) for v in row['box'].split(','))
        length = max(len(bare(row['final'])), 1)
        per = (y1 - y0) / length
        image = pages(page)
        top = max(0, y0 + (min(at) - AROUND) * per)
        bottom = min(image.height, y0 + (max(at) + 1 + AROUND) * per)
        left, right = max(0, x0 - 14), min(image.width, x1 + 10)
        crop = image.crop((int(left), int(max(top, y0 - per)), int(right), int(min(bottom, y1 + per)))).convert('RGB')
        offset = int(max(top, y0 - per))
        draw = ImageDraw.Draw(crop)
        draw.rectangle((0, y0 + min(at) * per - offset, 5, y0 + (max(at) + 1) * per - offset), fill=(217, 48, 37))
        scale = FONT / per
        name = f'{n}-{m}.jpg'
        crop.resize((max(1, int(crop.width * scale)), max(1, int(crop.height * scale)))).save(folder / name, quality=88)
        names.append((name, page, line))
    return names


def write(output, title, human, pdf, plain, alignment, items):
    folder = output / 'img'
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob('*-*.jpg'):
        old.unlink()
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
    document.close()

    data, sections, heading = [], [], None
    for n, item in enumerate(items):
        if item.kind != heading:
            heading = item.kind
            count = sum(i.kind == heading for i in items)
            sections.append(f'<h2>{NAMES[heading]}（{count}）</h2>')
        before = html.escape(plain[max(0, item.start - AROUND):item.start])
        after = html.escape(plain[item.end:item.end + AROUND])

        def reading(text, cls):
            return f'<span class="v">{before}<span class="{cls}">{html.escape(text) or "＿"}</span>{after}</span>'
        agree = item.kind in ('split', 'context', 'sample')
        images = ''.join(f'<img class="line" src="img/{name}" alt="原本 {page}ページ 行{line}">' for name, page, line in drawn[n])
        other = ('' if agree else
                 f'<button class="cand" data-n="{n}" data-c="ocr"><small>OCR</small>{reading(item.ocr, "diff")}</button>')
        note = f'<br>{html.escape(item.note)}' if item.note else ''
        if item.kind == 'split':
            note += f'：{html.escape(item.ocr)}'
        sections.append(
            f'<section id="s{n}"><div class="head"><b>#{n + 1}</b><br>{item.refs[0][0]}ページ<br>行{item.refs[0][1]}{note}'
            f'<br><span class="state" id="st{n}"></span></div>{images}'
            f'<button class="cand" data-n="{n}" data-c="keep"><small>入力</small>{reading(item.input, "chg")}</button>{other}'
            f'<div class="more"><button class="write" data-n="{n}">どれも違う（書く）</button>'
            f'<input class="custom" id="c{n}" value="{html.escape(item.input, quote=True)}" hidden>'
            f'<button class="hold" data-n="{n}">保留</button></div></section>')
        data.append({'id': item_id(item), 'input': item.input, 'ocr': item.ocr,
                     'at': [[item.start, item.end], *item.same]})
    # The texts are other people's: keep "</script>" in them from ending the script.
    blob = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')
    page = template('kyogo')
    for key, value in {'title': html.escape(title), 'toc': toc_link(output), 'font': str(FONT), 'count': str(len(items)),
                       'human': html.escape(str(human)), 'save_path': json.dumps(shlex.quote(str(human))),
                       'items': blob, 'sections': '\n'.join(sections)}.items():
        page = page.replace('{{' + key + '}}', value)
    (output / 'index.html').write_text(page, encoding='utf-8')
    return ReviewPage(page, f'{len(items)} places')
