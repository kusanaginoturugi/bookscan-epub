#!/usr/bin/env python3
"""Run the judge-bench tasks through an OpenAI-compatible vision endpoint.

Sends each task's line and zoom crops with the two readings (A/B) and asks
which matches the print. Asks twice with A/B swapped, like the production
judge, and records both answers; `answer` is the letter only when the two
agree, else S (split). Resumable: tasks already in the output are skipped.

Usage: judge-bench-run.py --out work/judge-bench/answers/gemma.tsv [--url URL] [--model NAME]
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
TASKS = ROOT / "work/judge-bench/tasks.tsv"

PROMPT = """縦書きの本をスキャンした画像です。1枚目はその行の切り抜き、2枚目は問題の文字のあたりの拡大です。
OCRの読みが「{left}【?】{right}」の【?】の部分で割れました。候補は次の2つです。
A: {a}
B: {b}
文脈で自然な方ではなく、印刷された字形に合う方を選んでください。どちらも違えば N。
答えは A、B、N のどれか1文字だけを返してください。"""


def b64(path: str) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def ask(url: str, model: str, t: dict, a: str, b: str, timeout: int) -> str:
    body = {
        "model": model,
        "temperature": 0,
        "max_tokens": 8,
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": b64(t["image_line"])}},
            {"type": "image_url", "image_url": {"url": b64(t["image_zoom"])}},
            {"type": "text", "text": PROMPT.format(left=t["left"], right=t["right"], a=a, b=b)},
        ]}],
    }
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        text = json.load(res)["choices"][0]["message"]["content"]
    m = re.search(r"[ABN]", text.upper())
    return m.group(0) if m else "?"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--model", default="dahara1/gemma-4-12B-it-qat-UD-japanese-imatrix:Q4_K_XL")
    ap.add_argument("--timeout", type=int, default=300)
    args = ap.parse_args()

    with TASKS.open() as f:
        tasks = list(csv.DictReader(f, delimiter="\t"))
    done = set()
    if args.out.exists():
        with args.out.open() as f:
            done = {r["qid"] for r in csv.DictReader(f, delimiter="\t")}
    new = not args.out.exists()
    flip = {"A": "B", "B": "A", "N": "N"}
    with gpu_room(args.out.parent / "gpu-models.tmp", args.url, args.model):
        with args.out.open("a") as out:
            if new:
                out.write("qid\tanswer\tnote\n")
            for t in tasks:
                if t["qid"] in done:
                    continue
                t0 = time.perf_counter()
                first = ask(args.url, args.model, t, t["a"], t["b"], args.timeout)
                second = flip.get(ask(args.url, args.model, t, t["b"], t["a"], args.timeout), "?")
                answer = first if first == second else "S"
                dt = time.perf_counter() - t0
                out.write(f"{t['qid']}\t{answer}\t{first}/{second} {dt:.1f}s\n")
                out.flush()
                print(f"{t['qid']} {answer} ({first}/{second}) {dt:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
