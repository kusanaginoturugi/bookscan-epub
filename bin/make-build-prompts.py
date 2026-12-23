#!/usr/bin/env python3
"""Write prompts/NN-MACHINE-MODEL-EFFORT.md for every row of data/build-assignments.tsv.

Each file is docs/build-prompt.md's template filled with the row and data/bookscan-catalog.tsv.
usage: bin/make-build-prompts.py
"""
import argparse
import csv
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = {"claude": "Claude Code", "agy": "Antigravity CLI", "codex": "Codex CLI"}
NAMES = {
    "claude-opus-5-5": "Claude Opus 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
    "claude-haiku-5-5": "Claude Haiku 5.5",
    "gemini-4-neon": "Gemini 4 Neon",
    "gemini-4-hydrogen": "Gemini 4 Hydrogen",
    "gpt-6.1-terra": "gpt-6.1-terra",
    "gpt-6-luna": "gpt-6-luna",
    "gpt-6.2-sol": "gpt-6.2-sol",
    "gemini-helium": "Gemini Helium",
}


def rows(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader((l for l in f if not l.startswith("#")), delimiter="\t"))


def model_label(agent, model, effort):
    name = NAMES[model]
    if effort in ("", "-"):
        return name
    if agent == "agy":
        return f"{name} ({'XHigh' if effort == 'xhigh' else effort.capitalize()})"
    if agent == "codex":
        return f"{name}（reasoning effort: {effort}）"
    return f"{name}（effort: {effort}）"


def prompt_name(row):
    n = row["order"]
    n = n.zfill(3) if n[-1].isalpha() else n.zfill(2)
    parts = [n, row["machine"], row["model"]]
    if row["effort"] not in ("", "-"):
        parts.append(row["effort"])
    return "-".join(parts) + ".md"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench-row", nargs=2, metavar=("TSV", "ORDER"))
    args = parser.parse_args()
    catalog = {r["source"]: r for r in rows(ROOT / "data/bookscan-catalog.tsv")}
    doc = (ROOT / "docs/build-prompt.md").read_text(encoding="utf-8")
    template = doc.split("````markdown\n", 1)[1].rsplit("````", 1)[0]
    out = ROOT / "prompts"
    policy = "成果物をGoogle Driveに同期する。"
    if args.bench_row:
        path, order = args.bench_row
        assignments = [r for r in rows(path) if r["order"] == order]
        if len(assignments) != 1:
            parser.error(f"expected one row for {order}")
        root = os.environ["DATA_ROOT"]
        policy = "成果物が指定の DATA_ROOT 内にあることを確認する。"
        template = (
            f"この作業では DATA_ROOT={root} を全コマンドで維持する。\n"
            "work/・output/・review/ はすべて DATA_ROOT 配下を使う。通常の作業領域や"
            "共有台帳・コードは変更しない。Git 操作と Drive 同期は禁止。"
            "リポジトリの通常の運用手順よりこの指定を優先する。\n"
            "DATA_ROOT 配下の work/ が空なのは正常で、パイプラインを最初から実行して作る。"
            "通常の work/ に同じ本の別の版があっても、それは比較用なので見ずに進める。\n\n"
            + template.replace("work/epub/", f"{root}/work/epub/")
        )
        # A bench may add its own words to every prompt (data/bench/NAME/prompt-note.md).
        note = Path(path).parent / "prompt-note.md"
        if note.exists():
            head, sep, rest = template.partition("\n\n")
            template = head + "\n" + note.read_text(encoding="utf-8").strip() + sep + rest
    else:
        out.mkdir(exist_ok=True)
        assignments = rows(ROOT / "data/build-assignments.tsv")
    for row in assignments:
        book = catalog[row["source"]]
        text = template
        if not book["translator"]:
            text = text.replace("- 訳者：{訳者}\n", "")
        if not book["series"]:
            text = text.replace("- 出版：{叢書}\n", "")
        for key, value in {
            "{保存方針}": policy,
            "{書名}": row["title"], "{著者}": book["author"], "{訳者}": book["translator"],
            "{叢書}": book["series"], "{ページ数}": row["pages"], "{source}": row["source"],
            "{slug}": row["slug"], "{AGENT}": AGENTS[row["agent"]],
            "{MODEL}": model_label(row["agent"], row["model"], row["effort"]),
        }.items():
            text = text.replace(key, value)
        assert "{" not in text, (row["order"], text[text.index("{"):][:40])
        if args.bench_row:
            print(text, end="")
            return
        (out / prompt_name(row)).write_text(text, encoding="utf-8")
        print(prompt_name(row))


if __name__ == "__main__":
    main()
