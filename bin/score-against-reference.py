#!/usr/bin/env python3
"""Score Aozora-style texts against a reference text of the same book.

usage: score-against-reference.py --from FIRST --to LAST REF.txt NAME=TEXT.txt ...

Both sides are cut to the body, from the sentence FIRST to the sentence LAST, stripped of
［＃…］ notes, ｜ and whitespace. Reported per text:
  folds   dashes, old/new kanji forms, ヵ/カ, Ⅹ/Ｘ count as equal (FOLD)
  cer     character error rate of the ruby-free body (edit distance / ref chars)
  sub/del/ins  approximate edit counts (from GNU diff on one char per line)
  para    paragraph F1: body lines that match a reference line exactly
  ruby    ruby F1 over (base, reading) pairs, small kana folded
"""
import argparse, os, re, subprocess, sys, tempfile
from collections import Counter

RUBY = re.compile(r"｜?([^｜《》\s]+?)《([^》]+)》")
SMALL = str.maketrans("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ", "あいうえおつやゆよわアイウエオツヤユヨワカケ")


def body(path, FIRST, LAST):
    t = open(path, encoding="utf-8").read()
    a = t.find(FIRST)
    b = t.rfind(LAST)
    if a < 0:
        sys.exit(f"{path}: body start not found")
    # a text that lost the last pages keeps all it has; the rest counts as deleted
    t = t[a:b + len(LAST)] if b > a else t[a:]
    return re.sub(r"［＃[^］]*］", "", t)


def rubies(t):
    # base kanji only: drop any kana run the regex swallowed before the base
    out = Counter()
    for base, read in RUBY.findall(t):
        base = re.sub(r"^.*[ぁ-んァ-ヶー、。「」！？…](?=[^ぁ-んァ-ヶー、。「」！？…]+$)", "", base)
        out[(base, read.translate(SMALL))] += 1
    return out


# Spellings the two editions may write differently without either being wrong:
# dashes (── / — / ―), old and new kanji forms, ヵ for カ, roman Ⅹ for Ｘ.
FOLD = str.maketrans("摑嚙輛蠟頰塡ヵⅩ", "掴噛輌蝋頬填カＸ")
DASH = re.compile(r"[─—―]+")


def plain(t):
    t = RUBY.sub(r"\1", t).replace("｜", "")
    return DASH.sub("—", t).translate(FOLD)


def lines(t):
    return [re.sub(r"\s", "", l) for l in plain(t).splitlines() if l.strip()]


def edits(a, b):
    with tempfile.TemporaryDirectory() as d:
        pa, pb = os.path.join(d, "a"), os.path.join(d, "b")
        open(pa, "w").write("\n".join(a) + "\n")
        open(pb, "w").write("\n".join(b) + "\n")
        out = subprocess.run(["diff", pa, pb], capture_output=True, text=True).stdout
    sub = dele = ins = 0
    for h in re.finditer(r"^(\d+)(?:,(\d+))?([acd])(\d+)(?:,(\d+))?$", out, re.M):
        l1, l2, op, r1, r2 = h.groups()
        n1 = int(l2 or l1) - int(l1) + 1 if op != "a" else 0
        n2 = int(r2 or r1) - int(r1) + 1 if op != "d" else 0
        s = min(n1, n2)
        sub += s; dele += n1 - s; ins += n2 - s
    return sub, dele, ins


def f1(ref, got):
    hit = sum((ref & got).values())
    p = hit / max(sum(got.values()), 1); r = hit / max(sum(ref.values()), 1)
    return 2 * p * r / max(p + r, 1e-9)


def main():
    ap = argparse.ArgumentParser(description="score texts against a reference text")
    ap.add_argument("--from", dest="first", required=True, help="first body sentence")
    ap.add_argument("--to", dest="last", required=True, help="last body sentence")
    ap.add_argument("ref")
    ap.add_argument("texts", nargs="+", metavar="NAME=TEXT")
    args = ap.parse_args()
    ref = body(args.ref, args.first, args.last)
    rl = lines(ref); rc = list("".join(rl)); rr = rubies(ref)
    print("name\tcer%\tsub\tdel\tins\tpara_f1\truby_f1\truby_n")
    for arg in args.texts:
        name, path = arg.split("=", 1)
        t = body(path, args.first, args.last)
        gl = lines(t)
        s, d, i = edits(rc, list("".join(gl)))
        pf = f1(Counter(rl), Counter(gl))
        gr = rubies(t)
        print(f"{name}\t{100*(s+d+i)/len(rc):.3f}\t{s}\t{d}\t{i}\t{pf:.3f}\t{f1(rr, gr):.3f}\t{sum(gr.values())}/{sum(rr.values())}")


if __name__ == "__main__":
    main()
