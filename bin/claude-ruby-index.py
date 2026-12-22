#!/usr/bin/env python3
"""Check the rubies of a ruby index page (bin/build-ruby-index.py) with Claude instead of
a person: every place of the groups worth a look, one crop each.

Asks `claude -p` (several runs in parallel) for the printed base and ruby of each place,
given its crop (review/SLUG-ruby-index/crops/), the line, the ruby the ePub prints now
and the rubies the book gives the same base elsewhere. Claude answers the pair, DROP (no
ruby there) or UNSURE. Answers go to work/judge/SLUG-index-MODEL/answers.tsv; places
already answered are not asked again.

--eval scores the answers on the places a person has settled in ruby-human.tsv (ok, fix,
drop), split into places where the person kept the machine's ruby and places where they
changed it. --write puts the answers that change the ruby into ruby-claude.tsv next to
ruby-human.tsv (build-aozora-text.py reads it under ruby-human.tsv), and lists the UNSURE
places for a person.

usage: claude-ruby-index.py SLUG [--runner claude|agy] [--model sonnet] [--parts 4] [--limit N] [--eval] [--write]
       claude-ruby-index.py SLUG --runner agy --model "Gemini Hydrogen (Medium)"         (stage 1: filtered sus)
       claude-ruby-index.py SLUG --model sonnet --confirm-of gemini-hydrogen-medium      (stage 2: diffs + unconfirmed)
       claude-ruby-index.py SLUG --model opus --split-of sonnet,gemini-hydrogen-medium   (stage 3: third opinion)
       claude-ruby-index.py SLUG --vote sonnet,gemini-hydrogen-medium,opus --write       (two agreeing win)
"""

import argparse
import csv
import json
import os
import random
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = Path(os.environ.get('DATA_ROOT') or ROOT)     # work/ and review/
sys.path.insert(0, str(ROOT / 'bin'))
from bookscan.text import normalize_ruby, ruby_script  # noqa: E402

PROMPT = """日本語の縦書きの本をスキャンして、OCRと辞書でルビ（振り仮名）を付けた。その検算をしてほしい。
{tasks} の各行（1問）について、image（ルビのあたりの切り抜き。赤い枠が調べるルビの塊）を必ず Read で開いて見て、印刷されているとおりの「親文字」と「ルビ」を答えて。

列の意味：
- line：その行の本文（OCRなので、まれに誤りがある）
- now：今 ePub に出しているルビ（親文字《ルビ》）。正しいとは限らない
- raw_ocr：赤い枠の中をOCRで読んだ生の文字（参考。ゴミが混じることがある）
- same_base：この本で同じ親文字に付いているほかのルビと回数（参考）

決まり：
- ルビは印刷どおりに書く。辞書の読みに直さない（当て字・熟字訓・表外訓もそのまま）。ひらがなとカタカナも印刷どおり。
- 小書きの仮名（ゃゅょっ、ャュョッ、ィ など）は使わず、大きい仮名で書く（きょう→きよう、ディ→デイ）。
- 濁点と半濁点（ば／ぱ、ブ／プ など）は拡大して丸か点かを確かめる。
- 親文字は、ルビが掛かっている字だけ。送り仮名や隣の助詞は含めない（「瞬き」に「まばた」なら 瞬 / まばた）。熟語全体に掛かるルビなら熟語全体。1〜2字ずつ間をあけて長い語に振ったルビ（尊いスケープゴート にア・マ・ル・ス）は、その語全体が親文字。
- 親文字は line の中の連続した文字列から選ぶ（line にない字は使えない）。
- 赤い枠の中身がルビの一部だけなら、そのルビ全体を答える。
- 赤い枠の中がルビではない（汚れ、傍点、記号、隣の行の字）、または空なら DROP。
- 印刷されたルビ自体が誤植に見えても、印刷どおりに答え、note に「誤植？」と書く。
- 画像が読めない・判断できないときは UNSURE。迷ったら当て推量より UNSURE。

答えは {out} に、ヘッダー行 qid<TAB>answer<TAB>note のTSVで全問ぶん書く。answer は「親文字《ルビ》」か DROP か UNSURE。note は短い理由（任意）。
"""
PROMPT_SHEET = """日本語の縦書きの本をスキャンして、OCRと辞書でルビ（振り仮名）を付けた。その検算をしてほしい。
{tasks} の各行（1問）について、image に書かれたコンタクトシート画像（複数問を横に並べ、各コマの上部に qid を印刷してある。赤い枠が調べるルビの塊）を必ず Read で開いて見て、該当 qid のコマに印刷されているとおりの「親文字」と「ルビ」を答えて。
同じ image を共有する問題が複数あるので、シート画像は1回ずつ Read で開いて全コマを確認すればよい。

列の意味：
- line：その行の本文（OCRなので、まれに誤りがある）
- now：今 ePub に出しているルビ（親文字《ルビ》）。正しいとは限らない
- raw_ocr：赤い枠の中をOCRで読んだ生の文字（参考。ゴミが混じることがある）
- same_base：この本で同じ親文字に付いているほかのルビと回数（参考）

決まり：
- ルビは印刷どおりに書く。辞書の読みに直さない（当て字・熟字訓・表外訓もそのまま）。ひらがなとカタカナも印刷どおり。
- 小書きの仮名（ゃゅょっ、ャュョッ、ィ など）は使わず、大きい仮名で書く（きょう→きよう、ディ→デイ）。
- 濁点と半濁点（ば／ぱ、ブ／プ など）は拡大して丸か点かを確かめる。
- 親文字は、ルビが掛かっている字だけ。送り仮名や隣の助詞は含めない（「瞬き」に「まばた」なら 瞬 / まばた）。熟語全体に掛かるルビなら熟語全体。1〜2字ずつ間をあけて長い語に振ったルビ（尊いスケープゴート にア・マ・ル・ス）は、その語全体が親文字。
- 親文字は line の中の連続した文字列から選ぶ（line にない字は使えない）。
- 赤い枠の中身がルビの一部だけなら、そのルビ全体を答える。
- 赤い枠の中がルビではない（汚れ、傍点、記号、隣の行の字）、または空なら DROP。
- 印刷されたルビ自体が誤植に見えても、印刷どおりに答え、note に「誤植？」と書く。
- 画像が読めない・判断できないときは UNSURE。迷ったら当て推量より UNSURE。

答えは {out} に、ヘッダー行 qid<TAB>answer<TAB>note のTSVで全問ぶん書く。answer は「親文字《ルビ》」か DROP か UNSURE。note は短い理由（任意）。
"""
COLS = ['qid', 'image', 'line', 'now', 'raw_ocr', 'same_base']
PAIR = re.compile(r'^([^《》]+)《([^《》]+)》$')
KANJI_CH = re.compile(r'[一-鿿々〆]')
CONFIRMED_FAST = {'dict', 'dict-fit', 'latin'}


def load_tsv(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def machine_pair(r):
    if not r.get('base') or not r.get('ruby') or r.get('merged_into'):
        return None
    return r['base'], normalize_ruby(ruby_script(r.get('raw_ruby', ''), r.get('ruby', '')))


def parse(answer):
    answer = (answer or '').strip()
    if answer in ('DROP', 'UNSURE'):
        return answer
    m = PAIR.match(answer)
    return (m.group(1), normalize_ruby(m.group(2))) if m else None


def same_form(a, b):
    """Pairs equal up to full-width Latin letters and digits."""
    if a is None or b is None or isinstance(a, str) or isinstance(b, str):
        return a == b
    half = lambda s: ''.join(chr(ord(c) - 0xFEE0) if 'Ａ' <= c <= 'ｚ' or '０' <= c <= '９' else c for c in s)
    return half(a[0]) == half(b[0]) and half(a[1]) == half(b[1])


def dir_name(model):
    return re.sub(r'[^A-Za-z0-9.]+', '-', model).strip('-').lower()


def followed_by_kanji(line, base):
    """True if a 1-char base appears in line directly before another kanji (split ruby risk)."""
    if not line or len(base) != 1:
        return False
    i = line.find(base)
    while i != -1:
        if i + 1 < len(line) and KANJI_CH.match(line[i + 1]):
            return True
        i = line.find(base, i + 1)
    return False


def build_contact_sheets(chunk, work, batch_no, per_sheet):
    """Pack up to per_sheet crop images side-by-side with qid headers; returns updated chunk."""
    from PIL import Image, ImageDraw, ImageFont
    pad, hdr = 10, 26
    font = None
    for name in ('DejaVuSans-Bold.ttf', 'DejaVuSansMNerdFont-Bold.ttf'):     # ttf-dejavu, ttf-dejavu-nerd
        try:
            font = ImageFont.truetype(f'/usr/share/fonts/TTF/{name}', 16)
            break
        except OSError:
            pass
    font = font or ImageFont.load_default(16)
    updated = []
    for k in range(0, len(chunk), per_sheet):
        sub = chunk[k:k + per_sheet]
        imgs = [Image.open(t['image']).convert('RGB') for t in sub]
        w = sum(im.width for im in imgs) + pad * (len(imgs) + 1)
        h = max(im.height for im in imgs) + hdr + pad
        canvas = Image.new('RGB', (w, h), (255, 255, 255))
        draw = ImageDraw.Draw(canvas)
        x = pad
        for idx, (t, im) in enumerate(zip(sub, imgs)):
            draw.text((x + 2, 4), t['qid'], fill=(180, 0, 0), font=font)
            canvas.paste(im, (x, hdr))
            if idx > 0:
                draw.line([(x - pad // 2, 0), (x - pad // 2, h)], fill=(200, 200, 200), width=2)
            x += im.width + pad
        sheet_path = work / f'sheet{batch_no}_{k // per_sheet}.png'
        canvas.save(sheet_path)
        for t in sub:
            nt = dict(t)
            nt['image'] = str(sheet_path)
            updated.append(nt)
    return updated


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('slug')
    parser.add_argument('--parts', type=int, default=4)
    parser.add_argument('--model', default='sonnet',
                        help='claude: sonnet / opus; agy: e.g. "Gemini Neon (Medium)", "Gemini Hydrogen (Medium)"')
    parser.add_argument('--runner', choices=('claude', 'agy'), default='claude',
                        help='claude -p, or agy -p (Antigravity CLI, its own tool permissions)')
    parser.add_argument('--limit', type=int, help='ask at most N places (a seeded sample)')
    parser.add_argument('--batch', type=int, default=40, help='places per claude run')
    parser.add_argument('--sheet', type=int, default=10,
                        help='crops per contact sheet image (0 to pass individual crops)')
    parser.add_argument('--all-sus', action='store_true',
                        help='ask all sus places, including frequent dict-confirmed groups')
    parser.add_argument('--confirm-of',
                        help='stage-1 model (as in --vote): skip dict-confirmed places where it already matched the machine')
    parser.add_argument('--eval', action='store_true')
    parser.add_argument('--write', action='store_true')
    parser.add_argument('--vote', help='models whose answers to put together, e.g. sonnet,gemini-hydrogen-medium,opus: '
                        'with --write, an answer two of them give is taken; the rest go to a person')
    parser.add_argument('--split-of', help='two models (as in --vote): ask only the places where they differ or one is UNSURE')
    args = parser.parse_args()

    epub = DATA_ROOT / 'work/epub' / args.slug
    review = DATA_ROOT / f'review/{args.slug}-ruby-index'
    groups = json.loads(re.search(r'^const GROUPS = (.*);$', (review / 'index.html').read_text(), re.M).group(1))
    rows = {r['id']: r for r in load_tsv(epub / 'ruby-aligned.tsv')}
    lines = {(r['page'], r['line_id']): r['final'] for r in load_tsv(DATA_ROOT / f'work/searchable/{args.slug}/lines.tsv')}
    human_path = epub / 'ruby-human.tsv'
    human = {r['id']: r for r in load_tsv(human_path)} if human_path.exists() else {}

    by_base = defaultdict(Counter)
    for r in rows.values():
        p = machine_pair(r)
        if p:
            by_base[p[0]][p[1]] += 1
    places = []
    group_size = {}
    for g in groups:
        if not g['sus']:
            continue
        sz = len(g['places'])
        for p in g['places']:
            group_size[p['id']] = sz
            places.append(p)
    places = [p for p in places if p['id'] in rows and (review / 'crops' / (p['id'].replace(':', '_').replace('+', 'p') + '.jpg')).exists()]
    def model_answers(name):
        path = DATA_ROOT / 'work/judge' / f'{args.slug}-index-{name}' / 'answers.tsv'
        return {r['id']: parse(r['answer']) for r in load_tsv(path)} if path.exists() else {}

    def worth_asking(p):
        r = rows[p['id']]
        if r.get('method', '') not in CONFIRMED_FAST:
            return True
        if group_size.get(p['id'], 1) <= 3:
            return True
        pair = machine_pair(r)
        if pair and followed_by_kanji(lines.get((r['page'], r['line_id']), ''), pair[0]):
            return True
        return False

    if args.split_of:
        a, b = (model_answers(m) for m in args.split_of.split(','))
        places = [p for p in places if p['id'] in a and p['id'] in b
                  and ('UNSURE' in (a[p['id']], b[p['id']]) or not same_form(a[p['id']], b[p['id']]))]
    else:
        if not args.all_sus and not args.vote and not (args.limit and args.eval):
            places = [p for p in places if worth_asking(p)]
        if args.confirm_of:
            first = model_answers(args.confirm_of)
            places = [p for p in places if (
                rows[p['id']].get('method', '') not in CONFIRMED_FAST
                or p['id'] not in first
                or first[p['id']] in (None, 'UNSURE')
                or not same_form(first[p['id']], machine_pair(rows[p['id']]))
            )]
    if args.limit:
        random.Random(1).shuffle(places)
        if args.eval:
            # half places a person changed, half they kept, so both get measured
            def changed(p):
                h = human.get(p['id'])
                if not h or h['choice'] not in ('fix', 'drop'):
                    return False
                return h['choice'] == 'drop' or not same_form((h['base'], normalize_ruby(h['ruby'])), machine_pair(rows[p['id']]))
            ch = [p for p in places if changed(p)][:args.limit // 2]
            kept = [p for p in places if human.get(p['id'], {}).get('choice') == 'ok'][:args.limit - len(ch)]
            places = ch + kept
        else:
            places = places[:args.limit]

    work = DATA_ROOT / ('work/judge/' + args.slug + '-index-' + dir_name(args.model))
    work.mkdir(parents=True, exist_ok=True)
    answers_path = work / 'answers.tsv'
    answers = {r['id']: r for r in load_tsv(answers_path)} if answers_path.exists() else {}

    tasks = []
    # --vote only puts saved answers together; places stage 1 filtered out are not asked again.
    for p in ([] if args.vote else places):
        if p['id'] in answers:
            continue
        r = rows[p['id']]
        pair = machine_pair(r)
        base = pair[0] if pair else ''
        others = ', '.join(f'{base}《{k}》×{n}' for k, n in by_base[base].most_common(4)) if base else ''
        tasks.append({'qid': f'q{len(tasks) + 1:04d}', 'id': p['id'],
                      'image': str(review / 'crops' / (p['id'].replace(':', '_').replace('+', 'p') + '.jpg')),
                      'line': lines.get((r['page'], r['line_id']), ''),
                      'now': f'{pair[0]}《{pair[1]}》' if pair else '（なし）',
                      'raw_ocr': r.get('raw_ruby', ''), 'same_base': others})
    print(f'{args.slug}: {len(places)} places, {len(tasks)} to ask ({args.model})', flush=True)

    if tasks:
        batches = [tasks[i:i + args.batch] for i in range(0, len(tasks), args.batch)]
        pending = list(enumerate(batches))
        running = []
        while pending or running:
            while pending and len(running) < args.parts:
                n, chunk = pending.pop(0)
                part, out = work / f'part{n}.tsv', work / f'answers{n}.tsv'
                # Remove stale answers from an earlier run so the completion poll never reads them.
                out.unlink(missing_ok=True)
                rows_to_write = build_contact_sheets(chunk, work, n, args.sheet) if args.sheet > 0 else chunk
                with part.open('w', newline='') as handle:
                    w = csv.DictWriter(handle, COLS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
                    w.writeheader()
                    for t in rows_to_write:
                        w.writerow({k: str(v).replace('\t', ' ') for k, v in t.items()})
                log = (work / f'run{n}.log').open('w')
                tmpl = PROMPT_SHEET if args.sheet > 0 else PROMPT
                prompt = tmpl.format(tasks=part, out=out)
                if args.runner == 'agy':
                    run = subprocess.Popen(['agy', '--model', args.model, '-p', prompt], cwd=ROOT,
                                           stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, text=True)
                else:
                    run = subprocess.Popen(['claude', '-p', '--model', args.model, '--allowedTools', 'Read,Write'],
                                           stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, text=True)
                    run.stdin.write(prompt)
                    run.stdin.close()
                running.append((n, chunk, run))
            # A batch is done when its run ends or its answers are all written: agy can sit
            # for minutes after writing them.
            while True:
                finished = None
                for item in running:
                    n, chunk, run = item
                    out = work / f'answers{n}.tsv'
                    try:
                        full = out.exists() and {a['qid'] for a in load_tsv(out)} >= {t['qid'] for t in chunk}
                    except (csv.Error, KeyError, UnicodeDecodeError):
                        full = False
                    if run.poll() is not None or full:
                        finished = item
                        break
                if finished:
                    break
                time.sleep(5)
            running.remove(finished)
            n, chunk, run = finished
            if run.poll() is None:
                time.sleep(3)              # let the file be closed
                run.terminate()
            out = work / f'answers{n}.tsv'
            got = {a['qid']: a for a in load_tsv(out)} if out.exists() else {}
            for t in chunk:
                a = got.get(t['qid'])
                if a:
                    answers[t['id']] = {'id': t['id'], 'answer': (a.get('answer') or '').strip(), 'note': a.get('note') or ''}
            with answers_path.open('w', newline='') as handle:
                w = csv.DictWriter(handle, ['id', 'answer', 'note'], delimiter='\t', lineterminator='\n')
                w.writeheader()
                w.writerows(answers.values())
            print(f'  batch {n}: {sum(t["qid"] in got for t in chunk)}/{len(chunk)} answered', flush=True)

    asked = [p['id'] for p in places if p['id'] in answers]
    print(f'{len(asked)} of {len(places)} answered -> {answers_path}')

    if args.eval:
        score = Counter()
        wrong = []
        for pid in asked:
            h = human.get(pid)
            if not h or h['choice'] not in ('ok', 'fix', 'drop'):
                continue
            mine = machine_pair(rows[pid])
            truth = 'DROP' if h['choice'] == 'drop' else (mine if h['choice'] == 'ok' else (h['base'], normalize_ruby(h['ruby'])))
            kind = 'kept' if same_form(truth, mine) else 'changed'
            got = parse(answers[pid]['answer'])
            if got == 'UNSURE':
                score[kind, 'unsure'] += 1
            elif same_form(got, truth):
                score[kind, 'right'] += 1
            else:
                score[kind, 'wrong'] += 1
                show = lambda x: x if isinstance(x, str) or x is None else f'{x[0]}《{x[1]}》'
                wrong.append(f'  {kind:7} {pid}\tnow {show(mine)}\tperson {show(truth)}\tclaude {answers[pid]["answer"]}\t{answers[pid]["note"][:40]}')
        for kind in ('kept', 'changed'):
            n = sum(score[kind, k] for k in ('right', 'wrong', 'unsure'))
            if n:
                print(f'{kind}: {n} places, right {score[kind, "right"]}, wrong {score[kind, "wrong"]}, unsure {score[kind, "unsure"]}')
        print('\n'.join(wrong))

    if args.write:
        out_rows, unsure = [], []
        if args.vote:
            votes = [model_answers(m) for m in args.vote.split(',')]
            asked = [p['id'] for p in places if any(p['id'] in v for v in votes)]
        for pid in asked:
            if args.vote:
                got = None
                said = [v[pid] for v in votes if pid in v and v[pid] not in (None, 'UNSURE')]
                for x in said:
                    if sum(same_form(x, y) for y in said) >= 2:
                        got = x
                        break
                # Two-stage run (--confirm-of): if only stage 1 answered a dict-confirmed place
                # and agreed with the machine, stage 2 intentionally skipped it.
                if got is None and len(said) == 1 and rows[pid].get('method', '') in CONFIRMED_FAST and same_form(said[0], machine_pair(rows[pid])):
                    got = said[0]
                got = got or 'UNSURE'
            else:
                got = parse(answers[pid]['answer'])
            r = rows[pid]
            if got == 'UNSURE' or got is None:
                unsure.append(pid)
            elif got == 'DROP':
                out_rows.append({'id': pid, 'page': r['page'], 'line_id': r['line_id'], 'choice': 'drop', 'base': '', 'ruby': '', 'tail': '0'})
            elif not same_form(got, machine_pair(r)):
                out_rows.append({'id': pid, 'page': r['page'], 'line_id': r['line_id'], 'choice': 'fix',
                                 'base': got[0], 'ruby': got[1], 'tail': '0'})
        path = epub / 'ruby-claude.tsv'
        with path.open('w', newline='') as handle:
            w = csv.DictWriter(handle, ['id', 'page', 'line_id', 'choice', 'base', 'ruby', 'tail'], delimiter='\t', lineterminator='\n')
            w.writeheader()
            w.writerows(out_rows)
        print(f'{len(out_rows)} changes -> {path}; {len(unsure)} UNSURE for a person: {" ".join(unsure)}')

    if tasks and len(asked) < len(places):
        sys.exit(f'{len(places) - len(asked)} places not answered; run again to ask them')


if __name__ == '__main__':
    main()
