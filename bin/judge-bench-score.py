#!/usr/bin/env python3
"""Score answer files against the judge-bench key.

Usage: judge-bench-score.py work/judge-bench/key.tsv ANSWERS.tsv [ANSWERS.tsv ...]
Prints accuracy per answer file, accuracy split by the human's verdict
(ndl / yomitoku), and the always-NDL baseline. Lists the misses with -v.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path


def read(path: str) -> list[dict]:
    with open(path) as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "-v"]
    verbose = "-v" in sys.argv
    key = {r["qid"]: r for r in read(args[0])}
    n = len(key)
    ndl = sum(r["gold"] == "ndl" for r in key.values())
    print(f"{'always NDL (baseline)':32} {ndl}/{n} = {ndl / n:.1%}")
    for path in args[1:]:
        ans = {r["qid"]: r["answer"].strip().upper() for r in read(path)}
        ok = {"ndl": [0, 0], "yomitoku": [0, 0]}
        missing = 0
        misses = []
        for qid, k in key.items():
            a = ans.get(qid)
            if a is None:
                missing += 1
            hit = a == k["gold_letter"]
            ok[k["gold"]][0] += hit
            ok[k["gold"]][1] += 1
            if not hit:
                misses.append(f"  {qid} gold={k['gold_letter']}({k['gold']}) got={a}  {k['id']}")
        total = ok["ndl"][0] + ok["yomitoku"][0]
        name = Path(path).stem
        print(f"{name:32} {total}/{n} = {total / n:.1%}   "
              f"NDL正解 {ok['ndl'][0]}/{ok['ndl'][1]}  YomiToku正解 {ok['yomitoku'][0]}/{ok['yomitoku'][1]}"
              + (f"  未回答 {missing}" if missing else ""))
        if verbose:
            print("\n".join(misses))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
