"""Ruby placement and decision precedence, independent of PDF rendering."""
import csv
import re

from .aozora import escape_aozora
from .text import normalize_ruby, ruby_script
from .tables import read_tsv, RUBY_ALIGNED, RUBY_DECISIONS

FULL_WIDTH_LATIN = str.maketrans(
    'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-',
    'ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ０１２３４５６７８９\u2014')


# Who decided a ruby, strongest first, where rubies of different blocks cover the same
# characters. A ruby that runs over a line break and has opened on the line before always
# closes. A person's "keep" puts the pair they checked over the machine's.
HIRAGANA = re.compile(r'[ぁ-ゖ]')
PRIO = {'close': 9, 'human': 3, 'model': 2, 'keep': 1.5, 'machine': 1}


def trim_machine_ruby(base, ruby):
    """The machine's base and ruby with stray kana trimmed, or None for a likely misaligned
    ruby. A person's and the models' rubies are put as they are."""
    # Trim leading hiragana on pure-hiragana ruby (e.g. てて屯/たむろ -> 屯/たむろ)
    if re.fullmatch(r'[ぁ-ゖー]+', ruby):
        while len(base) >= 2 and ('\u3041' <= base[0] <= '\u3096') and not ruby.startswith(base[0]):
            base = base[1:]
    # Trim common trailing hiragana okurigana (e.g. 掻いた/かいた -> 掻/か, 穿った/うがつた -> 穿/うが) and stray trailing hiragana
    trimmed_tail = False
    while (len(base) >= 2 and len(ruby) >= 2 and ('\u3041' <= base[-1] <= '\u3096') and
           (base[-1] == ruby[-1] or (base[-1] != 'っ' and normalize_ruby(base[-1]) == ruby[-1]) or
            (trimmed_tail and base[-1] == 'っ' and ruby[-1] == 'つ'))):
        base, ruby = base[:-1], ruby[:-1]
        trimmed_tail = True
    while len(base) >= 2 and ('\u3041' <= base[-1] <= '\u3096') and not ruby.endswith(base[-1]):
        base = base[:-1]
    # Skip likely misaligned rubies whose base has no kanji or Latin letter, except
    # katakana ruby over a hiragana word (さよなら《グツドバイ》)
    if not any(('\u4e00' <= c <= '\u9fff') or c in '々〆ヶ' or ('A' <= c <= 'Z') or ('a' <= c <= 'z') or c.isdigit() for c in base) \
            and not (re.fullmatch(r'[ぁ-ゖ]{2,}', base) and re.fullmatch(r'[ァ-ヺー・Ａ-Ｚａ-ｚ]{3,}', ruby)):
        return None
    return base, ruby


def apply_ruby(text, entries, placed=None, missed=None):
    """Insert Aozora ruby ｜base《ruby》 at the occurrence closest to each entry's pos, and
    escape literal Aozora delimiters outside inserted ruby tags.

    entries are dicts (pos, base, ruby, tail, origin, src). The stronger origin (PRIO)
    goes first, so where two rubies cover the same characters the stronger one stays,
    whatever order they sit in. placed gets (start, end, entry) for each ruby put;
    missed gets (entry, blocker) for a person's or a model's ruby not put, blocker being
    the entry that holds its characters (None if its base is not in the line)."""
    if not entries:
        return escape_aozora(text)
    def near(e):
        """Span of the occurrence of e's base closest to its pos (within 8), or None."""
        hits = [i for i in range(len(text)) if text.startswith(e['base'], i) and abs(i - e['pos']) <= 8]
        i = min(hits, key=lambda i: abs(i - e['pos']), default=None)
        return None if i is None else (i, i + len(e['base']))

    # A model's fix on a piece of a word does not break the machine's ruby on the whole
    # word (超過激《ちようかげき》 stays when a piece read 激《げき》): it goes to a person.
    # A person's own fix always goes in.
    wholes = [(near(m), m) for m in entries if m['origin'] == 'machine' and m['tail'] == 0]
    wholes = [(s, m) for s, m in wholes if s]
    placements = []
    used = [None] * len(text)
    for e in sorted(entries, key=lambda e: (-PRIO[e['origin']], e['pos'])):
        if e['origin'] == 'model' and e['tail'] == 0:
            s = near(e)
            whole = next((m for w, m in wholes if w[0] <= s[0] and s[1] <= w[1] and w != s), None) if s else None
            if whole:
                if missed is not None:
                    missed.append((e, whole))
                continue
        base, ruby, tail = e['base'], e['ruby'], e['tail']
        if tail > 0:        # opens at the line end: ｜今 (日《きよう》 on the next line)
            head = base[:-tail]
            i0 = len(text) - len(head)
            if not any(used[i0:]):
                used[i0:] = [e] * len(head)
                placements.append((i0, len(text), head, None, e))
            elif missed is not None and e['origin'] in ('human', 'model'):
                missed.append((e, next(u for u in used[i0:] if u)))
            continue
        if tail < 0:        # the rest of a base from the line before: 日《きよう》
            if not any(used[:len(base)]):
                used[:len(base)] = [e] * len(base)
                placements.append((0, len(base), base, ('close', ruby), e))
            continue
        ruby = normalize_ruby(ruby)
        best_idx, best_dist, blocker = None, 10**9, None
        start = 0
        while True:
            idx = text.find(base, start)
            if idx < 0:
                break
            d = abs(idx - e['pos'])
            holder = next((u for u in used[idx:idx + len(base)] if u), None)
            if holder is None:
                if d < best_dist:
                    best_dist, best_idx = d, idx
            elif d <= 8 and blocker is None:
                blocker = holder
            start = idx + 1
        if best_idx is not None and best_dist <= 8:
            used[best_idx:best_idx + len(base)] = [e] * len(base)
            placements.append((best_idx, best_idx + len(base), base, ruby, e))
        elif missed is not None and e['origin'] in ('human', 'model'):
            missed.append((e, blocker))
    out = []
    pos = 0
    for i0, i1, base, ruby, e in sorted(placements, key=lambda p: p[0]):
        if placed is not None:
            placed.append((i0, i1, e))
        out.append(escape_aozora(text[pos:i0]))
        if re.fullmatch(r'[A-Za-z0-9０-９\-]+', base):
            # Latin letters under ruby stand upright, one to a ruby piece, as printed (ＯＥＤＩＰＡ《エデイパ》).
            base = base.translate(FULL_WIDTH_LATIN)
        if ruby is None:
            out.append(f'｜{escape_aozora(base)}')
        elif isinstance(ruby, tuple):
            out.append(f'{escape_aozora(base)}《{ruby[1]}》')
        else:
            out.append(f'｜{escape_aozora(base)}《{ruby}》')
        pos = i1
    out.append(escape_aozora(text[pos:]))
    return ''.join(out)


def load_ruby(ruby_path, decisions_path):
    """{(page, line_id): [entry]} from ruby-aligned.tsv and ruby-decisions.tsv, and the
    places where a person and the models decided differently on one block.

    A block gets the strongest decision made on it (a person's fix or drop, then the
    models', then a person's keep), matched by the OCR block (the id without the +N that align-ruby.py gives the
    pieces of a split block), where it sat and the base the machine had there: the +N and
    the bases move when align-ruby.py changes. A block with no decision, or only a person's
    "ok" or "keep", keeps the machine's ruby."""
    rank = {'human': 3, 'model': 2}
    by_block, disputes = {}, []
    for d in read_tsv(decisions_path, required=RUBY_DECISIONS):
        if d['choice'] == 'confirm':
            # "ok" only marks a place checked. "keep" holds the ruby a person checked on
            # the print (後退《あとずさ》 where the dictionary says あとじさ), kept while its
            # base is the machine's, or holds it with no kana between: a base over a particle
            # (兜と鎧《かぶとよろい》) was two rubies joined by mistake, now aligned apart.
            if not (d['base'] and d['ruby'] and d['mbase'] and (d['base'] == d['mbase'] or
                    (d['mbase'] in d['base'] and not HIRAGANA.search(d['base'])))):
                continue
            strength = 1.5
        else:
            strength = rank[d['source']]
        key = (d['src_id'].split('+')[0], int(d['char_pos']), d['mbase'])
        by_block.setdefault(key, []).append((strength, d))
    decided = {}
    for key, ds in by_block.items():
        ds.sort(key=lambda x: -x[0])
        top = ds[0][1]
        decided[key] = top
        for _, d in ds[1:]:
            if d['source'] != top['source'] and \
                    (d['choice'], d['base'], normalize_ruby(d['ruby'])) != (top['choice'], top['base'], normalize_ruby(top['ruby'])):
                disputes.append((key, top, d))

    def entry(pos, base, ruby, tail, origin, src):
        return {'pos': pos, 'base': base, 'ruby': ruby, 'tail': tail, 'origin': origin, 'src': src}

    by_line = {}
    for r in read_tsv(ruby_path, required=RUBY_ALIGNED):
        page, lid, pos = int(r['page']), int(r['line_id']), int(r['char_pos'])
        mbase = '' if r.get('merged_into') else (r.get('base') or '')
        if (r.get('id', '').split('+')[0], pos, mbase) in decided:
            continue                            # the decision goes in below
        base, ruby = r.get('base', ''), ruby_script(r.get('raw_ruby', ''), r.get('ruby', ''))
        if not (base and ruby):
            continue
        tail = int(r.get('tail') or 0)
        if tail <= 0:
            trimmed = trim_machine_ruby(base, ruby)
            if not trimmed:
                continue
            base, ruby = trimmed
        by_line.setdefault((page, lid), []).append(entry(pos, base, ruby, tail, 'machine', r.get('id', '')))
    for (_, pos, _), d in decided.items():
        if d['choice'] == 'drop' or not (d['base'] and d['ruby']):
            continue
        origin = 'keep' if d['choice'] == 'confirm' else d['source']
        by_line.setdefault((int(d['page']), int(d['line_id'])), []).append(
            entry(pos, d['base'], normalize_ruby(d['ruby']), int(d['tail'] or 0), origin, d['src_id']))
    return by_line, disputes


def write_ruby_final(epub_dir, placed, missed, disputes):
    """ruby-final.tsv: every ruby the text got, and who decided it. ruby-disputes.tsv: the
    places where a person and the models disagree, or where a person's or a model's ruby
    could not go in (its base is not in the line, or a stronger ruby holds it)."""
    show = lambda e: f"{e['base']}《{e['ruby']}》"
    with (epub_dir / 'ruby-final.tsv').open('w', newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(['page', 'line_id', 'start', 'end', 'base', 'ruby', 'origin', 'src_id'])
        for page, lid, i0, i1, e in sorted(placed, key=lambda x: x[:3]):
            w.writerow([page, lid, i0, i1, e['base'], e['ruby'], e['origin'], e['src']])
    rows = []
    for _, top, other in disputes:
        page, lid = int(top['page']), int(top['line_id'])
        pair = lambda d: 'DROP' if d['choice'] == 'drop' else f"{d['base']}《{d['ruby']}》"
        rows.append([page, lid, 'same block', top['source'], top['src_id'], pair(top),
                     other['source'], other['src_id'], pair(other), ''])
    for page, lid, e, blocker, text in missed:
        if blocker is None:
            rows.append([page, lid, 'not in line', e['origin'], e['src'], show(e), '', '', '', text])
        elif blocker['origin'] != 'close' and show(blocker) != show(e):     # not the same ruby twice
            rows.append([page, lid, 'covered', e['origin'], e['src'], show(e),
                         blocker['origin'], blocker['src'], show(blocker), text])
    with (epub_dir / 'ruby-disputes.tsv').open('w', newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(['page', 'line_id', 'kind', 'origin', 'src_id', 'ruby', 'other_origin', 'other_src_id', 'other_ruby', 'line'])
        w.writerows(sorted(rows, key=lambda r: (r[0], r[1])))
    kinds = {}
    for r in rows:
        kinds[r[2]] = kinds.get(r[2], 0) + 1
    print(f'{len(placed)} rubies -> {epub_dir / "ruby-final.tsv"}')
    if rows:
        print(f'warning: {len(rows)} ruby dispute(s) -> {epub_dir / "ruby-disputes.tsv"}: '
              + ', '.join(f'{k} {n}' for k, n in sorted(kinds.items())))
