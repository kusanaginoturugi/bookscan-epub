#!/usr/bin/env python3
"""Build a blind benchmark set from human-settled OCR disagreements.

For a book whose judge review page (review/SLUG-judge/) and human verdicts
(work/searchable/SLUG/judge-human.tsv) both exist, take every hunk the human
settled as `ndl` or `yomitoku` and write a task for a vision model: the line
and zoom crops plus the two readings as A/B in a seeded random order, with no
engine names and no earlier LLM answers. The answer key stays in a separate
file so the task file can be handed to a model as is.

Usage: judge-bench-dataset.py SLUG [SLUG ...] [--out work/judge-bench]
Writes OUT/tasks.tsv (qid, slug, page, image_line, image_zoom, left, a, b,
right) and OUT/key.tsv (qid, slug, id, gold, gold_letter).
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_items(slug: str) -> list[dict]:
    html = (ROOT / f"review/{slug}-judge/index.html").read_text()
    m = re.search(r"const ITEMS = (\[.*?\]);\n", html, re.S)
    if not m:
        raise SystemExit(f"no ITEMS in review/{slug}-judge/index.html")
    return json.loads(m.group(1))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slugs", nargs="+")
    ap.add_argument("--out", type=Path, default=ROOT / "work/judge-bench")
    ap.add_argument("--seed", type=int, default=20261203)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    args.out.mkdir(parents=True, exist_ok=True)

    tasks, keys = [], []
    for slug in args.slugs:
        items = load_items(slug)
        index = {it["id"]: n for n, it in enumerate(items)}
        with (ROOT / f"work/searchable/{slug}/judge-human.tsv").open() as f:
            human = list(csv.DictReader(f, delimiter="\t"))
        img = ROOT / f"review/{slug}-judge/img"
        for h in human:
            if h["verdict"] not in ("ndl", "yomitoku") or h["id"] not in index:
                continue
            n = index[h["id"]]
            it = items[n]
            ndl, yomi = it["from"], it["yomitoku"]
            if ndl == yomi or not (img / f"{n}-line.jpg").exists():
                continue
            swap = rng.random() < 0.5
            a, b = (yomi, ndl) if swap else (ndl, yomi)
            gold_text = ndl if h["verdict"] == "ndl" else yomi
            qid = f"q{len(tasks) + 1:03d}"
            tasks.append([qid, slug, str(it["page"]), str(img / f"{n}-line.jpg"),
                          str(img / f"{n}-zoom.jpg"), it["left"], a, b, it["right"]])
            keys.append([qid, slug, h["id"], h["verdict"], "A" if gold_text == a else "B"])

    with (args.out / "tasks.tsv").open("w") as f:
        f.write("qid\tslug\tpage\timage_line\timage_zoom\tleft\ta\tb\tright\n")
        for t in tasks:
            f.write("\t".join(t) + "\n")
    with (args.out / "key.tsv").open("w") as f:
        f.write("qid\tslug\tid\tgold\tgold_letter\n")
        for k in keys:
            f.write("\t".join(k) + "\n")
    print(f"{len(tasks)} tasks -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
