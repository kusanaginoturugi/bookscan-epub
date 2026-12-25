"""Render judge review HTML from decided data; no PDF, OCR or network access."""
import html
import json
import shlex

from .common import ReviewContext, ReviewPage, template, toc_link
from ..japanese import script, OLD_FORMS, line_shaped, neighbours
from ..tables import JUDGE_HUMAN

def flow(lines, item):
    # The end of the previous line | this line (hunk in bold) | the start of the next.
    esc = html.escape
    prev, nxt = neighbours(lines, item['index'])
    text = item['line']
    return (f'<span class="dim">{esc(prev[-12:])}</span>｜{esc(text[:item["start"]])}'
            f'<b>{esc(item["ndl"])}</b>{esc(text[item["end"]:])}｜<span class="dim">{esc(nxt[:12])}</span>')

def kinds(mine, theirs):
    # Name the script when one character differs only in it (ヘ/へ look the same),
    # and the form and code point of look-alike kanji (繋 U+7E4B / 繫 U+7E6B).
    if len(mine) == len(theirs) == 1 and script(mine) != script(theirs) and script(mine):
        return f'　（{mine}は{script(mine)}）'
    if len(mine) == len(theirs) == 1 and script(mine) == script(theirs) == '漢字':
        form = '旧字体' if mine in OLD_FORMS.values() else '新字体' if mine in OLD_FORMS else ''
        return f'　（{mine}は{form + "、" if form else ""}U+{ord(mine):04X}）'
    return ''

def review_group(item, human):
    return 2 if item['id'] in human else 0 if item['decision'] == 'split' else 1


PAGE = template('judge')


def render(view, *, items, human, lines, counts, model):
    group = lambda it: review_group(it, human)
    sections, data = {0: [], 1: [], 2: []}, []
    labels = {'yomitoku': 'applied', 'split': 'split', 'ndl': 'kept'}
    for n, item in enumerate(items):
        verdict = human.get(item['id'])
        data.append({'id': item['id'], 'page': item['page'], 'line_id': item['line_id'], 'left': item['left'],
                     'from': item['ndl'], 'yomitoku': item['yomitoku'], 'right': item['right'],
                     'now': item['yomitoku'] if item['decision'] == 'yomitoku' else item['ndl'],
                     'human': {'v': verdict['verdict'], 'custom': item['human_snippet']} if verdict else None,
                     'focus': group(item) == 0,
                     'sig': '|'.join((item['left'], item['ndl'], item['yomitoku'], item['right']))})
        esc = html.escape
        # Prompt order: first asks A=NDL, B=YomiToku; second swaps them.
        said = lambda answer, a, b: {'A': a, 'B': b}.get(answer, '答えなし')
        first = said(item['first'], 'NDL', 'YomiToku')
        second = said(item['second'], 'YomiToku', 'NDL')
        reading = {'NDL': item['ndl'], 'YomiToku': item['yomitoku']}
        llm = (f'1回目: {esc(reading.get(first, ""))}（{first}）／'
               f'2回目（順序を入れ替え）: {esc(reading.get(second, ""))}（{second}）')
        if 'first2' in item:
            v2a = said(item['first2'], 'NDL', 'YomiToku')
            v2b = said(item['second2'], 'YomiToku', 'NDL')
            llm += (f'<br>第2版（前後の行つき）: {esc(reading.get(v2a, ""))}（{v2a}）／'
                    f'{esc(reading.get(v2b, ""))}（{v2b}）')
        if item['first'] == 'rule':
            llm = '聞いていない（旧字体はYomiTokuを採る規則）'
        elif item['first'] == 'rule-shape':
            llm = '聞いていない（形が同じ文字。前後の文字と、本の中に出てくる語で決めた）'
        elif item['first'] == 'rule-word':
            llm = f'聞いていない（本の中の語で決めた: {esc(item.get("reason", ""))}）'
        elif item['first'] == 'rule-name':
            llm = f'聞いていない（本の中の人名で決めた: {esc(item.get("reason", ""))}）'
        elif item['first'] == 'rule-start':
            llm = '聞いていない（行頭の「を余白つき再認識が一にした。余白なしのNDLとYomiTokuは「）'
        elif item['first'] == 'rule-crop':
            llm = f'切り出し画像のPARSeq確率差で決定（{esc(item.get("reason", ""))}）'
        elif item['first'] == 'review':
            llm = '聞いていない（括弧の種類だけが違う。縦書きでは『と【が似ていて、文脈では決まらない）'
        elif item['first'] == 'skip':
            llm = f'聞いていない（規則でNDLのまま: {esc(item["model"][5:])}）'
        if verdict and verdict.get('propagated') == 'word':
            now, why = verdict['to'], '人の判定（同じ語の別の箇所か、シリーズの前の本での判定を当てた）'
        elif verdict and verdict.get('propagated'):
            now, why = verdict['to'], '人の判定（同じ形の箇所の判定を当てた）'
        elif verdict:
            now, why = verdict['to'], '人の判定'
        elif item['first'] == 'rule':
            now, why = item['yomitoku'], 'YomiTokuの読み。旧字体の規則'
        elif item['first'] == 'rule-word':
            chosen = item['yomitoku'] if item['decision'] == 'yomitoku' else item['ndl']
            now, why = chosen, f'{"YomiToku" if item["decision"] == "yomitoku" else "NDL"}の読み。本の中の語の規則'
        elif item['first'] == 'rule-name':
            chosen = item['yomitoku'] if item['decision'] == 'yomitoku' else item['ndl']
            now, why = chosen, '本の中の人名の規則'
        elif item['first'] == 'rule-shape':
            chosen = item['yomitoku'] if item['decision'] == 'yomitoku' else item['ndl']
            now, why = chosen, f'{"YomiToku" if item["decision"] == "yomitoku" else "NDL"}の読み。形が同じ文字の規則'
        elif item['first'] == 'rule-crop':
            chosen = item['yomitoku'] if item['decision'] == 'yomitoku' else item['ndl']
            now, why = chosen, f'{"YomiToku" if item["decision"] == "yomitoku" else "NDL"}の読み。切り出し画像の確率差'
        elif item['decision'] == 'yomitoku':
            now, why = item['yomitoku'], 'YomiTokuの読み。LLMが2回とも選んだ'
        elif item['decision'] == 'split':
            now, why = item['ndl'], 'NDLの読み。LLMの答えが割れた（第2版の反対を含む）'
        else:
            now, why = item['ndl'], 'NDLの読み。LLMが2回とも選んだ'
        current = 'yomitoku' if item['decision'] == 'yomitoku' else 'ndl'
        mark = lambda v: '（反映中）' if v == current and not verdict else ''
        options = ''.join(f'<label><input type="radio" name="h{n}" value="{v}">{label}</label>'
                          for v, label in (('ndl', f'NDL「{esc(item["ndl"])}」{mark("ndl")}'),
                                           ('yomitoku', f'YomiToku「{esc(item["yomitoku"])}」{mark("yomitoku")}'),
                                           ('ok', '今の読みでよい'), ('custom', '自分で書く'),
                                           ('undecided', '未確認')))
        sections[group(item)].append(
            f'<section id="s{n}" class="{"human" if verdict else labels[item["decision"]]}"><h2>#{n + 1} {item["page"]}ページ・行{item["line_id"]}'
            f'{"【線・記号：6倍で表示】" if line_shaped(item) else ""}</h2>'
            f'<table><tr class="now"><td>文字層の今の読み</td><td>{esc(item["left"])}{esc(now)}{esc(item["right"])}（{why}）</td></tr>'
            f'<tr><td>NDL</td><td>{esc(item["left"])}<b>{esc(item["ndl"])}</b>{esc(item["right"])}{kinds(item["ndl"], item["yomitoku"])}</td></tr>'
            f'<tr><td>YomiToku</td><td>{esc(item["left"])}<b>{esc(item["yomitoku"])}</b>{esc(item["right"])}{kinds(item["yomitoku"], item["ndl"])}</td></tr>'
            f'<tr><td>LLM</td><td>{llm}</td></tr>'
            f'<tr><td>前後の行</td><td class="flow">{flow(lines, item)}</td></tr></table>'
            f'<div class="ex"><img src="img/{n}-thumb.jpg"><img src="img/{n}-line.jpg"><img src="img/{n}-zoom.jpg"></div>'
            f'<div class="opts">{options} <input id="c{n}" size="24" value="{esc(item["left"] + item["ndl"] + item["right"])}" '
            f'title="前後の文字も含めて、正しい文字列に書き直す"> '
            f'<button class="upto" data-n="{n}">ここまで確認済み</button> '
            f'<a href="#" class="go" data-n="{n}">次の未確認へ ↓</a></div></section>')
    sure = [i for i in items if group(i) == 1]
    page_sections = '\n'.join(sections[0])
    if sure:
        page_sections += (f'<details class="group"><summary>LLMが2回とも同じ答え、または規則で決めた箇所（{len(sure)}件。'
                          f'反映 {sum(i["decision"] == "yomitoku" for i in sure)}、NDLのまま {sum(i["decision"] == "ndl" for i in sure)}）'
                          f'— だいたい当たっているので、気になるときだけ開く</summary>\n' + '\n'.join(sections[1]) + '</details>')
    if sections[2]:
        page_sections += (f'<details class="group"><summary>人が判定済みの箇所（{len(sections[2])}件）</summary>\n'
                          + '\n'.join(sections[2]) + '</details>')
    summary = (f'確認が要るのは、LLMの答えが割れた {len(sections[0])}か所（下に並ぶ）。'
               f'判断した{len(items)}か所: 反映 {sum(i["decision"] == "yomitoku" for i in items)}、'
               f'割れた {sum(i["decision"] == "split" for i in items)}、NDLのまま {sum(i["decision"] == "ndl" for i in items)}。'
               f'人の判定 {sum(1 for i in items if i["id"] in human)}。規則で除外した差分: '
               + '、'.join(f'{k} {v}' for k, v in sorted(counts.items()) if k != 'judge'))
    toc = toc_link(view.output)
    page = PAGE.format(
        title=html.escape(view.title), toc=toc, model=html.escape(model),
        human=html.escape(str(view.human.resolve() if view.human else 'work/eval/作業名-judge-human.tsv')),
        save_path=json.dumps(shlex.quote(str(view.human.resolve() if view.human else 'human.tsv'))), summary=summary,
        sections=page_sections, items=json.dumps(data, ensure_ascii=False), header='\\t'.join(JUDGE_HUMAN))
    return ReviewPage(page, summary)
