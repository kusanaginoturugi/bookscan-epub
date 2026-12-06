#!/usr/bin/env python3
"""Settle a ruby review page (bin/audit-ruby.py) with Claude instead of a person.

Cuts each item's crop out of review/SLUG-ruby/index.html, asks `claude -p` (Sonnet by
default, several runs in parallel) for the printed base and ruby, and writes the answers
as ruby-human.tsv rows (keep / fix / custom / drop). Verdicts already in the output for
an id are kept. Prints the answers that change dakuten or handakuten, or turn hiragana
へ into katakana ヘ: Sonnet gets those wrong most, so look at them in the crops.

On past human verdicts Sonnet matched 87.3% (work/judge-bench/ruby/).

usage: claude-ruby-audit.py SLUG [--parts 3] [--model sonnet]
"""

import argparse
import base64
import csv
import html
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'bin'))
from text_layer_utils import normalize_ruby  # noqa: E402

PROMPT = """日本語の縦書きの本をスキャンして、OCRとローカルLLMでルビ（振り仮名）を取り出した。その検算をしてほしい。
{tasks} の各行（1問）について、画像（image：ルビのあたりの切り抜き）を必ず Read で開いて見て、印刷されているとおりの「親文字」と「ルビ」を答えて。

列の意味：
- snippet：ルビのあたりの本文（OCRなので参考程度）
- base / ruby：今入っている親文字とルビ
- raw_ocr_ruby：ルビの行をOCRで読んだ生の文字（参考。ゴミが混じることがある）
- proposal_base / proposal_ruby：ローカルLLMの直し案（正しいとは限らない）

決まり：
- ルビは印刷どおりに書く。一般的な読みや辞書の読みに直さない（当て字・熟字訓・表外訓もそのまま）。
- ひらがなとカタカナも印刷どおり（ひらがなのルビをカタカナにしない、その逆もしない）。「へ」と「ヘ」は形が同じなので、前後の仮名に合わせる。
- 小書きの仮名（ぁぃぅぇぉっゃゅょゎ・ァィゥェォッャュョヮヵヶ）は使わず、大きい仮名で書く（例：きょう→きよう、フィギュア→フイギユア）。この本の組みはもともとそうなっていることが多い。
- 濁点と半濁点（ば／ぱ、ぼ／ぽ、ブ／プ など）は取り違えやすい。拡大して丸か点かを確かめる。
- 親文字は、ルビが掛かっている字だけ。送り仮名や、隣の助詞・漢字は含めない（例：「瞬き」に「まばた」なら 瞬 / まばた）。熟語全体に掛かるルビなら熟語全体を親文字にする。
- 親文字は snippet の中の連続した文字列から選ぶ。
- 画像のそれがルビではない（汚れ、傍点、ほかの行の文字など）なら DROP。

答えは {out} に、ヘッダー行 qid<TAB>base<TAB>ruby<TAB>note のTSVで全問ぶん書く。DROP のときは base に DROP と書き、ruby は空にする。note は短い理由（任意）。
"""
COLS = ['qid', 'image', 'snippet', 'base', 'ruby', 'raw_ocr_ruby', 'proposal_base', 'proposal_ruby']


def strip_marks(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text) if c not in '゙゚')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('slug')
    parser.add_argument('--parts', type=int, default=3)
    parser.add_argument('--model', default='sonnet')
    args = parser.parse_args()

    page = (ROOT / f'review/{args.slug}-ruby/index.html').read_text()
    items = json.loads(re.search(r'const ITEMS = (\[.*?\]);\n', page, re.S).group(1))
    human_path = ROOT / f'work/epub/{args.slug}/ruby-human.tsv'
    done = {}
    if human_path.exists():
        done = {r['id']: r for r in csv.DictReader(human_path.open(newline=''), delimiter='\t')}
    work = ROOT / f'work/judge/{args.slug}-ruby-{args.model}'
    (work / 'img').mkdir(parents=True, exist_ok=True)

    tasks = []
    for i, it in enumerate(items):
        if it['id'] in done:
            continue
        start = page.find(f'<section id="s{i}"')
        sec = page[start:page.find('</section>', start)]
        qid = f'r{i + 1:03d}'
        image = work / 'img' / f'{qid}.jpg'
        image.write_bytes(base64.b64decode(re.search(r'base64,([A-Za-z0-9+/=]+)', sec).group(1)))
        raw = html.unescape(re.search(r'元OCR: <code>(.*?)</code>', sec).group(1))
        snippet = html.unescape(re.search(r'スニペット: (.*?)</p>', sec).group(1))
        tasks.append({'qid': qid, 'image': str(image), 'snippet': snippet, 'base': it['base'], 'ruby': it['ruby'],
                      'raw_ocr_ruby': raw, 'proposal_base': it['new_base'] or '',
                      'proposal_ruby': it['new_ruby'] or '', 'id': it['id']})
    print(f'{args.slug}: {len(items)} items, {len(tasks)} to ask', flush=True)
    if not tasks:
        return

    runs = []
    parts = max(1, min(args.parts, len(tasks)))
    for n in range(parts):
        chunk = tasks[n::parts]
        part, out = work / f'part{n}.tsv', work / f'answers{n}.tsv'
        with part.open('w', newline='') as handle:
            writer = csv.DictWriter(handle, COLS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
            writer.writeheader()
            for t in chunk:
                writer.writerow({k: str(v).replace('\t', ' ') for k, v in t.items()})
        log = (work / f'claude{n}.log').open('w')
        runs.append(subprocess.Popen(['claude', '-p', '--model', args.model, '--allowedTools', 'Read,Write'],
                                     stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, text=True))
        runs[-1].stdin.write(PROMPT.format(tasks=part, out=out))
        runs[-1].stdin.close()
    for run in runs:
        run.wait()

    answers = {}
    for n in range(parts):
        out = work / f'answers{n}.tsv'
        if out.exists():
            for r in csv.DictReader(out.open(newline=''), delimiter='\t'):
                answers[r['qid']] = r
    rows, check, missing = [], [], []
    for t in tasks:
        a = answers.get(t['qid'])
        if not a:
            missing.append(t['qid'])
            continue
        page_no, line_id = t['id'].split(':')[:2]
        base, ruby = a['base'].strip(), normalize_ruby((a['ruby'] or '').strip())
        if base == 'DROP':
            choice, base, ruby = 'drop', t['base'], t['ruby']
        elif (base, ruby) == (t['base'], normalize_ruby(t['ruby'])):
            choice = 'keep'
        elif (base, ruby) == (t['proposal_base'], normalize_ruby(t['proposal_ruby'])):
            choice = 'fix'
        else:
            choice = 'custom'
        rows.append({'id': t['id'], 'page': page_no, 'line_id': line_id, 'choice': choice, 'base': base, 'ruby': ruby})
        raw = normalize_ruby(t['raw_ocr_ruby'])
        if choice != 'drop' and ((strip_marks(ruby) == strip_marks(raw) and ruby != raw) or ('ヘ' in ruby and 'ヘ' not in raw)):
            check.append(f"{t['qid']} {t['id']} {t['base']}《{raw}》 -> {base}《{ruby}》 {(a.get('note') or '')[:40]}")

    exists = human_path.exists()
    with human_path.open('a', newline='') as handle:
        writer = csv.DictWriter(handle, ['id', 'page', 'line_id', 'choice', 'base', 'ruby'],
                                delimiter='\t', lineterminator='\n')
        if not exists:
            writer.writeheader()
        writer.writerows(rows)
    counts = {c: sum(r['choice'] == c for r in rows) for c in ('keep', 'fix', 'custom', 'drop')}
    print(f'{args.slug}: {len(rows)} verdicts {counts} -> {human_path}')
    if missing:
        print(f'{args.slug}: no answer for {len(missing)}: {" ".join(missing)} (run again to ask them)')
    for line in check:
        print(f'check: {line}')


if __name__ == '__main__':
    main()
