"""Map comparison text back to the original Aozora manuscript."""
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
import re


@dataclass
class Source:
    raw: bytes
    encoding: str
    text: str
    plain: str
    spans: list[tuple[int, int]]


@dataclass(frozen=True)
class Edit:
    start: int
    end: int
    before: str
    after: str


TOKEN = re.compile(r"※?［＃[^］]*］|《[^》]*》|｜|\S")
RULE = re.compile(r"(?m)^-{5,}[ \t]*\r?$")
KANJI = re.compile(r"[々〆〇ヶ㐀-䶿一-鿿豈-﫿𠀀-\U000323af〓]+$")


def _gaiji(note):
    code = re.search(r"U\+([0-9a-fA-F]{4,6})\b", note)
    if code:
        value = int(code[1], 16)
        if value <= 0x10ffff and not 0xd800 <= value <= 0xdfff:
            return chr(value)
    kuten = re.search(r"(?<!\d)([12])-(\d{1,2})-(\d{1,2})(?!\d)", note)
    if kuten:
        plane, row, cell = map(int, kuten.groups())
        if 1 <= row <= 94 and 1 <= cell <= 94:
            prefix = b"" if plane == 1 else b"\x8f"
            try:
                char = (prefix + bytes([160 + row, 160 + cell])).decode("euc_jis_2004")
                if len(char) == 1:
                    return char
            except UnicodeDecodeError:
                pass
    return "〓"


def _parse(text):
    start = 1 if text.startswith("\ufeff") else 0
    footer = re.search(r"(?m)^底本：", text[start:])
    end = start + footer.start() if footer else len(text)
    first = RULE.search(text, start, end)
    if first and (second := RULE.search(text, first.end(), end)):
        start = second.end()
    chars = []
    spans = []
    protected = set()
    ruby = set()
    base = None
    for match in TOKEN.finditer(text, start, end):
        token = match[0]
        pos = len(chars)
        if token == "｜":
            base = pos
        elif token.startswith("《"):
            if base is None:
                run = KANJI.search(text[:match.start()])
                base = pos - len(run[0]) if run else max(0, pos - 1)
            ruby.update(range(base, pos))
            base = None
        elif token.startswith("［＃"):
            target = re.match(r"［＃「(.*?)」", token)
            if target:
                name = target[1]
                index = "".join(chars).rfind(name)
                if index >= 0:
                    protected.update(range(index, index + len(name)))
        else:
            chars.append(_gaiji(token) if token.startswith("※［＃") else token)
            spans.append(match.span())
    return "".join(chars), spans, protected, ruby


def load(path):
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8")
        encoding = "utf-8"
    except UnicodeDecodeError:
        encoding = "cp932"
        text = raw.decode(encoding)
    if text.encode(encoding) != raw:
        raise ValueError("source does not round-trip")
    plain, spans, _, _ = _parse(text)
    return Source(raw, encoding, text, plain, spans)


def misprints(source):
    """[(start, end, what the book prints)] of the words with a note ［＃「…」は底本では「…」］."""
    found = []
    for note in re.finditer(r"［＃「([^」]*)」は底本では「([^」]*)」］", source.text):
        end = bisect_right([span[0] for span in source.spans], note.start())
        start = end - len(note[1])
        if start >= 0 and source.plain[start:end] == note[1]:
            found.append((start, end, note[2]))
    return found


def is_noted(source, notes, start, end, printed):
    """Whether reading printed at start:end is just the misprint that a note already gives."""
    return any(a <= start and end <= b and source.plain[a:start] + printed + source.plain[end:b] == book
               for a, b, book in notes)


def _context(source, left, right):
    spans = source.spans
    start = left
    while start > max(0, left - 10):
        gap = source.text[spans[start-1][1]:spans[start][0]] if start < len(spans) else ""
        if "\n" in gap or "\r" in gap:
            break
        start -= 1
    end = right
    while end < min(len(spans), right + 10):
        gap = source.text[spans[end-1][1]:spans[end][0]] if end else ""
        if "\n" in gap or "\r" in gap:
            break
        end += 1
    return source.plain[start:left], source.plain[right:end]


def _kuten(text):
    """Plane, row and cell of the characters that need a gaiji note, for writing it."""
    found = []
    for char in text:
        try:
            char.encode("shift_jis")
        except UnicodeEncodeError:
            try:
                code = char.encode("euc_jis_2004")
            except UnicodeEncodeError:
                found.append(f"{char} U+{ord(char):04X}")
                continue
            if len(code) >= 2:
                plane = 2 if code[0] == 0x8f else 1
                level = 4 if plane == 2 else 3
                found.append(f"{char} 第{level}水準{plane}-{code[-2] - 160}-{code[-1] - 160}")
    return "、".join(found)


def _encoding_error(after, encoding):
    try:
        encoded = after.encode(encoding)
    except UnicodeEncodeError:
        return f"{encoding}で書けない字があるため外字注記が要る（{_kuten(after)}）"
    if encoding == "cp932":
        for char in after:
            lead = char.encode(encoding)[0]
            if lead in (0x87, 0xed, 0xee) or 0xfa <= lead <= 0xfc:
                return f"「{char}」はJIS X 0208の範囲外のため外字注記が要る"
    if encoded.decode(encoding) != after:
        return "元の文字コードで往復変換すると字が変わる"


def _checked(source, edits):
    _, spans, protected, ruby = _parse(source.text)
    lines = [m.end() for m in re.finditer(r"\r\n?|\n", source.text)]
    errors = []
    checked = []
    last_start = -1
    last_end = 0
    for edit in sorted(edits, key=lambda item: item.start):
        left, right = edit.start, edit.end
        reasons = []
        if not 0 <= left <= right <= len(spans):
            reasons.append("修正範囲が本文の範囲外")
            left = right = min(max(left, 0), len(spans))
        else:
            if source.plain[left:right] != edit.before:
                reasons.append("修正前の文字が本文と一致しない")
            if left < last_end or left == last_start:
                reasons.append("修正範囲が重なる")
            last_start = left
            last_end = max(last_end, right)

        begin = spans[left][0] if left < len(spans) else spans[-1][1] if spans else 0
        finish = begin if left == right else spans[right-1][1]
        if left == right and 0 < left <= len(spans):
            gap = source.text[spans[left-1][1]:begin] if left < len(spans) else ""
            if re.match(r"[、。，．！？」』）]", edit.after):
                # A closing mark belongs to the character before it, and spaces
                # on the same line stood in its place.
                begin = spans[left-1][1]
                finish = begin + len(gap) if re.fullmatch(r"[ \u3000]*", gap) else begin
        if left == right:
            if not spans or left in protected or left - 1 in protected:
                reasons.append("注記の対象または本文のない位置への挿入")
            if left in ruby or left - 1 in ruby:
                reasons.append("ルビの親字に接する挿入")
        else:
            if any(i in protected for i in range(left, right)):
                reasons.append("注記の引用対象に当たる")
            if any(i in ruby for i in range(left, right)):
                if len(edit.after) != right - left or not KANJI.fullmatch(edit.after):
                    reasons.append("ルビの親字は同じ字数の漢字にのみ置換できる")
            if any(spans[i-1][1] != spans[i][0] for i in range(left + 1, right)):
                reasons.append("修正範囲が注記・ルビ・空白・改行をまたぐ")
        if reason := _encoding_error(edit.after, source.encoding):
            reasons.append(reason)
        if reasons:
            prefix, suffix = _context(source, left, right)
            line = bisect_right(lines, begin) + 1
            message = (f"{line}行目　{prefix}〔{source.plain[left:right]}〕{suffix}　"
                       f"{edit.before}→{edit.after}　{'、'.join(reasons)}")
            errors.append(message.replace("\r", r"\r").replace("\n", r"\n"))
        else:
            checked.append((edit, begin, finish))
    if errors:
        raise ValueError("\n".join(errors))
    return checked


def apply(source, edits):
    parts = []
    cursor = 0
    for edit, begin, finish in _checked(source, edits):
        parts.extend((source.text[cursor:begin], edit.after))
        cursor = finish
    parts.append(source.text[cursor:])
    return "".join(parts).encode(source.encoding)


def history(source, edits):
    rows = []
    for edit, _, _ in _checked(source, edits):
        prefix, suffix = _context(source, edit.start, edit.end)
        label = edit.before or f"なし→{edit.after}"
        rows.append(f"{prefix}{edit.before}{suffix}　→　{prefix}{edit.after}{suffix}　【{label}】\n")
    return "".join(rows)
