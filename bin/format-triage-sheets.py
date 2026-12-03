#!/usr/bin/env python3
"""Render a contact sheet of sample pages per book for EPUB/PDF triage.

Each book gets one PNG: N pages spread evenly over the body (skipping the
first and last few percent, where covers and ads sit), tiled in a grid at a
resolution where layout, illustrations, tables and code blocks are visible.
A vision model then decides whether the book suits reflowable EPUB or should
stay a fixed-layout PDF (see docs/progress.md, 2026-12-03).

Usage: format-triage-sheets.py [--pages 12] [--cols 6] [--dpi 40] [--out DIR] [SOURCE ...]
"""
from __future__ import annotations

import argparse
import csv
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT / "input/bookscan-downloads"
CATALOG = ROOT / "data/bookscan-catalog.tsv"


def page_count(pdf: Path) -> int:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    raise RuntimeError(f"no page count: {pdf}")


def sample_pages(total: int, n: int) -> list[int]:
    lo, hi = max(1, round(total * 0.05)), max(1, round(total * 0.95))
    if hi - lo + 1 <= n:
        return list(range(lo, hi + 1))
    return [lo + round(i * (hi - lo) / (n - 1)) for i in range(n)]


def render(pdf: Path, page: int, dpi: int, tmp: Path) -> Image.Image:
    base = tmp / f"p{page}"
    subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(page), "-l", str(page),
                    "-singlefile", "-png", str(pdf), str(base)], check=True)
    return Image.open(f"{base}.png").convert("RGB")


def build_sheet(pdf: Path, n: int, cols: int, dpi: int) -> tuple[Image.Image, list[int]]:
    pages = sample_pages(page_count(pdf), n)
    with tempfile.TemporaryDirectory() as td:
        imgs = [render(pdf, p, dpi, Path(td)) for p in pages]
    w = max(i.width for i in imgs)
    h = max(i.height for i in imgs)
    label = 14
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (w + 4), rows * (h + label + 4)), "white")
    draw = ImageDraw.Draw(sheet)
    for k, (img, p) in enumerate(zip(imgs, pages)):
        x = (k % cols) * (w + 4)
        y = (k // cols) * (h + label + 4)
        draw.text((x + 2, y), f"p{p}", fill="black")
        sheet.paste(img, (x, y + label))
    return sheet, pages


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=12)
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--dpi", type=int, default=40)
    ap.add_argument("--out", type=Path, default=ROOT / "work/format-triage/sheets")
    ap.add_argument("sources", nargs="*")
    args = ap.parse_args()

    with CATALOG.open() as f:
        catalog = {r["source"]: r["title"] for r in csv.DictReader(f, delimiter="\t")}
    sources = args.sources or sorted(catalog)
    args.out.mkdir(parents=True, exist_ok=True)
    index = args.out / "index.tsv"
    with index.open("w") as idx:
        idx.write("source\ttitle\tsheet\tpages\n")
        for src in sources:
            pdf = PDF_DIR / src
            if not pdf.exists():
                print(f"skip (missing): {src}")
                continue
            sheet_path = args.out / f"{Path(src).stem}.png"
            sheet, pages = build_sheet(pdf, args.pages, args.cols, args.dpi)
            sheet.save(sheet_path)
            idx.write(f"{src}\t{catalog.get(src, '')}\t{sheet_path.name}\t{','.join(map(str, pages))}\n")
            print(f"{sheet_path.name}  {catalog.get(src, '')}  {sheet.size[0]}x{sheet.size[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
