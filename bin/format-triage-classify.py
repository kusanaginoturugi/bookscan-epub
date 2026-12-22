#!/usr/bin/env python3
"""Ask a vision model whether each book suits EPUB or should stay PDF.

Reads the contact sheets made by format-triage-sheets.py and sends each one to
an OpenAI-compatible chat endpoint (llama-server by default). Writes one TSV
row per book: source, title, verdict (epub/pdf/check), reason, seconds.
Books already in the output file are skipped, so the run can be resumed.

Usage: format-triage-classify.py --out work/format-triage/gemma.tsv [--url URL] [--model NAME]
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import re
import time
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bookscan.gpu import gpu_room  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SHEETS = ROOT / "work/format-triage/sheets"  # default; --sheets overrides

PROMPT = """これは日本の本（スキャンしたもの）の本文から等間隔に選んだページを並べた見本画像です。
各ページの左上の pN はPDFのページ番号です。文字は小さくて読めなくてかまいません。版面の作りを見てください。

この本を、リフロー型の電子書籍（EPUB）にするのが向いているか、紙面のまま（PDF）残すべきかを判定してください。

挿絵や写真は EPUB にも画像として入れられるので、挿絵が多いだけなら epub です。

- epub: 小説や読み物。挿絵・写真・扉絵があっても、本文が普通の縦組み（または横組み）の文字の流れになっている。
- pdf: 紙面の配置そのものが内容の本。文字が踊る（大きさ・向き・位置を変えて絵のように組んだ文字）、変わったレイアウト、図や表やコード例が本文の説明の中心（技術書、リファレンス、事典、取扱説明書など）、本文と絵が組み合わさって意味をなす。
- check: そうした紙面の工夫が1か所だけ見えて、どちらとも言い切れない。

答えは次の形式のJSONだけを返してください。
{"verdict": "epub" | "pdf" | "check", "reason": "日本語で1文"}"""


def ask(url: str, model: str, image: Path, timeout: int) -> dict:
    b64 = base64.b64encode(image.read_bytes()).decode()
    body = {
        "model": model,
        "temperature": 0,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
        ]}],
    }
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        text = json.load(res)["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {"verdict": "error", "reason": text.strip().replace("\n", " ")[:200]}
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"verdict": "error", "reason": m.group(0).replace("\n", " ")[:200]}
    if data.get("verdict") not in ("epub", "pdf", "check"):
        data["verdict"] = "error"
    return data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--model", default="dahara1/gemma-4-12B-it-qat-UD-japanese-imatrix:Q4_K_XL")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--sheets", type=Path, default=SHEETS)
    args = ap.parse_args()
    sheets = args.sheets

    with (sheets / "index.tsv").open() as f:
        books = list(csv.DictReader(f, delimiter="\t"))
    done = set()
    if args.out.exists():
        with args.out.open() as f:
            done = {r["source"] for r in csv.DictReader(f, delimiter="\t") if r["verdict"] != "error"}
    new = not args.out.exists()
    with gpu_room(args.out.parent / "gpu-models.tmp", args.url, args.model):
        with args.out.open("a") as out:
            if new:
                out.write("source\ttitle\tverdict\treason\tseconds\n")
            for b in books:
                if b["source"] in done:
                    continue
                t0 = time.perf_counter()
                r = ask(args.url, args.model, sheets / b["sheet"], args.timeout)
                dt = time.perf_counter() - t0
                reason = str(r.get("reason", "")).replace("\t", " ").replace("\n", " ")
                out.write(f"{b['source']}\t{b['title']}\t{r['verdict']}\t{reason}\t{dt:.1f}\n")
                out.flush()
                print(f"{r['verdict']:6} {dt:5.1f}s  {b['title']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
