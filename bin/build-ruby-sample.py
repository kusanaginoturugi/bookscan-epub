#!/usr/bin/env python3
"""Build a ruby proofreading sample: N random ruby blocks, each shown with a crop of the
original page and the ruby the ePub prints for it, so a person can write the correct
base《ruby》. The sample is fixed in SAMPLE_TSV (rerunning keeps the same blocks).

RUBY_TSV is ruby-aligned.tsv (align-ruby.py) or ruby.tsv. A block joined to a
neighbour shows the ruby of that neighbour (状況《じようきよう》 for the block きよう);
a block cut in two shows both rubies.

With --score NAME=RUBY_TSV (repeatable), prints how many sampled blocks each ruby TSV
gets right against the answers (ruby-sample-human.tsv), with the misses.
"""

import argparse
import base64
import csv
import html
import io
import json
import os
import random
import re
import shlex
import sys
from pathlib import Path

import pypdfium2
from PIL import ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'bin'))
from text_layer_utils import normalize_ruby, ruby_script  # noqa: E402

HUMAN_COLS = ['id', 'page', 'line_id', 'choice', 'answer']
SAMPLE_COLS = ['id', 'page', 'line_id', 'y0', 'y1', 'raw_ruby']
PAIR = re.compile(r'([^\s《》｜|]+)《([^》]+)》')


def trim_pair(b, rb):
    """Drop okurigana that both the base and a hiragana ruby end with (踊って《おどって》 → 踊《おど》)."""
    rb = normalize_ruby(rb)
    while len(b) >= 2 and len(rb) >= 2 and 'ぁ' <= b[-1] <= 'ゖ' and normalize_ruby(b[-1]) == rb[-1]:
        b, rb = b[:-1], rb[:-1]
    return b, rb


FULL_TO_HALF = str.maketrans({chr(c): chr(c - 0xFEE0) for c in range(0xFF01, 0xFF5F)} | {'\u2014': '-', '―': '-'})


def same(pairs):
    """Pairs compared as printed: full-width Latin bases (ＯＥＤＩＰＡ) equal half-width ones."""
    return [(b.translate(FULL_TO_HALF), r) for b, r in pairs]


def show(pairs):
    return ' '.join(f'{b}《{r}》' for b, r in pairs)


def parse(text):
    return [trim_pair(b, r) for b, r in PAIR.findall(text)]


def load_tsv(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


class Output:
    """The rubies a ruby TSV (with the ruby-human.tsv next to it) prints for a block."""

    def __init__(self, path, use_human=True):
        self.rows = {}
        for r in load_tsv(path):
            self.rows.setdefault(r['id'], r)
        hp = path.parent / 'ruby-human.tsv'
        self.human = {r['id']: r for r in load_tsv(hp)} if use_human and hp.exists() else {}
        cp = path.parent / 'ruby-claude.tsv'       # models' checks, under a person's own fixes
        if use_human and cp.exists():
            for r in load_tsv(cp):
                h = self.human.get(r['id'])
                if not h or h['choice'] in ('ok', 'keep'):
                    self.human[r['id']] = r

    def pairs(self, rid, depth=0):
        h = self.human.get(rid)
        if h and h['choice'] != 'ok':
            return [] if h['choice'] == 'drop' else [trim_pair(h['base'], h['ruby'])]
        r = self.rows.get(rid)
        if r is None:
            return []
        if r.get('merged_into') and depth < 3:
            return self.pairs(r['merged_into'], depth + 1)
        out = []
        b, rb = r.get('base', ''), ruby_script(r.get('raw_ruby', ''), r.get('ruby', ''))
        if b and rb:
            out.append(trim_pair(b, rb))
        if rid + '+1' in self.rows:
            out += self.pairs(rid + '+1', depth + 1)
        return out


PAGE = """<!doctype html>
<html lang="ja"><meta charset="utf-8"><title>{title}</title>
<style>
body{{font:15px/1.5 sans-serif;max-width:1000px;margin:1.5em auto;padding:0 1em 7em;color:#222}}
section{{display:flex;gap:16px;border-top:2px solid #999;padding:.8em 0;align-items:flex-start}}
section.done{{opacity:.55}} section.done h2{{color:#1a7f37}}
.img img{{border:1px solid #bbb;max-height:420px;display:block}}
.info{{flex:1}} h2{{margin:0 0 .3em;font-size:1.05em}} p{{margin:.25em 0}}
.cur{{font-size:1.25em}} .snip{{color:#555;font-size:.92em}}
.opts{{margin-top:.5em;display:flex;flex-wrap:wrap;gap:.8em;align-items:center}}
.opts label{{cursor:pointer;padding:2px 6px;border-radius:4px;border:1px solid #ddd;background:#f9f9f9}}
.opts input[type=text]{{font-size:16px;padding:2px 6px;width:22em}}
#out{{position:fixed;left:0;right:0;bottom:0;background:#f4f4f4;padding:.6em 1.5em;border-top:2px solid #999;display:flex;flex-wrap:wrap;gap:.6em;align-items:center}}
#tsv{{display:none}}
</style>
<p><a href="{toc}">← 目次</a></p>
<h1>{title}（{count}件）</h1>
<p>本文の範囲から無作為に選んだルビの塊。赤い枠は塊のおおよその位置（1字ほどずれることがある）。原本を見て、この塊が付く正しいルビを決める。
直すときは <b>親文字《ルビ》</b> の形で書く。1語のルビが2つの塊や2行に分かれていても、その語全体を書く（今日《きよう》）。1つの塊に2語分あれば空白で区切って並べる（天井《てんじよう》 仰《あお》）。
送り仮名は親文字に入れない。ルビの小書き仮名（ゃ・っ など）は、入力を確定すると大きい仮名（や・つ）に直る。
キー: <b>n</b> 次の未確認 / <b>p</b> 前。入力欄では Enter で次へ。終わったら「保存コマンドをコピー」を押して端末に貼ると <code>{human}</code> に保存される。</p>
{sections}
<div id="out">
  <a href="{toc}">目次</a>
  <button id="prev">↑ 前（p）</button>
  <button id="next">次の未確認 ↓（n）</button>
  <label><input type="checkbox" id="advance" checked>選んだら次へ</label>
  <button id="savecmd">保存コマンドをコピー</button>
  <button id="copy">TSVだけコピー</button>
  <span id="status"></span>
  <textarea id="tsv"></textarea>
</div>
<script>
const ITEMS = {items};
const SAVE_PATH = {save_path};
const KEY = 'ruby-sample2:' + document.title;
const SMALL_FROM = 'ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎゕゖ';
const SMALL_TO   = 'アイウエオツヤユヨワカケあいうえおつやゆよわかけ';
function normRuby(s) {{
  // small kana only inside 《》: the base may hold ヶ or っ
  return s ? s.replace(/《([^》]*)》/g, (m, r) => '《' + r.replace(/[ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎゕゖ]/g, c => SMALL_TO[SMALL_FROM.indexOf(c)]) + '》') : s;
}}
let saved = {{}};
try {{ saved = JSON.parse(localStorage.getItem(KEY) || '{{}}'); }} catch (e) {{}}

function render() {{
  const out = ['{header}'];
  const store = {{}};
  let done = 0;
  ITEMS.forEach((it, i) => {{
    const el = document.querySelector('input[name="r' + i + '"]:checked');
    const v = el ? el.value : 'undecided';
    const ans = normRuby(document.getElementById('a' + i).value.trim());
    document.getElementById('s' + i).classList.toggle('done', v !== 'undecided');
    if (v === 'undecided') return;
    done++;
    store[it.id] = {{v, ans}};
    const answer = v === 'ok' ? it.cur : (v === 'drop' ? '' : ans);
    out.push([it.id, it.page, it.line_id, v, answer].join('\\t'));
  }});
  try {{ localStorage.setItem(KEY, JSON.stringify(store)); }} catch (e) {{}}
  document.getElementById('tsv').value = out.join('\\n') + '\\n';
  document.getElementById('status').textContent = done + ' / ' + ITEMS.length + ' 件確定';
}}

ITEMS.forEach((it, i) => {{
  const s = saved[it.id] || it.human;
  if (!s) return;
  const el = document.querySelector('input[name="r' + i + '"][value="' + s.v + '"]');
  if (el) el.checked = true;
  if (s.v === 'fix') document.getElementById('a' + i).value = s.ans;
}});

function isOpen(i) {{
  const el = document.querySelector('input[name="r' + i + '"]:checked');
  return !el || el.value === 'undecided';
}}
function jump(from, dir) {{
  for (let i = from + dir; i >= 0 && i < ITEMS.length; i += dir) {{
    if (isOpen(i)) {{ document.getElementById('s' + i).scrollIntoView({{behavior: 'smooth', block: 'start'}}); return; }}
  }}
  document.getElementById('status').textContent += (dir > 0 ? '（この先に未確認なし）' : '（この前に未確認なし）');
}}
function current() {{
  let at = -1;
  for (let i = 0; i < ITEMS.length; i++) {{
    if (document.getElementById('s' + i).getBoundingClientRect().top <= 16) at = i; else break;
  }}
  return at;
}}
function tidy(input) {{
  const v = normRuby(input.value);
  if (v !== input.value) input.value = v;
}}
document.addEventListener('change', e => {{
  if (e.target.type === 'text') tidy(e.target);
  const m = e.target.name && e.target.name.match(/^r(\\d+)$/);
  render();
  if (m && e.target.value !== 'fix' && document.getElementById('advance').checked) {{
    setTimeout(() => jump(+m[1], 1), 120);
  }}
}});
document.addEventListener('compositionend', e => {{ if (e.target.type === 'text') {{ tidy(e.target); render(); }} }});
document.addEventListener('input', e => {{
  const m = e.target.id && e.target.id.match(/^a(\\d+)$/);
  if (m) {{
    const el = document.querySelector('input[name="r' + m[1] + '"][value="fix"]');
    if (el) el.checked = true;
  }}
  render();
}});
document.addEventListener('keydown', e => {{
  if (e.target.tagName === 'INPUT' && e.target.type === 'text') {{
    if (e.key === 'Enter' && !e.isComposing) {{ tidy(e.target); render(); const m = e.target.id.match(/(\\d+)$/); if (m) jump(+m[1], 1); }}
    return;
  }}
  if (e.key === 'n') jump(current(), 1);
  if (e.key === 'p') jump(Math.max(current(), 0), -1);
}});
document.getElementById('next').addEventListener('click', () => jump(current(), 1));
document.getElementById('prev').addEventListener('click', () => jump(Math.max(current(), 0), -1));
document.getElementById('savecmd').addEventListener('click', async () => {{
  const tsv = document.getElementById('tsv').value;
  const b64 = btoa(String.fromCharCode(...new TextEncoder().encode(tsv)));
  const cmd = "echo '" + b64 + "' | base64 -d > " + SAVE_PATH;
  try {{ await navigator.clipboard.writeText(cmd); }}
  catch (e) {{ const a = document.getElementById('tsv'); a.style.display = 'block'; a.value = cmd; a.select(); document.execCommand('copy'); }}
  document.getElementById('status').textContent += '（保存コマンドをコピーした）';
}});
document.getElementById('copy').addEventListener('click', async () => {{
  try {{ await navigator.clipboard.writeText(document.getElementById('tsv').value); }} catch (e) {{}}
  document.getElementById('status').textContent += '（TSVをコピーした）';
}});
render();
</script>
</html>"""


def score(sample, answers, methods):
    """Print per-method counts of sampled blocks whose rubies equal the answer."""
    ans = {a['id']: parse(a['answer']) for a in answers}
    ids = [s['id'] for s in sample if s['id'] in ans]
    print(f'answered: {len(ids)} / {len(sample)}')
    for name, path in methods:
        out = Output(path)
        wrong = [(i, out.pairs(i), ans[i]) for i in ids if same(out.pairs(i)) != same(ans[i])]
        n = len(ids)
        print(f'{name}: {n - len(wrong)}/{n} correct ({100 * (n - len(wrong)) / n:.1f}%)' if n else f'{name}: -')
        for i, got, want in wrong:
            print(f'  {i}\tgot {show(got) or "-"}\twant {show(want) or "-"}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work_dir', type=Path, help='work/searchable/SLUG')
    parser.add_argument('ruby_tsv', type=Path, help='work/epub/SLUG/ruby-aligned.tsv')
    parser.add_argument('sample_tsv', type=Path, help='fixed sample (made on the first run)')
    parser.add_argument('review_html', type=Path)
    parser.add_argument('--source', required=True, help='source PDF filename')
    parser.add_argument('--human', type=Path, help='answers (default: ruby-sample-human.tsv next to sample_tsv)')
    parser.add_argument('--n', type=int, default=200)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--start-page', type=int, default=1)
    parser.add_argument('--end-page', type=int, default=10 ** 6)
    parser.add_argument('--title', default='ルビの抜き取り検査')
    parser.add_argument('--score', action='append', default=[], metavar='NAME=RUBY_TSV',
                        help='score a ruby TSV (with the ruby-human.tsv next to it) against the answers; '
                             'repeatable; skips building the page')
    args = parser.parse_args()

    human_path = args.human or args.sample_tsv.parent / 'ruby-sample-human.tsv'
    rows = load_tsv(args.ruby_tsv)

    if args.sample_tsv.exists():
        sample = load_tsv(args.sample_tsv)
    else:
        pool = [r for r in rows if args.start_page <= int(r['page']) <= args.end_page and r.get('raw_ruby')
                and r.get('method') != 'duplicate' and '+' not in r['id']]
        pool = list({r['id']: r for r in pool}.values())
        sample = random.Random(args.seed).sample(pool, min(args.n, len(pool)))
        sample.sort(key=lambda r: (int(r['page']), int(r['line_id']), int(r['y0'])))
        args.sample_tsv.parent.mkdir(parents=True, exist_ok=True)
        with args.sample_tsv.open('w', newline='') as f:
            w = csv.DictWriter(f, SAMPLE_COLS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
            w.writeheader()
            w.writerows(sample)
        print(f'sampled {len(sample)} of {len(pool)} ruby blocks -> {args.sample_tsv}')

    answers = load_tsv(human_path) if human_path.exists() else []
    if args.score:
        score(sample, answers, [(s.split('=', 1)[0], Path(s.split('=', 1)[1])) for s in args.score])
        return

    output = Output(args.ruby_tsv)
    answered = {a['id']: a for a in answers}
    lines = {}
    for r in load_tsv(args.work_dir / 'lines.tsv'):
        lines[(int(r['page']), int(r['line_id']))] = (tuple(float(v) for v in r['box'].split(',')), r['final'])

    doc = pypdfium2.PdfDocument(str(ROOT / 'input/bookscan-downloads' / args.source))
    sections, data = [], []
    page_img, page_no = None, None
    esc = html.escape
    for i, s in enumerate(sample):
        page, lid = int(s['page']), int(s['line_id'])
        if page != page_no:
            page_img = doc[page - 1].render(scale=300 / 72).to_pil().convert('RGB')
            page_no = page
        box, text = lines.get((page, lid), ((0, 0, page_img.width, page_img.height), ''))
        x0, _, x1, _ = box
        y0, y1 = int(s['y0']), int(s['y1'])
        cx0, cx1 = int(max(0, x0 - 60)), int(min(page_img.width, x1 + 90))
        cy0, cy1 = int(max(0, y0 - 160)), int(min(page_img.height, y1 + 160))
        crop = page_img.crop((cx0, cy0, cx1, cy1))
        ImageDraw.Draw(crop).rectangle([int(x0 - cx0) + 4, y0 - cy0, int(x1 - cx0) + 22, y1 - cy0],
                                       outline=(220, 0, 0), width=2)
        crop = crop.resize((crop.width * 2, crop.height * 2))
        buf = io.BytesIO()
        crop.save(buf, format='JPEG', quality=85)
        img = 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')

        cur = show(output.pairs(s['id']))
        a = answered.get(s['id'])
        h = {'v': a['choice'], 'ans': a['answer']} if a else None
        data.append({'id': s['id'], 'page': s['page'], 'line_id': s['line_id'], 'cur': cur, 'human': h})
        sections.append(f"""
        <section id="s{i}">
          <div class="img"><img src="{img}"></div>
          <div class="info">
            <h2>#{i + 1} p.{page}:{lid}</h2>
            <p class="cur">今の ePub: <b>{esc(cur) or '（出ない）'}</b></p>
            <p>ルビのOCR: <code>{esc(normalize_ruby(s['raw_ruby']))}</code></p>
            <p class="snip">行: {esc(text)}</p>
            <div class="opts">
              <label><input type="radio" name="r{i}" value="ok"{' disabled' if not cur else ''}>合っている</label>
              <label><input type="radio" name="r{i}" value="drop">ルビではない（出さない）</label>
              <label><input type="radio" name="r{i}" value="fix">正しくは:</label>
              <input type="text" id="a{i}" value="{esc(cur)}" placeholder="親文字《ルビ》">
            </div>
          </div>
        </section>""")
    doc.close()

    args.review_html.parent.mkdir(parents=True, exist_ok=True)
    toc = esc(os.path.relpath(ROOT / 'artifacts.html', args.review_html.parent.resolve()), quote=True)
    args.review_html.write_text(PAGE.format(
        title=esc(args.title), toc=toc, count=len(sample),
        human=esc(str(human_path.resolve())),
        save_path=json.dumps(shlex.quote(str(human_path.resolve()))),
        sections='\n'.join(sections),
        items=json.dumps(data, ensure_ascii=False),
        header='\\t'.join(HUMAN_COLS),
    ), encoding='utf-8')
    print(f'ruby sample ({len(sample)} blocks, {len(answered)} answered) -> {args.review_html}')


if __name__ == '__main__':
    main()
