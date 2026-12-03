#!/usr/bin/env python3
"""Build a review page for books whose EPUB/PDF verdicts disagree.

Compares the old image-heuristic labels (data/epub-candidates.tsv) with any
number of model verdict files (format-triage-classify.py output or the same
columns written by an agent) and lists every book where they are not all the
same, with its contact sheet and each model's reason. The person picks
epub / pdf / check per book; the page collects the picks as TSV to save as
work/format-triage/human.tsv (the answer key for scoring the models).

Usage: build-format-triage-review.py --sheets work/format-triage/sheets36 \
         --model gemini=work/format-triage/gemini-36.tsv \
         --model sonnet=work/format-triage/claude-sonnet-36.tsv \
         [--out review/format-triage]
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD = {"優先": "epub", "PDF推奨": "pdf", "要確認": "check"}


def read(path: Path) -> dict[str, dict]:
    with path.open() as f:
        return {r["source"]: r for r in csv.DictReader(f, delimiter="\t")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheets", type=Path, required=True)
    ap.add_argument("--model", action="append", required=True, help="NAME=PATH")
    ap.add_argument("--human", type=Path, default=ROOT / "work/format-triage/human.tsv")
    ap.add_argument("--out", type=Path, default=ROOT / "review/format-triage")
    args = ap.parse_args()

    old = read(ROOT / "data/epub-candidates.tsv")
    models = {}
    for spec in args.model:
        name, path = spec.split("=", 1)
        models[name] = read(Path(path))
    human = read(args.human) if args.human.exists() else {}

    img = args.out / "img"
    img.mkdir(parents=True, exist_ok=True)
    rows = []
    for src, o in old.items():
        verdicts = {"旧判定": OLD[o["priority"]]} | {n: m[src]["verdict"] for n, m in models.items() if src in m}
        if len(set(verdicts.values())) == 1 and src not in human:
            continue
        sheet = args.sheets / f"{Path(src).stem}.png"
        shutil.copy(sheet, img / sheet.name)
        rows.append({"source": src, "title": o["title"], "sheet": sheet.name, "verdicts": verdicts,
                     "reasons": {n: m[src]["reason"] for n, m in models.items() if src in m},
                     "old_note": o["note"], "human": human.get(src, {}).get("verdict")})

    sections = []
    for n, r in enumerate(rows):
        vs = " ".join(f"<span class='v {v}'>{html.escape(k)}: {v}</span>" for k, v in r["verdicts"].items())
        reasons = "".join(f"<li><b>{html.escape(k)}</b>: {html.escape(v)}</li>" for k, v in r["reasons"].items())
        opts = "".join(
            f"<label><input type='radio' name='h{n}' value='{v}'{' checked' if r['human'] == v else ''}>{v}</label>"
            for v in ("epub", "pdf", "check"))
        sections.append(
            f"<section id='s{n}'><h2>{n + 1}. {html.escape(r['title'])}</h2><p>{vs}</p>"
            f"<ul>{reasons}<li><b>旧判定のメモ</b>: {html.escape(r['old_note'])}</li></ul>"
            f"<a href='img/{r['sheet']}' target='_blank'><img src='img/{r['sheet']}' loading='lazy'></a>"
            f"<div class='opts'>{opts}</div></section>")

    toc = os.path.relpath(ROOT / "artifacts.html", args.out)
    items = json.dumps([{"source": r["source"], "title": r["title"]} for r in rows], ensure_ascii=False)
    page = f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>EPUB/PDF 振り分けの確認</title>
<style>
body {{ font-family: sans-serif; margin: 0 auto; max-width: 1200px; padding: 0 1em 6em; line-height: 1.5; }}
section {{ border-top: 1px solid #ccc; padding: .5em 0 1em; }}
section img {{ max-width: 100%; border: 1px solid #ddd; }}
.v {{ display: inline-block; padding: 0 .5em; margin-right: .4em; border-radius: 3px; background: #eee; }}
.v.epub {{ background: #dfe; }} .v.pdf {{ background: #fdd; }} .v.check {{ background: #ffd; }}
.opts label {{ margin-right: 1.5em; font-size: 1.1em; }}
#bar {{ position: fixed; bottom: 0; left: 0; right: 0; background: #f7f7f7; border-top: 1px solid #ccc; padding: .4em 1em; }}
textarea {{ width: 100%; height: 8em; }}
</style></head><body>
<p><a href="{html.escape(toc)}">目次</a></p>
<h1>EPUB/PDF 振り分けの確認（{len(rows)}冊）</h1>
<p>旧判定（画像処理による図版検出）とモデルの判定が揃わなかった本。見本は本文から等間隔に選んだページで、画像をクリックすると原寸で開く。
本ごとに <b>epub</b>（文字を流し直してよい）、<b>pdf</b>（紙面のまま残す）、<b>check</b>（挿絵が少しあり、決めきれない）を選ぶ。
選んだ結果は下のTSVにまとまるので、<code>{html.escape(str(args.human))}</code> に保存する。選択はこのブラウザに一時保存される。</p>
{''.join(sections)}
<h2>結果のTSV</h2><textarea id="tsv" readonly></textarea>
<div id="bar"><a href="{html.escape(toc)}">目次</a>　確定 <span id="count">0</span> / {len(rows)}　<button id="copy">TSVをコピー</button></div>
<script>
const ITEMS = {items};
const KEY = "format-triage:" + location.pathname;
const saved = JSON.parse(localStorage.getItem(KEY) || "{{}}");
ITEMS.forEach((it, n) => {{
  if (saved[it.source]) {{ const r = document.querySelector(`input[name=h${{n}}][value=${{saved[it.source]}}]`); if (r) r.checked = true; }}
}});
function update() {{
  const out = ["source\\ttitle\\tverdict"]; const keep = {{}}; let c = 0;
  ITEMS.forEach((it, n) => {{
    const r = document.querySelector(`input[name=h${{n}}]:checked`);
    if (r) {{ out.push(`${{it.source}}\\t${{it.title}}\\t${{r.value}}`); keep[it.source] = r.value; c++; }}
  }});
  document.getElementById("tsv").value = out.join("\\n") + "\\n";
  document.getElementById("count").textContent = c;
  localStorage.setItem(KEY, JSON.stringify(keep));
}}
document.addEventListener("change", update);
document.getElementById("copy").onclick = () => navigator.clipboard.writeText(document.getElementById("tsv").value);
update();
</script></body></html>
"""
    (args.out / "index.html").write_text(page)
    print(f"{len(rows)} books -> {args.out / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
