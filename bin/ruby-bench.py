#!/usr/bin/env python3
"""How well can a local vision LLM check a ruby? A benchmark on the places
claude-ruby-index.py asked the cloud models about.

make: picks places where Sonnet and Gemini Hydrogen gave the same answer (that answer is
      the gold) from three kinds: the machine's ruby was right (kept), it was wrong
      (changed), and the box held no ruby (drop). Writes work/ruby-bench/SLUG/tasks.tsv.
run:  asks an OpenAI-compatible endpoint (llama-server with --mmproj) one place at a time,
      with the crop and the same rules the cloud models had. Resumable.
score: right / wrong / unsure per kind for each answers file, and seconds per place.

usage: ruby-bench.py make SLUG [--kept 80 --changed 80 --drop 40]
       ruby-bench.py run SLUG --model NAME [--url http://127.0.0.1:8097/v1] [--variant full|blind|verify|read] [--scale 3] [--think] [--limit N]
       ruby-bench.py score SLUG
"""

import argparse
import base64
import csv
import importlib.util
import json
import random
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('cri', ROOT / 'bin/claude-ruby-index.py')
cri = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cri)
load_tsv, machine_pair, parse, same_form = cri.load_tsv, cri.machine_pair, cri.parse, cri.same_form
normalize_ruby = cri.normalize_ruby

COLS = ['id', 'kind', 'gold', 'image', 'line', 'now', 'raw_ocr', 'same_base']
PROMPT = """日本語の縦書きの本をスキャンして、OCRと辞書でルビ（振り仮名）を付けた。その検算をしてほしい。
画像はルビのあたりの切り抜きで、赤い枠が調べるルビの塊。印刷されているとおりの「親文字」と「ルビ」を答えて。

- line（その行の本文。OCRなので、まれに誤りがある）：{line}
- now（今付けているルビ。正しいとは限らない）：{now}
- raw_ocr（赤い枠の中をOCRで読んだ生の文字。参考）：{raw_ocr}
- same_base（この本で同じ親文字に付いているほかのルビと回数。参考）：{same_base}

決まり：
- ルビは印刷どおりに書く。辞書の読みに直さない（当て字・熟字訓・表外訓もそのまま）。ひらがなとカタカナも印刷どおり。
- 小書きの仮名（ゃゅょっ、ャュョッ、ィ など）は使わず、大きい仮名で書く（きょう→きよう、ディ→デイ）。
- 濁点と半濁点（ば／ぱ、ブ／プ など）は丸か点かを確かめる。
- 親文字は、ルビが掛かっている字だけ。送り仮名や隣の助詞は含めない（「瞬き」に「まばた」なら 瞬《まばた》）。熟語全体に掛かるルビなら熟語全体。
- 親文字は line の中の連続した文字列から選ぶ。
- 赤い枠の中身がルビの一部だけなら、そのルビ全体を答える。
- 赤い枠の中がルビではない（汚れ、傍点、記号、隣の行の字）、または空なら DROP。
- 判断できないときは UNSURE。

答えは1行だけ。「親文字《ルビ》」か DROP か UNSURE のどれかを書き、ほかには何も書かないで。"""


PROMPT_BLIND = """日本語の縦書きの本をスキャンした画像の切り抜き。赤い枠の中に、本文の漢字に付いたルビ（振り仮名）がある。
その行の本文（OCR、まれに誤りがある）：{line}

赤い枠のルビと、そのルビが掛かっている親文字を、印刷どおりに答えて。
- ルビは見えるとおりに書く（ひらがな・カタカナも印刷どおり。小書きの仮名は大きい仮名で書く）。
- 親文字は、ルビが掛かっている漢字だけ（送り仮名や助詞は含めない）。本文の中の連続した文字列から選ぶ。
- 赤い枠の中がルビでなければ DROP、読めなければ UNSURE。

答えは1行だけ。「親文字《ルビ》」か DROP か UNSURE のどれかを書き、ほかには何も書かないで。"""
PROMPT_VERIFY = """日本語の縦書きの本をスキャンした画像の切り抜き。赤い枠の中に、本文の漢字に付いたルビ（振り仮名）がある。
その行の本文（OCR、まれに誤りがある）：{line}
OCRと辞書で付けたルビ：{now}

この「親文字《ルビ》」は、画像に印刷されているとおりか確かめて。
- ルビの仮名が1字でも違う（濁点・半濁点、ひらがなとカタカナの違いを含む。小書きと大きい仮名の違いは問わない）なら NG。
- 親文字の範囲が違う（ルビが掛かっている字より多い・少ない）なら NG。
- 赤い枠の中がルビでないなら NG。
- すべて合っていれば OK。

答えは OK か NG の1語だけ。"""
PROMPT_READ = """日本語の縦書きの本をスキャンした画像の切り抜き。赤い枠の中に、縦に並んだ小さな仮名（ルビ）がある。
赤い枠の中の仮名を、上から順に、見えるとおりに書き写して。
- 辞書の読みや自然な読みに直さない。ひらがな・カタカナ、濁点・半濁点も見えるとおり。
- 小さい「ゃゅょっ」なども、印刷が大きい仮名ならそのまま大きい仮名で書く。
- 赤い枠の中が仮名でなければ DROP、読めなければ UNSURE。

答えは仮名だけを1行で。"""
VARIANTS = {'full': PROMPT, 'blind': PROMPT_BLIND, 'verify': PROMPT_VERIFY, 'read': PROMPT_READ}


def bench_dir(slug):
    return ROOT / 'work/ruby-bench' / slug


def make(args):
    slug = args.slug
    epub = ROOT / 'work/epub' / slug
    review = ROOT / f'review/{slug}-ruby-index'
    rows = {r['id']: r for r in load_tsv(epub / 'ruby-aligned.tsv')}
    lines = {(r['page'], r['line_id']): r['final'] for r in load_tsv(ROOT / f'work/searchable/{slug}/lines.tsv')}
    by_base = {}
    for r in rows.values():
        p = machine_pair(r)
        if p:
            by_base.setdefault(p[0], {}).setdefault(p[1], 0)
            by_base[p[0]][p[1]] += 1
    judge = ROOT / 'work/judge'
    a = {r['id']: parse(r['answer']) for r in load_tsv(judge / f'{slug}-index-sonnet/answers.tsv')}
    b = {r['id']: parse(r['answer']) for r in load_tsv(judge / f'{slug}-index-gemini-4-hydrogen-medium/answers.tsv')}
    kinds = {'kept': [], 'changed': [], 'drop': []}
    for pid in sorted(set(a) & set(b)):
        x, y = a[pid], b[pid]
        if pid not in rows or x in (None, 'UNSURE') or not same_form(x, y):
            continue
        crop = review / 'crops' / (pid.replace(':', '_').replace('+', 'p') + '.jpg')
        if not crop.exists():
            continue
        r = rows[pid]
        mine = machine_pair(r)
        kind = 'drop' if x == 'DROP' else ('kept' if same_form(x, mine) else 'changed')
        base = mine[0] if mine else ''
        others = ', '.join(f'{base}《{k}》×{n}' for k, n in sorted(by_base.get(base, {}).items(), key=lambda kv: -kv[1])[:4]) if base else ''
        kinds[kind].append({'id': pid, 'kind': kind, 'gold': x if x == 'DROP' else f'{x[0]}《{x[1]}》',
                            'image': str(crop.relative_to(ROOT)), 'line': lines.get((r['page'], r['line_id']), ''),
                            'now': f'{mine[0]}《{mine[1]}》' if mine else '（なし）',
                            'raw_ocr': r.get('raw_ruby', ''), 'same_base': others})
    rnd = random.Random(1)
    tasks = []
    for kind, n in (('kept', args.kept), ('changed', args.changed), ('drop', args.drop)):
        rnd.shuffle(kinds[kind])
        tasks += kinds[kind][:n]
        print(f'{kind}: {len(kinds[kind])} places, {min(n, len(kinds[kind]))} taken')
    out = bench_dir(slug) / 'tasks.tsv'
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', newline='') as f:
        w = csv.DictWriter(f, COLS, delimiter='\t', lineterminator='\n')
        w.writeheader()
        w.writerows(tasks)
    print(f'{len(tasks)} tasks -> {out}')


def image_url(path, scale):
    if scale == 1:
        data = path.read_bytes()
    else:
        from io import BytesIO
        from PIL import Image
        im = Image.open(path)
        buf = BytesIO()
        im.resize((im.width * scale, im.height * scale), Image.LANCZOS).save(buf, 'JPEG', quality=92)
        data = buf.getvalue()
    return 'data:image/jpeg;base64,' + base64.b64encode(data).decode()


def ask(url, model, t, timeout, variant='full', think=False, scale=1):
    img = image_url(ROOT / t['image'], scale)
    body = {'model': model, 'temperature': 0, 'max_tokens': 4096 if think else 96,
            'chat_template_kwargs': {'enable_thinking': think},
            'messages': [{'role': 'user', 'content': [
                {'type': 'image_url', 'image_url': {'url': img}},
                {'type': 'text', 'text': VARIANTS[variant].format(**{k: t[k] or '（なし）' for k in ('line', 'now', 'raw_ocr', 'same_base')})}]}]}
    req = urllib.request.Request(url.rstrip('/') + '/chat/completions', json.dumps(body).encode(),
                                 {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        from bookscan.usage import read_reply
        return read_reply(resp, url, model)['choices'][0]['message']['content'] or ''


def clean(text, variant='full'):
    """The answer line out of a reply: the first 親文字《ルビ》, DROP or UNSURE (OK or NG)."""
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.S)
    if variant == 'read':
        m = re.search(r'DROP|UNSURE|[ぁ-ゖァ-ヺー・]+', text)
        return m.group(0) if m else 'UNSURE'
    if variant == 'verify':
        m = re.search(r'\b(OK|NG)\b', text)
        return m.group(1) if m else 'UNSURE'
    m = re.search(r'[^\s「『（《》:：]+《[^《》\n]+》|DROP|UNSURE', text)
    return m.group(0) if m else 'UNSURE'


def run(args):
    d = bench_dir(args.slug)
    tasks = load_tsv(d / 'tasks.tsv')[:args.limit or None]
    name = cri.dir_name(args.name or args.model) + ('' if args.variant == 'full' else '.' + args.variant) + ('.think' if args.think else '') + (f'.x{args.scale}' if args.scale > 1 else '')
    out = d / f'answers-{name}.tsv'
    done = {r['id'] for r in load_tsv(out)} if out.exists() else set()
    new = not out.exists()
    with out.open('a', newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        if new:
            w.writerow(['id', 'answer', 'seconds', 'raw'])
        for i, t in enumerate(tasks):
            if t['id'] in done:
                continue
            t0 = time.time()
            try:
                raw = ask(args.url, args.model, t, args.timeout, args.variant, args.think, args.scale)
            except Exception as e:      # a place the server could not answer counts as UNSURE
                raw = f'ERROR {e}'
            sec = time.time() - t0
            w.writerow([t['id'], clean(raw, args.variant), f'{sec:.1f}', raw.replace('\t', ' ').replace('\n', ' ')[:200]])
            f.flush()
            if i % 20 == 0:
                print(f'  {i + 1}/{len(tasks)} {sec:.1f}s {clean(raw, args.variant)}', flush=True)
    print(f'-> {out}')


def score(args):
    d = bench_dir(args.slug)
    tasks = {t['id']: t for t in load_tsv(d / 'tasks.tsv')}
    print(f'{"model":40} {"all":>6} {"kept":>9} {"changed":>9} {"drop":>9}  unsure  s/place')
    for path in sorted(d.glob('answers-*.tsv')):
        got = load_tsv(path)
        n = {'kept': [0, 0], 'changed': [0, 0], 'drop': [0, 0]}
        unsure, secs = 0, []
        for g in got:
            t = tasks.get(g['id'])
            if not t:
                continue
            n[t['kind']][1] += 1
            if g['answer'] in ('OK', 'NG'):      # verify: is the machine's ruby right?
                n[t['kind']][0] += (g['answer'] == 'OK') == (t['kind'] == 'kept')
                secs.append(float(g['seconds']))
                continue
            gold = parse(t['gold'])
            if '.read' in path.stem:          # read: the kana in the box only
                ans = g['answer']
                if ans in ('DROP', 'UNSURE'):
                    unsure += ans == 'UNSURE'
                    n[t['kind']][0] += ans == gold
                else:
                    n[t['kind']][0] += isinstance(gold, tuple) and normalize_ruby(ans) == gold[1].replace('・', '') or \
                        isinstance(gold, tuple) and normalize_ruby(ans) == gold[1]
                secs.append(float(g['seconds']))
                continue
            ans = parse(g['answer'])
            if ans == 'UNSURE' or ans is None:
                unsure += 1
            elif same_form(ans, gold):
                n[t['kind']][0] += 1
            secs.append(float(g['seconds']))
        right = sum(v[0] for v in n.values())
        total = sum(v[1] for v in n.values())
        cell = lambda v: f'{v[0]}/{v[1]}'
        print(f'{path.stem[8:]:40} {100 * right / max(total, 1):5.1f}% {cell(n["kept"]):>9} {cell(n["changed"]):>9} '
              f'{cell(n["drop"]):>9}  {unsure:6}  {sum(secs) / max(len(secs), 1):.1f}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('make')
    p.add_argument('slug')
    p.add_argument('--kept', type=int, default=80)
    p.add_argument('--changed', type=int, default=80)
    p.add_argument('--drop', type=int, default=40)
    p = sub.add_parser('run')
    p.add_argument('slug')
    p.add_argument('--model', required=True, help='model name sent to the server')
    p.add_argument('--name', help='name for the answers file (default: --model)')
    p.add_argument('--url', default='http://127.0.0.1:8097/v1')
    p.add_argument('--limit', type=int)
    p.add_argument('--timeout', type=int, default=300)
    p.add_argument('--variant', choices=list(VARIANTS), default='full',
                   help='full: the cloud rules with the machine ruby; blind: read the ruby with no hint; '
                        'verify: say OK or NG to the machine ruby')
    p.add_argument('--think', action='store_true', help='let the model think first')
    p.add_argument('--scale', type=int, default=1, help='enlarge the crop this many times')
    p = sub.add_parser('score')
    p.add_argument('slug')
    args = parser.parse_args()
    {'make': make, 'run': run, 'score': score}[args.cmd](args)


if __name__ == '__main__':
    main()
