#!/usr/bin/env python3
"""Build a ruby index page: every ruby the ePub prints, grouped by (base, ruby) and sorted
by base, so a wrong one stands out next to the right ones (陽期《プライト》 by
陽期《ブライト》). Groups worth a look come first: a base with more than one ruby in the
book, a ruby on more than one base, or a ruby the dictionary did not confirm (the local
LLM's answer and the fallbacks of align-ruby.py). A choice on a group (as it is / write
the right one / not ruby) goes to all its places; a place can take its own.

Crops of each place go to REVIEW_DIR/crops/ and load when a group is opened. Saving
writes ruby-human.tsv (the rows already there are kept): fixes and drops change the
ePub; "ok" rows only mark the places checked (build-aozora-text.py ignores them).
"""

import argparse
import csv
import html
import json
import os
import re
import shlex
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pypdfium2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'bin'))
from text_layer_utils import normalize_ruby, ruby_script  # noqa: E402

HUMAN_COLS = ['id', 'page', 'line_id', 'choice', 'base', 'ruby', 'tail']
CONFIRMED = {'dict', 'dict-voicing', 'dict-split', 'latin', 'same-base', 'same-ruby'}
FLAG_NAMES = {
    'base-split': '親文字に別のルビ',
    'ruby-split': 'ルビが別の親文字にも',
    'unconfirmed': '辞書で未確認',
    'once': '1回だけ',
    'human': '人の判定あり',
}


def load_tsv(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def places(rows, human, start, end):
    """The rubies the ePub prints: [{id, page, line_id, y0, y1, base, ruby, tail, method}]."""
    out = []
    for r in rows:
        if not (start <= int(r['page']) <= end) or r.get('merged_into'):
            continue
        h = human.get(r['id'])
        if h and h['choice'] not in ('ok',):
            if h['choice'] == 'drop':
                continue
            base, ruby, method = h['base'], normalize_ruby(h['ruby']), 'human'
            tail = h.get('tail') or '0'
        else:
            base, ruby = r.get('base', ''), normalize_ruby(ruby_script(r.get('raw_ruby', ''), r.get('ruby', '')))
            method, tail = r.get('method', 'llm'), r.get('tail') or '0'
        if not base or not ruby:
            continue
        out.append({'id': r['id'], 'page': int(r['page']), 'line_id': int(r['line_id']),
                    'y0': int(r['y0']), 'y1': int(r['y1']), 'base': base, 'ruby': ruby,
                    'tail': tail, 'method': method, 'raw': normalize_ruby(r.get('raw_ruby', '')),
                    'checked': bool(h and h['choice'] in ('ok', 'fix', 'drop'))})
    return out


PAGE = """<!doctype html>
<html lang="ja"><meta charset="utf-8"><title>{title}</title>
<style>
body{{font:15px/1.5 sans-serif;max-width:1100px;margin:1.5em auto;padding:0 1em 7em;color:#222}}
.g{{border-top:1px solid #bbb;padding:.35em 0}}
.g.done{{opacity:.5}} .g.hidden{{display:none}}
.head{{display:flex;flex-wrap:wrap;gap:.6em;align-items:center}}
.pair{{font-size:1.2em;min-width:14em}} .n{{color:#666}}
.flag{{font-size:.8em;padding:0 .4em;border-radius:3px;background:#fde68a}}
.flag.unconfirmed{{background:#fecaca}} .flag.once{{background:#e5e7eb}} .flag.human{{background:#bbf7d0}}
.opts{{display:flex;gap:.5em;align-items:center;margin:.15em 0 0 1em}}
.opts label{{cursor:pointer;padding:1px 5px;border:1px solid #ddd;border-radius:4px;background:#f9f9f9}}
.opts input[type=text]{{font-size:15px;width:16em}}
.places{{display:none;flex-wrap:wrap;gap:10px;margin:.4em 0 .4em 1em}}
.g.open .places{{display:flex}}
.pl{{font-size:.85em;border:1px solid #ddd;padding:4px;width:200px}}
.line{{color:#444;font-size:.95em;word-break:break-all}}
.pl img{{display:block;max-width:190px;max-height:330px}}
.pl input[type=text]{{width:180px;font-size:13px}}
.pl.own{{border-color:#b91c1c}}
#bar{{position:fixed;left:0;right:0;bottom:0;background:#f4f4f4;padding:.6em 1.5em;border-top:2px solid #999;display:flex;flex-wrap:wrap;gap:.6em;align-items:center}}
#tsv{{display:none}}
</style>
<p><a href="{toc}">← 目次</a></p>
<h1>{title}</h1>
<p>ePub に出るルビを（親文字, ルビ）の組でまとめ、親文字の順に並べた。全{n_places}か所・{n_groups}組、うち確かめたい組 {n_sus}。
1〜3か所の組は、各箇所の原本（赤い枠がルビの塊）と行の本文を最初から開いてある。ほかは組の行をクリックすると開く。組で選ぶと全部の箇所に当たる。「正しくは」の欄には今の親文字《ルビ》が入っているので、そこを直す。1か所だけ違うときは、その箇所の欄をクリックすると今の値が入るので直す（出さないなら「-」。直さずに離れれば空に戻る）。
直すときは送り仮名を親文字に入れず、ルビの小書き仮名は大きい仮名にそろえる（自動）。「合っている」「ルビではない」を選ぶか「正しくは」で Enter を押すと、次の未確認の組が上に来る（「選んだら次へ」で切り替え）。キー: <b>n</b> 次の未確認 / <b>p</b> 前。
保存すると <code>{human}</code> に書く（前の判定は残る）。そのあと <code>SKIP_RUBY=1 bin/build-epub.sh</code> で作り直す。</p>
<p><label><input type="radio" autocomplete="off" name="view" value="sus" checked>確かめたい組だけ</label>
<label><input type="radio" autocomplete="off" name="view" value="all">全部</label>
<label><input type="checkbox" id="hidedone">確定した組を隠す</label>
<label><input type="checkbox" id="advance" checked>選んだら次へ</label></p>
{groups}
<div id="bar">
  <a href="{toc}">目次</a>
  <button id="prev">↑ 前（p）</button>
  <button id="next">次の未確認 ↓（n）</button>
  <button id="okupto">ここまで未確認を「合っている」</button>
  <button id="savecmd">保存コマンドをコピー</button>
  <button id="copy">TSVだけコピー</button>
  <span id="status"></span>
  <textarea id="tsv"></textarea>
</div>
<script>
const GROUPS = {data};
const KEEP = {keep};
const SAVE_PATH = {save_path};
const KEY = 'ruby-index2:' + document.title;   // 2: choices before 2026-12-13 14:00 were shifted; start from ruby-human.tsv
const SMALL_FROM = 'ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎゕゖ';
const SMALL_TO   = 'アイウエオツヤユヨワカケあいうえおつやゆよわかけ';
function norm(s) {{
  return s ? s.replace(/《([^》]*)》/g, (m, r) => '《' + r.replace(/[ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎゕゖ]/g, c => SMALL_TO[SMALL_FROM.indexOf(c)]) + '》') : s;
}}
function parse(s) {{
  s = norm(s.trim());
  if (s === '-' || s === 'ー') return {{drop: true}};
  const m = s.match(/^([^《》]+)《([^》]+)》$/);
  return m ? {{base: m[1], ruby: m[2]}} : null;
}}
// Choices are kept by group (base《ruby》); pages before that kept them by number.
const LEGACY = {legacy};
let saved = {{}};
try {{ saved = JSON.parse(localStorage.getItem(KEY) || '{{}}'); }} catch (e) {{}}
for (const k of Object.keys(saved)) {{
  if (/^\d+$/.test(k)) {{ if (LEGACY[+k] && !(LEGACY[+k] in saved)) saved[LEGACY[+k]] = saved[k]; delete saved[k]; }}
}}
const $ = id => document.getElementById(id);

function choice(g) {{
  const el = document.querySelector('input[name="c' + g + '"]:checked');
  return el ? el.value : '';
}}
function render() {{
  const out = ['{header}'];
  const store = {{}};
  const decided = new Set();
  let done = 0, sus = 0;
  GROUPS.forEach((G, g) => {{
    const v = choice(g);
    const fix = $('f' + g).value;
    const st = store[G.key] = {{v, fix, own: {{}}}};
    let all = !!v;
    G.places.forEach((P, k) => {{
      const own = $('o' + g + '_' + k).value.trim();
      if (own) st.own[P.id] = own;
      $('p' + g + '_' + k).classList.toggle('own', !!own);
      let row = null;
      const o = own ? parse(own) : null;
      if (o) row = o.drop ? ['drop', '', ''] : ['fix', o.base, o.ruby];
      else if (v === 'ok') row = ['ok', P.base, P.ruby];
      else if (v === 'drop') row = ['drop', '', ''];
      else if (v === 'fix') {{ const f = parse(fix); if (f) row = f.drop ? ['drop', '', ''] : ['fix', f.base, f.ruby]; else all = false; }}
      if (row) {{
        const tail = (row[0] !== 'drop' && +P.tail > 0 && row[1].endsWith(P.base.slice(-P.tail))) ? P.tail : '0';
        out.push([P.id, P.page, P.line_id, row[0], row[1], row[2], tail].join('\\t'));
        decided.add(P.id);
      }} else all = false;
    }});
    $('g' + g).classList.toggle('done', all || G.checked);
    if (G.sus) {{ sus++; if (all || G.checked) done++; }}
  }});
  KEEP.forEach(r => {{ if (!decided.has(r.id)) out.push(HEAD.map(c => r[c] || '').join('\\t')); }});
  try {{ localStorage.setItem(KEY, JSON.stringify(store)); }} catch (e) {{}}
  $('tsv').value = out.join('\\n') + '\\n';
  $('status').textContent = '確かめたい組 ' + done + ' / ' + sus + ' 確定';
  filter();
}}
const HEAD = '{header}'.split('\\t');
function filter() {{
  const all = document.querySelector('input[name="view"]:checked').value === 'all';
  const hide = $('hidedone').checked;
  GROUPS.forEach((G, g) => {{
    const el = $('g' + g);
    el.classList.toggle('hidden', (!all && !G.sus) || (hide && el.classList.contains('done')));
  }});
}}
function load(g) {{
  document.querySelectorAll('#g' + g + ' img[data-src]').forEach(i => {{ i.src = i.dataset.src; i.removeAttribute('data-src'); }});
}}
GROUPS.forEach((G, g) => {{
  const s = saved[G.key];
  if (!s) return;
  // A browser may have put another group's value here (form values restored by position):
  // keep a written ruby only if its base is in the line it is for.
  const fits = (txt, k) => {{
    const r = parse(txt);
    if (!r) return false;
    if (r.drop) return true;
    const line = document.querySelector('#p' + g + '_' + k + ' .line');
    return !line || line.textContent.includes(r.base);
  }};
  const fixOk = !s.fix || G.places.some((P, k) => fits(s.fix, k));
  if (s.v !== 'fix' || fixOk) {{
    const el = document.querySelector('input[name="c' + g + '"][value="' + s.v + '"]');
    if (el) el.checked = true;
  }}
  if (s.fix && fixOk) $('f' + g).value = s.fix;
  G.places.forEach((P, k) => {{ if (s.own && s.own[P.id] && fits(s.own[P.id], k)) $('o' + g + '_' + k).value = s.own[P.id]; }});
}});
function visible(g) {{ return !$('g' + g).classList.contains('hidden'); }}
function open_(g) {{ return !$('g' + g).classList.contains('done'); }}
function jump(from, dir) {{
  for (let g = from + dir; g >= 0 && g < GROUPS.length; g += dir) {{
    if (visible(g) && open_(g)) {{ $('g' + g).scrollIntoView({{behavior: 'smooth', block: 'start'}}); return g; }}
  }}
  $('status').textContent += (dir > 0 ? '（この先に未確認なし）' : '（この前に未確認なし）');
  return -1;
}}
function current() {{
  let at = -1;
  for (let g = 0; g < GROUPS.length; g++) {{
    if (!visible(g)) continue;
    if ($('g' + g).getBoundingClientRect().top <= 16) at = g; else break;
  }}
  return at;
}}
document.addEventListener('click', e => {{
  const h = e.target.closest('.pair');
  if (h) {{ const g = +h.dataset.g; $('g' + g).classList.toggle('open'); load(g); }}
}});
document.addEventListener('change', e => {{
  if (e.target.name === 'view' || e.target.id === 'hidedone') {{ filter(); return; }}
  const m = e.target.name && e.target.name.match(/^c(\\d+)$/);
  if (m && e.target.value === 'fix') {{ const g = +m[1]; $('g' + g).classList.add('open'); load(g); $('f' + g).focus(); }}
  render();
  if (m && e.target.value !== 'fix' && $('advance').checked) setTimeout(() => jump(+m[1], 1), 120);
}});
document.addEventListener('input', e => {{
  const m = e.target.id && e.target.id.match(/^f(\\d+)$/);
  if (m) {{ const el = document.querySelector('input[name="c' + m[1] + '"][value="fix"]'); if (el) el.checked = true; }}
}});
document.addEventListener('compositionend', e => {{ if (e.target.type === 'text') {{ e.target.value = norm(e.target.value); render(); }} }});
// A place's own field starts from what the ePub prints there; left unchanged, it stays empty.
function current_of(el) {{
  const m = el.id.match(/^o(\d+)_(\d+)$/);
  if (!m) return null;
  const P = GROUPS[+m[1]].places[+m[2]];
  return P.base + '《' + P.ruby + '》';
}}
document.addEventListener('focusin', e => {{
  const cur = e.target.type === 'text' && current_of(e.target);
  if (cur && !e.target.value) e.target.value = cur;
}});
document.addEventListener('focusout', e => {{
  if (e.target.type !== 'text') return;
  e.target.value = norm(e.target.value);
  if (e.target.value === current_of(e.target)) e.target.value = '';
  render();
}});
document.addEventListener('keydown', e => {{
  if (e.target.tagName === 'INPUT' && e.target.type === 'text') {{
    if (e.key === 'Enter' && !e.isComposing) {{ e.target.value = norm(e.target.value); render(); const m = e.target.id.match(/^[fo](\\d+)/); if (m && $('advance').checked) jump(+m[1], 1); }}
    return;
  }}
  if (e.key === 'n') jump(current(), 1);
  if (e.key === 'p') jump(Math.max(current(), 0), -1);
}});
$('next').addEventListener('click', () => jump(current(), 1));
$('prev').addEventListener('click', () => jump(Math.max(current(), 0), -1));
$('okupto').addEventListener('click', () => {{
  const upto = current();
  for (let g = 0; g <= upto; g++) {{
    if (!visible(g) || choice(g)) continue;
    document.querySelector('input[name="c' + g + '"][value="ok"]').checked = true;
  }}
  render();
}});
$('savecmd').addEventListener('click', async () => {{
  const tsv = $('tsv').value;
  const b64 = btoa(String.fromCharCode(...new TextEncoder().encode(tsv)));
  const cmd = "echo '" + b64 + "' | base64 -d > " + SAVE_PATH;
  try {{ await navigator.clipboard.writeText(cmd); }}
  catch (e) {{ const a = $('tsv'); a.style.display = 'block'; a.value = cmd; a.select(); document.execCommand('copy'); }}
  $('status').textContent += '（保存コマンドをコピーした）';
}});
$('copy').addEventListener('click', async () => {{
  try {{ await navigator.clipboard.writeText($('tsv').value); }} catch (e) {{}}
  $('status').textContent += '（TSVをコピーした）';
}});
render();
</script>
</html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work_dir', type=Path, help='work/searchable/SLUG')
    parser.add_argument('ruby_tsv', type=Path, help='work/epub/SLUG/ruby-aligned.tsv')
    parser.add_argument('review_dir', type=Path, help='review/SLUG-ruby-index (index.html and crops/)')
    parser.add_argument('--source', required=True, help='source PDF filename')
    parser.add_argument('--human', type=Path, help='ruby-human.tsv (default: next to RUBY_TSV)')
    parser.add_argument('--start-page', type=int, default=1)
    parser.add_argument('--end-page', type=int, default=10 ** 6)
    parser.add_argument('--title', default='ルビの一覧')
    args = parser.parse_args()

    human_path = args.human or args.ruby_tsv.parent / 'ruby-human.tsv'
    human_rows = load_tsv(human_path) if human_path.exists() else []
    human = {r['id']: r for r in human_rows}
    rows = load_tsv(args.ruby_tsv)
    pl = places(rows, human, args.start_page, args.end_page)

    groups = defaultdict(list)
    for p in pl:
        groups[(p['base'], p['ruby'])].append(p)
    rubies_of = defaultdict(set)
    bases_of = defaultdict(set)
    for b, r in groups:
        rubies_of[b].add(r)
        bases_of[r].add(b)

    entries = []
    for (b, r), ps in groups.items():
        flags = []
        if len(rubies_of[b]) > 1:
            flags.append('base-split')
        if len(bases_of[r]) > 1:
            flags.append('ruby-split')
        if any(p['method'] not in CONFIRMED and p['method'] != 'human' for p in ps):
            flags.append('unconfirmed')
        if any(p['method'] == 'human' for p in ps):
            flags.append('human')
        if len(ps) == 1:
            flags.append('once')
        sus = bool({'base-split', 'ruby-split', 'unconfirmed'} & set(flags))
        entries.append((b, r, ps, flags, sus))
    entries.sort(key=lambda e: (e[0], e[1]))

    lines, line_text = {}, {}
    for r in load_tsv(args.work_dir / 'lines.tsv'):
        lines[(int(r['page']), int(r['line_id']))] = tuple(float(v) for v in r['box'].split(','))
        line_text[(int(r['page']), int(r['line_id']))] = r['final']
    crop_dir = args.review_dir / 'crops'
    crop_dir.mkdir(parents=True, exist_ok=True)
    doc = pypdfium2.PdfDocument(str(ROOT / 'input/bookscan-downloads' / args.source))
    from PIL import ImageDraw
    need = sorted({(p['page'], p['line_id'], p['y0'], p['y1'], p['id']) for e in entries if e[4] for p in e[2]})
    page_no, img = None, None
    for page, lid, y0, y1, pid in need:
        out = crop_dir / (pid.replace(':', '_').replace('+', 'p') + '.jpg')
        if out.exists():
            continue
        if page != page_no:
            img = doc[page - 1].render(scale=300 / 72).to_pil().convert('L').convert('RGB')
            page_no = page
        x0, ly0, x1, ly1 = lines.get((page, lid), (0, 0, img.width, img.height))
        cx0, cx1 = int(max(0, x0 - 50)), int(min(img.width, x1 + 70))
        cy0, cy1 = int(max(0, y0 - 130)), int(min(img.height, y1 + 130))
        c = img.crop((cx0, cy0, cx1, cy1))
        ImageDraw.Draw(c).rectangle([int(x1 - cx0) - 2, y0 - cy0 - 2, int(x1 - cx0) + 24, y1 - cy0 + 2],
                                    outline=(220, 0, 0), width=2)
        c.save(out, quality=72)
    doc.close()

    esc = html.escape
    html_groups, data = [], []
    for g, (b, r, ps, flags, sus) in enumerate(entries):
        chips = ''.join(f'<span class="flag {f}">{FLAG_NAMES[f]}</span>' for f in flags)
        cells = []
        for k, p in enumerate(ps):
            src = 'crops/' + p['id'].replace(':', '_').replace('+', 'p') + '.jpg'
            img = f'<img loading="lazy" src="{src}">' if sus else ''
            cells.append(f'<div class="pl" id="p{g}_{k}">{img}p.{p["page"]}:{p["line_id"]} '
                         f'<span class="n">OCR {esc(p["raw"])}・{esc(p["method"])}</span>'
                         f'<div class="line">{esc(line_text.get((p["page"], p["line_id"]), ""))}</div>'
                         f'<input type="text" autocomplete="off" id="o{g}_{k}" placeholder="ここだけ: 親文字《ルビ》／-"></div>')
        opened = ' open' if sus and len(ps) <= 3 else ''
        html_groups.append(f"""<div class="g{opened}" id="g{g}">
  <div class="head"><span class="pair" data-g="{g}">{esc(b)}《{esc(r)}》 <span class="n">×{len(ps)}</span></span>{chips}</div>
  <div class="opts"><label><input type="radio" autocomplete="off" name="c{g}" value="ok">合っている</label>
  <label><input type="radio" autocomplete="off" name="c{g}" value="fix">正しくは</label>
  <input type="text" autocomplete="off" id="f{g}" placeholder="親文字《ルビ》" value="{esc(b, quote=True)}《{esc(r, quote=True)}》"><label><input type="radio" autocomplete="off" name="c{g}" value="drop">ルビではない</label></div>
  <div class="places">{''.join(cells)}</div>
</div>""")
        data.append({'key': f'{b}《{r}》', 'sus': sus, 'checked': all(p['checked'] for p in ps),
                     'places': [{k: p[k] for k in ('id', 'page', 'line_id', 'base', 'ruby', 'tail')} for p in ps]})

    args.review_dir.mkdir(parents=True, exist_ok=True)
    out = args.review_dir / 'index.html'
    # Group numbers of the page being replaced, for choices a browser kept by number.
    legacy = []
    if out.exists():
        old = re.search(r'^const GROUPS = (.*);$', out.read_text(encoding='utf-8'), re.M)
        if old:
            legacy = [g.get('key') or (g['places'][0]['base'] + '《' + g['places'][0]['ruby'] + '》')
                      for g in json.loads(old.group(1))]
    toc = esc(os.path.relpath(ROOT / 'artifacts.html', args.review_dir.resolve()), quote=True)
    keep = [{c: r.get(c, '') for c in HUMAN_COLS} for r in human_rows]
    out.write_text(PAGE.format(
        title=esc(args.title), toc=toc, n_places=len(pl), n_groups=len(entries),
        n_sus=sum(1 for e in entries if e[4]), human=esc(str(human_path.resolve())),
        save_path=json.dumps(shlex.quote(str(human_path.resolve()))),
        groups='\n'.join(html_groups), data=json.dumps(data, ensure_ascii=False),
        keep=json.dumps(keep, ensure_ascii=False), legacy=json.dumps(legacy, ensure_ascii=False), header='\\t'.join(HUMAN_COLS),
    ), encoding='utf-8')
    flags = Counter(f for e in entries if e[4] for f in e[3])
    print(f'{len(pl)} rubies in {len(entries)} groups; {sum(1 for e in entries if e[4])} groups to check '
          f'({dict(flags)}) -> {out}')


if __name__ == '__main__':
    main()
