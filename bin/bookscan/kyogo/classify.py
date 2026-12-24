"""Turn an alignment into review items, most telling first.

Kinds: text (wrong, missing or extra characters), shape (voicing marks, small
kana, look-alike characters), form (old and new forms of a kanji), mark
(punctuation), lost (a stretch that could not be matched up). Places where both
sides agree but may share a mistake come next: split (the OCR stages read them
differently), context (a look-alike character in odd company), sample. Last comes
backed: the OCR is likely wrong, because another engine reads what the input has or
the input has a word (a name, mostly) that both sides agree on elsewhere.

Two code points for one printed character are no difference: compatibility forms,
and forms JIS X 0208 cannot write, which Aozora texts replace with the usual one.
"""
from collections import Counter
from dataclasses import dataclass, replace
import difflib
import random
import re
import unicodedata

from ..japanese import OLD_FORMS
from .align import Hunk, bare

# Old and new forms, in the same order.
OLD = ('亞惡壓圍爲醫壹稻飮隱營榮衞驛圓艷鹽奧應歐毆穩假價畫會壞懷繪擴殼覺學嶽樂勸卷歡罐觀關陷巖顏歸氣龜僞戲犧舊據擧峽挾狹堯曉區驅勳徑惠溪經繼莖螢輕鷄藝缺儉劍圈檢權獻縣險顯驗嚴效廣恆鑛號國濟碎齋劑'
       '櫻册雜參慘棧蠶贊殘絲齒兒辭濕實舍寫釋壽收從澁獸縱肅處敍奬將燒稱證乘剩壤孃條淨疊穰讓釀囑觸寢愼晉眞盡圖粹醉隨髓數樞聲靜齊攝竊專戰淺潛纖踐錢禪雙壯搜插爭總聰莊裝騷臟藏屬續墮體對帶滯臺瀧擇澤單擔膽團彈斷癡'
       '遲晝蟲鑄廳聽敕鎭遞鐵轉點傳黨盜燈當鬪獨讀屆繩貳惱腦霸廢拜賣麥發髮拔蠻祕濱拂佛竝變邊辨辯瓣舖穗寶襃豐沒飜萬滿默彌藥譯豫餘與譽搖樣謠遙來亂覽龍兩獵壘勵禮靈齡戀爐勞樓祿亙灣瑤')
NEW = ('亜悪圧囲為医壱稲飲隠営栄衛駅円艶塩奥応欧殴穏仮価画会壊懐絵拡殻覚学岳楽勧巻歓缶観関陥巌顔帰気亀偽戯犠旧拠挙峡挟狭尭暁区駆勲径恵渓経継茎蛍軽鶏芸欠倹剣圏検権献県険顕験厳効広恒鉱号国済砕斎剤'
       '桜冊雑参惨桟蚕賛残糸歯児辞湿実舎写釈寿収従渋獣縦粛処叙奨将焼称証乗剰壌嬢条浄畳穣譲醸嘱触寝慎晋真尽図粋酔随髄数枢声静斉摂窃専戦浅潜繊践銭禅双壮捜挿争総聡荘装騒臓蔵属続堕体対帯滞台滝択沢単担胆団弾断痴'
       '遅昼虫鋳庁聴勅鎮逓鉄転点伝党盗灯当闘独読届縄弐悩脳覇廃拝売麦発髪抜蛮秘浜払仏並変辺弁弁弁舗穂宝褒豊没翻万満黙弥薬訳予余与誉揺様謡遥来乱覧竜両猟塁励礼霊齢恋炉労楼禄亘湾瑶')
assert len(OLD) == len(NEW)
_FORMS = {frozenset(p) for p in zip(OLD, NEW)} | {frozenset((n, o)) for n, o in OLD_FORMS.items()}

_NEW_OF = dict(zip(OLD, NEW)) | {o: n for n, o in OLD_FORMS.items()}

SMALL = str.maketrans('ァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎ', 'アイウエオツヤユヨワカケあいうえおつやゆよわ')
ALIKE = ('へヘ', 'べベ', 'ぺペ', 'ロ口', 'ニ二', 'エ工', 'カ力', 'ハ八', 'ト卜', 'タ夕', 'リり', 'セ七', 'オ才', 'ー一―',
         '大太犬', '末未', '士土', '己已巳', '人入', '日曰', '王玉', '干千于', '間問聞', '持待特', '侯候', '微徴', '綱網',
         '昧味', '釆采', '壼壺', '輪輸', '因困', '鳥烏', '崇祟', '遣遺', '熊態', '陳陣', '且旦', '戌戍', '刺剌', '貧貪', '爪瓜',
         '今令', '名各', '看着', '借惜', '抑仰', '縁緑', '荻萩', '沢択', '殻穀', '拾捨', '紙祇', '鳴嗚', '休体', '幸辛', '晴睛')
_ALIKE = {frozenset((a, b)) for group in ALIKE for a in group for b in group if a != b}
# A look-alike with the wrong neighbours, wherever both sides agree on it.
CONTEXT = re.compile(r'(?<=[ァ-ヺー])[へべぺ口二工力八卜夕七才一](?=[ァ-ヺー])'
                     r'|(?<![ァ-ヺー・])[ヘベペロニエカハトタリセオー](?![ァ-ヺー・])'
                     r'|鳴呼|意昧|興昧|趣昧|曖味|喝釆|弁護土|紳土|埋由|料埋|気侯|王候|間題|束縛束|遺憾憾')
# Printed forms outside JIS X 0208, and the characters Aozora texts have for them.
UNIFIED = str.maketrans('說戾靑硏賴歲郞强步淸增橫黃卽旣敎淚錄綠虛鄕', '説戻青研頼歳郎強歩清増横黄即既教涙録緑虚郷')
MARKS = {'text': 0, 'shape': 1, 'lost': 2, 'form': 3, 'mark': 4, 'split': 5, 'context': 6, 'sample': 7, 'backed': 8}


@dataclass(frozen=True)
class Item:
    kind: str
    start: int
    end: int
    input: str
    ocr: str
    refs: tuple
    same: tuple = ()     # (start, end) of the other places of a form pair shown once
    note: str = ''


def fold(text):
    """The text with one code point per printed character; the length does not change."""
    out = []
    for ch in text.translate(UNIFIED):
        plain = unicodedata.normalize('NFKC', ch)
        out.append(plain if len(plain) == 1 else ch)
    return ''.join(out)


def _backed(item, plain, readers, old_text):
    """Whether the OCR is likely wrong: another engine has the input's reading,
    neighbours included, or an old form of an old-form text came out as the new one.
    All engines lean to new forms, so their support for a new form says nothing."""
    if item.kind == 'form':
        return old_text and all(a == b or a in _NEW_OF for a, b in zip(item.input, item.ocr))
    around = fold(plain[max(0, item.start - 3):item.end + 3])
    return len(around) >= 5 and any(around in readers.get(page, '') for page in {r[0] for r in item.refs})


WORD = re.compile(r'[々㐀-鿿豈-﫿]{2,}|[ァ-ヺー]{3,}')


def _own_words(alignment, plain):
    """Words of the text itself that the OCR read the same way 3 times or more: its names, mostly."""
    agreed = Counter(m.group() for m in WORD.finditer(plain)
                     if None not in alignment.where[m.start():m.end()])
    return {word for word, n in agreed.items() if n >= 3}


def _own_word(item, plain, words):
    """Whether the input has one of those words here and the OCR reading is nowhere else in the text."""
    if not item.input or len(item.input) != len(item.ocr) or item.kind == 'form':
        return False
    for m in WORD.finditer(plain, max(0, item.start - 12), item.end + 12):
        if m.start() <= item.start and item.end <= m.end() and m.group() in words:
            read = m.group()[:item.start - m.start()] + item.ocr + m.group()[item.end - m.start():]
            return read not in plain
    return False


def _is_mark(text):
    return all(unicodedata.category(c)[0] in 'PSZ' for c in text)


def _voiceless(ch):
    return unicodedata.normalize('NFD', ch)[0].translate(SMALL)


def kind(hunk):
    a, b = hunk.input, hunk.ocr
    if hunk.reason == 'lost':
        return 'lost'
    if _is_mark(a) and _is_mark(b):
        return 'mark'
    if a and len(a) == len(b):
        pairs = [(x, y) for x, y in zip(a, b) if x != y]
        if all(frozenset(p) in _FORMS for p in pairs):
            return 'form'
        if all(_voiceless(x) == _voiceless(y) or frozenset((x, y)) in _ALIKE for x, y in pairs):
            return 'shape'
    return 'text'


def _forms(items, plain):
    """One item per old/new pair that recurs in a text that never uses the form the OCR
    read: a new-form text of an old-form book. Elsewhere each place is its own mistake."""
    groups = {}
    for item in items:
        groups.setdefault((item.input, item.ocr), []).append(item)
    out = []
    for (a, b), found in groups.items():
        if len(found) < 3 or fold(b) in fold(plain):
            out.extend(found)
            continue
        head = found[0]
        out.append(Item('form', head.start, head.end, a, b, head.refs,
                        tuple((i.start, i.end) for i in found[1:]), f'同じ組が{len(found)}か所'))
    return out


def _split(alignment, plain, taken):
    """Characters where an earlier OCR stage read something else and both sides ended up equal."""
    back = {j: i for i, j in enumerate(alignment.where) if j is not None}
    first = {}
    for j, (page, line, k) in enumerate(alignment.refs):
        first.setdefault((page, line), j - k)
    kept = Counter(ref[:2] for ref in alignment.refs)   # a page number may have been cut off the end
    out = []
    for key, row in alignment.lines.items():
        final = bare(row['final'])
        spots = {}
        for stage in ('raw', 'margin'):
            other = bare(row.get(stage))
            if not other or other == final:
                continue
            for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, final, other, autojunk=False).get_opcodes():
                if op == 'equal' or a1 == a2 or a2 > kept[key] or _is_mark(final[a1:a2]):
                    continue
                spots.setdefault((a1, a2), other[b1:b2])
        for (a1, a2), read in spots.items():
            at = [back.get(first[key] + k) for k in range(a1, a2)]
            if None in at or at[-1] - at[0] != a2 - a1 - 1 or taken & set(at):
                continue
            out.append(Item('split', at[0], at[-1] + 1, plain[at[0]:at[-1] + 1], read,
                            tuple(alignment.refs[first[key] + k] for k in range(a1, a2)),
                            note='途中の OCR では別の読み'))
    return out


def classify(alignment, plain, sample=0, seed=1, readers=None):
    """readers: {page: what another engine read on it, folded, without spaces}"""
    readers = readers or {}
    old_text = sum(c in _NEW_OF for c in plain) > sum(c in NEW for c in plain)
    items = [Item(kind(h), h.start, h.end, h.input, h.ocr, h.refs) for h in alignment.hunks
             if fold(h.input) != fold(h.ocr)]
    backed = [replace(i, kind='backed', note='OCR は新字に寄る' if i.kind == 'form' else 'ほかの OCR は入力と同じ読み') for i in items
              if i.kind != 'lost' and _backed(i, plain, readers, old_text)]
    words = _own_words(alignment, plain)
    gone = {(i.start, i.end) for i in backed}
    backed += [replace(i, kind='backed', note='この作品に何度も出る語') for i in items
               if (i.start, i.end) not in gone and _own_word(i, plain, words)]
    gone = {(i.start, i.end) for i in backed}
    items = [i for i in items if (i.start, i.end) not in gone]
    items = [i for i in items if i.kind != 'form'] + _forms([i for i in items if i.kind == 'form'], plain)
    taken = {p for h in alignment.hunks for p in range(h.start, max(h.end, h.start + 1))}
    checks = [i for i in _split(alignment, plain, taken) if fold(i.input) != fold(i.ocr)
              and not _backed(i, plain, readers, old_text) and not _own_word(i, plain, words)]
    taken |= {p for i in checks for p in range(i.start, i.end)}
    for match in CONTEXT.finditer(plain):
        span = range(*match.span())
        if taken & set(span) or alignment.where[match.start()] is None:
            continue
        checks.append(Item('context', match.start(), match.end(), match.group(), match.group(),
                           (alignment.refs[alignment.where[match.start()]],), note='形の似た字'))
        taken |= set(span)
    if sample:
        # Whole lines on which everything agreed, to see how often agreement is wrong.
        clean = {}
        for i, j in enumerate(alignment.where):
            if j is not None:
                clean.setdefault(alignment.refs[j][:2], []).append(i)
        whole = [(k, v) for k, v in sorted(clean.items()) if not taken & set(range(v[0], v[-1] + 1))
                 and len(v) == len(bare(alignment.lines[k]['final'])) >= 4]
        for key, at in random.Random(seed).sample(whole, min(sample, len(whole))):
            text = plain[at[0]:at[-1] + 1]
            checks.append(Item('sample', at[0], at[-1] + 1, text, text,
                               tuple((*key, k) for k in range(len(at))), note='一致した行の抜き取り'))
    return sorted(items + checks + backed, key=lambda i: (MARKS[i.kind], i.start))
