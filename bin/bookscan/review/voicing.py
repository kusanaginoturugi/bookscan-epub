"""Render voicing review HTML from decided data; no PDF, OCR or network access."""
import html
import json
import shlex

from .common import ReviewContext, ReviewPage, template, toc_link

PAGE = template('voicing')


def render(view, *, lines, order, pairs, occurrences, human, auto, auto_source, notes,
           fixes, fix_items, fix_sources, fix_verdicts, examples, yomitoku, stockmark):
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
    toc = toc_link(view.output)
    page = PAGE.format(
        title=html.escape(view.title), toc=toc, summary=summary, sections='\n'.join(sections_pairs + sections),
        human=html.escape(str(view.human.resolve() if view.human else '人の選択TSV')),
        save_path=json.dumps(shlex.quote(str(view.human.resolve() if view.human else 'human.tsv'))), pairs=json.dumps(data, ensure_ascii=False))
    return ReviewPage(page, summary)
