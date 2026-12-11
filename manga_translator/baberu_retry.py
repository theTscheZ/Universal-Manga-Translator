"""Cross-check horizontal Baberu readings against tighter views of the same pixels."""

import re
import unicodedata
from difflib import SequenceMatcher

import numpy as np
from PIL import ImageOps

from . import baberu


def _normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().replace("’", "'").split())


# Narrow English checks, not a grammar validator. These only spend another
# local image read: e.g. "can't off the ..." or "didn't down the ...".
# A genuine use such as "didn't down the drink" must still be kept if the
# pixels do not produce a better, consistent transcription.
_MISSING_VERB = re.compile(
    r"\b(?:didn't|doesn't|don't|can't|couldn't|won't|wouldn't|shouldn't|mustn't)\s+"
    r"(?:down|through|across|along|toward[s]?|off|into|onto)\s+"
    r"(?:a|an|the|my|your|his|her|our|their)\s+[a-z]+\b"
)


def suspicious_english(text):
    """Recognize high-signal malformed multi-word Latin dialogue cheaply."""
    return bool(_MISSING_VERB.search(_normalized(text)))


def _letters(value):
    return "".join(char for char in _normalized(value) if char.isalnum())


def _close(candidate, initial):
    first, second = _letters(candidate), _letters(initial)
    return (bool(first and second)
            and .76 <= len(first) / len(second) <= 1.28
            and SequenceMatcher(None, first, second, autojunk=False).ratio() >= .73
            and bool(re.search(r"[a-z]", first))
            and not re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", first))


def _ink_box(ink, top, bottom, margin):
    y, x = np.where(ink[top:bottom])
    if not len(x):
        return None
    return (max(0, int(x.min()) - margin), max(top, top + int(y.min()) - margin),
            min(ink.shape[1], int(x.max()) + 1 + margin), min(bottom, top + int(y.max()) + 1 + margin))


def _agree(crop, assets, margin):
    first = " ".join(baberu.read(crop, assets).split())
    if not _letters(first):
        return None
    second = baberu.read(ImageOps.expand(crop, border=margin, fill="white"), assets)
    return first if _normalized(first) == _normalized(second) else None


def _line_bands(ink):
    rows = np.flatnonzero(np.any(ink, axis=1))
    groups = np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1)
    return [(int(group[0]), int(group[-1]) + 1) for group in groups if len(group) >= 3]


def retry(crop, ink, original, stable, assets):
    """Return a confirmed alternative, its source, and whether recheck found disagreement."""
    suspicious = suspicious_english(original)
    if len(_letters(original)) < (12 if suspicious else 18):
        return None, None, False
    bands = _line_bands(ink)
    if len(bands) < (2 if suspicious else 3):
        return None, None, False
    margin = max(2, min(6, round(float(np.median([y2-y1 for y1, y2 in bands])) * .35)))
    tight = _ink_box(ink, 0, ink.shape[0], margin)
    if tight is None:
        return None, None, False
    area_ratio = (tight[2] - tight[0]) * (tight[3] - tight[1]) / (crop.width * crop.height)
    if stable and not suspicious and area_ratio > .82:
        return None, None, False
    tighter = _agree(crop.crop(tight), assets, margin)
    def preferable(candidate):
        return _close(candidate, original) and (not suspicious or not suspicious_english(candidate))

    if tighter and preferable(tighter):
        return tighter, "enger Ausschnitt", False

    # Read pairs/groups rather than isolated words, retaining enough context.
    # Split between rows so neither crop can lose or duplicate a line.
    if 4 <= len(bands) <= 14:
        middle = len(bands) // 2
        seam = (bands[middle - 1][1] + bands[middle][0]) // 2
        boxes = (_ink_box(ink, 0, seam, margin), _ink_box(ink, seam, ink.shape[0], margin))
        if all(box is not None for box in boxes):
            pieces = [_agree(crop.crop(box), assets, margin) for box in boxes]
            if all(pieces):
                combined = " ".join(pieces)
                if preferable(combined):
                    return combined, "Zeilengruppen", False
    # Stable independent reads may confirm an uncommon but genuine phrase.
    # A grammar heuristic alone must not reject or rewrite it.
    if suspicious and tighter and _normalized(tighter) == _normalized(original):
        return None, None, not stable
    return None, None, True
