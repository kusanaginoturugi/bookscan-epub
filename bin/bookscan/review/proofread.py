"""Render proofread review HTML from decided data; no PDF, OCR or network access."""
import html
import json
import shlex

from .common import ReviewContext, ReviewPage, template, toc_link
import difflib
from ..text import bare

FONT = 22

def marked(text, against, cls, low_map=None):
    # Characters of text that differ from against, wrapped for highlighting;
    # optional low_map ({index: (alt_char, margin)}) underlines low-confidence chars.
    diff_pos = set()
    for op, i1, i2, _, _ in difflib.SequenceMatcher(None, text, against, autojunk=False).get_opcodes():
        if op != 'equal':
            diff_pos.update(range(i1, i2))
    out = []
    for i, ch in enumerate(text):
        esc = html.escape(ch)
        classes = []
        title = ''
        if i in diff_pos:
            classes.append(cls)
        if low_map and i in low_map:
            alt, margin = low_map[i]
            classes.append('low')
            title = f' title="認識モデルが迷った字（次候補: {html.escape(alt)}, 差 {margin:.2f}）"'
        if classes:
            out.append(f'<span class="{" ".join(classes)}"{title}>{esc}</span>')
        else:
            out.append(esc)
    return ''.join(out)


PAGE = template('proofread')


def render(view, *, picked, eligible, seed, human, low_maps):
    items, sections = [], []
    for n, row in enumerate(picked):
        final = bare(row['final'])
        candidates = {}
        for stage, _ in (('final', 0), ('yomitoku', 0), ('margin', 0), ('raw', 0)):
            text = bare(row[stage])
            if text:
                candidates.setdefault(text, []).append(stage)
        columns = []
        for k, (text, sources) in enumerate(candidates.items()):
            body = (marked(text, bare(row['raw']), 'chg', low_maps.get(row['id']))
                    if k == 0 else marked(text, final, 'diff'))
            columns.append(f'<button class="cand" data-n="{n}" data-k="{k}"><span class="v">{body}</span></button>')
        items.append({'id': row['id'], 'page': int(row['page']), 'line_id': int(row['line_id']),
                      'cands': [[t, ','.join(s)] for t, s in candidates.items()],
                      'human': human.get(row['id'], {}).get('truth'),
                      'skip': human.get(row['id'], {}).get('choice') == 'skip'})
        sections.append(
            f'<section id="s{n}"><div class="head"><b>#{n + 1}</b><br>{row["page"]}ページ<br>行{row["line_id"]}'
            f'<br><span class="state" id="st{n}"></span></div>'
            f'<img class="line" src="img/{n}.jpg" alt="原本の行">{"".join(columns)}'
            f'<div class="more"><button class="other" data-n="{n}">どれも違う（書く）</button>'
            f'<input class="custom" id="c{n}" value="{html.escape(final)}" hidden>'
            f'<button class="skip" data-n="{n}">除外（行の切り出しが変・読めない）</button></div></section>')
    save_path = json.dumps(shlex.quote(str(view.human.resolve() if view.human else 'proofread-human.tsv')))
    toc = toc_link(view.output)
    page = PAGE.format(title=html.escape(view.title), toc=toc, count=len(picked), eligible=eligible, seed=seed,
                       human=html.escape(str(view.human.resolve() if view.human else 'proofread-human.tsv')),
                       sections='\n'.join(sections), items=json.dumps(items, ensure_ascii=False),
                       save_path=save_path, font=FONT)
    return page
