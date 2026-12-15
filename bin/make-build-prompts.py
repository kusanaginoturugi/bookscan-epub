#!/usr/bin/env python3
"""Write prompts/NN-MACHINE-MODEL-EFFORT.md for every row of data/build-assignments.tsv.

Each file is docs/build-prompt.md's template filled with the row and data/bookscan-catalog.tsv.
usage: bin/make-build-prompts.py
"""
import csv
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
    catalog = {r["source"]: r for r in rows(ROOT / "data/bookscan-catalog.tsv")}
    doc = (ROOT / "docs/build-prompt.md").read_text(encoding="utf-8")
    template = doc.split("````markdown\n", 1)[1].rsplit("````", 1)[0]
    out = ROOT / "prompts"
    out.mkdir(exist_ok=True)
    for row in rows(ROOT / "data/build-assignments.tsv"):
        book = catalog[row["source"]]
        text = template
        if not book["translator"]:
            text = text.replace("- 訳者：{訳者}\n", "")
        if not book["series"]:
            text = text.replace("- 出版：{叢書}\n", "")
        for key, value in {
            "{書名}": row["title"], "{著者}": book["author"], "{訳者}": book["translator"],
            "{叢書}": book["series"], "{ページ数}": row["pages"], "{source}": row["source"],
            "{slug}": row["slug"], "{AGENT}": AGENTS[row["agent"]],
            "{MODEL}": model_label(row["agent"], row["model"], row["effort"]),
        }.items():
            text = text.replace(key, value)
        assert "{" not in text, (row["order"], text[text.index("{"):][:40])
        (out / prompt_name(row)).write_text(text, encoding="utf-8")
        print(prompt_name(row))


if __name__ == "__main__":
    main()
