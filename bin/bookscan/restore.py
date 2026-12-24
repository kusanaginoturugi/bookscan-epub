"""Find words the margin re-read left out of a line although the page has them."""
from difflib import SequenceMatcher
import re

_WORD = re.compile(r'[^0-9A-Za-zぁ-ゖァ-ヺー々一-鿿]')
_SIDE = 3    # characters another engine must read next to the missing ones


def _squeeze(text):
    """(text without spaces, position of each character in the text)"""
    at = [i for i, ch in enumerate(text) if not ch.isspace()]
    return ''.join(text[i] for i in at), at


def words(text):
    return _WORD.sub('', text)


def _read_elsewhere(a, start, end, reread, page, fold):
    key = words(fold(a[start:end]))
    if len(re.findall('[ぁ-ゖァ-ヺ一-鿿]', key)) < 2 or key in reread:
        return False
    # Most of a longer run being in the re-read already is a stutter with a different cut.
    same = SequenceMatcher(None, key, reread, autojunk=False).find_longest_match(0, len(key), 0, len(reread)).size
    if len(key) > 4 and same > len(key) / 2:
        return False
    left, right = words(fold(a[:start]))[-_SIDE:], words(fold(a[end:]))[:_SIDE]
    return bool(left and left + key in page or right and key + right in page)


def restore(first, reread, page, fold=lambda text: text):
    """reread with the runs of first it lacks put back, or None when there are none.

    A re-read skips a clause between two commas now and then, but it also rightly
    drops what the first OCR stuttered (いよいよいよ…). So a run comes back only when
    another engine reads it on the page (page: words(fold(its text))) together with
    the characters before or after it, and the re-read put nothing in its place."""
    a, _ = _squeeze(first)
    b, at = _squeeze(reread)
    out, found = reread, False
    for op, i1, i2, j1, _ in reversed(SequenceMatcher(None, a, b, autojunk=False).get_opcodes()):
        if op != 'delete' or i2 - i1 < 3:
            continue
        # …前に、死は心に、な… can lose 死は心に、 or に、死は心: the same line either way.
        while i1 and a[i1 - 1] == a[i2 - 1]:
            i1, i2, j1 = i1 - 1, i2 - 1, j1 - 1
        while not _read_elsewhere(a, i1, i2, words(fold(b)), page, fold):
            if i2 == len(a) or a[i1] != a[i2]:
                break
            i1, i2, j1 = i1 + 1, i2 + 1, j1 + 1
        else:
            here = at[j1 - 1] + 1 if j1 else 0     # the spaces of the re-read stay after the run
            out, found = out[:here] + a[i1:i2] + out[here:], True
    # Two readings of different lines (small print of a catalog) have nothing to give each other.
    if not found or SequenceMatcher(None, a, _squeeze(out)[0], autojunk=False).ratio() < 0.85:
        return None
    return out
