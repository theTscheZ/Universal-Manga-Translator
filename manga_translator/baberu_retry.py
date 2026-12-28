"""Cross-check horizontal Baberu readings against tighter views of the same pixels."""

import re
import unicodedata
from difflib import SequenceMatcher

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import baberu


def _normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().replace("’", "'").split())


def punctuation_loop(text):
    """A long decoder loop without any letters is not a usable transcription."""
    symbols = "".join(text.split())
    return (len(symbols) >= 24 and len(set(symbols)) <= 3
            and all(unicodedata.category(c).startswith("P") for c in symbols))


def missing_brackets(gray, text):
    """Detect opposed square brackets lost in a mixed-symbol transcription."""
    if ("[" in text and "]" in text) or not re.search(r"[^\w\s.,!?']", text):
        return False
    _, tags, stats, _ = cv2.connectedComponentsWithStats((gray < 155).astype(np.uint8))
    left, right = [], []
    for i, (x, y, w, h, _) in enumerate(stats[1:], 1):
        if not (10 <= h <= 44 and 4 <= w <= .45*h and x > 0 and y > 0):
            continue
        glyph = tags[y:y+h, x:x+w] == i
        if not (glyph[:h//4].any(axis=0).all() and glyph[-(h//4):].any(axis=0).all()):
            continue
        middle = glyph[h//4:3*h//4]
        for side, dest in ((middle, left), (middle[:, ::-1], right)):
            if side[:, :2].any(axis=1).all() and not side[:, (w+1)//2:].any():
                dest.append((x, y, h))
    return any(b-x >= 2*h and abs(t-y) <= 1 and abs(k-h) <= 1
               for x, y, h in left for b, t, k in right)


def bracket_note(gray, original, assets):
    """Recheck a bracketed heading separately from an already legible note."""
    ink = gray < 155
    bands = _line_bands(ink)
    if not 3 <= len(bands) <= 8 or np.mean(gray > 225) < .70:
        return None
    top, end = bands[0]
    if not missing_brackets(gray[:end+1], original):
        return None
    header = _ink_box(ink, top, end, 0)
    body = _ink_box(ink, bands[1][0], bands[-1][1], 0)
    if min(header[0], body[0], top, len(gray)-body[3]) < 3:
        return None

    def confirm(box, pad):
        crop = Image.fromarray(gray).crop(box).convert("RGB")
        return _agree(ImageOps.expand(crop, border=pad, fill="white"), assets, 3)

    title = confirm(header, max(4, round((end-top)*.45)))
    if not title or not re.fullmatch(r"[^\w\[\]]*\[[^\[\]]+\]", title):
        return None
    # A doubled opening quote can occur in both passes. Only collapse it
    # when the actual row has exactly two matching raised punctuation marks.
    if title.count('"') == 3 and re.search(r'"\s+"', title):
        _, _, stats, _ = cv2.connectedComponentsWithStats(ink[top:end].astype(np.uint8))
        raised = [(y, w, h) for x, y, w, h, area in stats[1:]
                  if y+h <= .45*(end-top) and w > h and area >= 4]
        if len(raised) != 2 or raised[0] != raised[1]:
            return None
        title = re.sub(r'"\s+"', '"', title, count=1)
    if title.count('"') % 2 or not re.search("[A-Za-z]{2,}", title):
        return None
    rest = confirm(body, 3)
    if not rest or len(_letters(rest)) < 20 or suspicious_english(rest):
        return None
    # Preserve the whole body including punctuation. Only a single extra
    # leading letter from the misread opening bracket may disappear.
    if not _normalized(original).endswith(" "+_normalized(rest)):
        return None
    text = title+" "+rest
    if not re.fullmatch(r"[a-z]?" + re.escape(_letters(text)), _letters(original)):
        return None
    return text, (header[0], top, header[2]-header[0], end-top)


def short_ending(gray, found, original, assets):
    """Resolve one ambiguous letter in a short two-line reply."""
    bands = _line_bands(found.letters)
    if len(bands) != 2 or not 6 <= len(_letters(original)) <= 18:
        return None
    clean = np.where(found.erase, gray, 255).astype(np.uint8)

    def view(top, end, stretch):
        cols = np.flatnonzero(found.letters[top:end].any(axis=0))
        line = clean[top:end, cols[0]:cols[-1]+1]
        if stretch:
            line = cv2.resize(line, None, fx=1.5, fy=1, interpolation=cv2.INTER_LINEAR)
        return ImageOps.expand(Image.fromarray(line).convert("RGB"), border=3, fill="white")

    text = _agree(view(bands[0][0], bands[-1][1], False), assets, 3)
    if not text or _letters(text) == _letters(original):
        return None
    old, new = _normalized(original), _normalized(text)
    if len(old) != len(new) or sum(a != b for a, b in zip(old, new)) != 1:
        return None
    tail = new.split()[-1]
    if (new[:-len(tail)] != old[:-len(tail)] or not 2 <= len(_letters(tail)) <= 4
            or not _letters(tail).isalpha() or not _letters(old[-len(tail):]).isalpha()):
        return None
    last = _agree(view(*bands[-1], True), assets, 3)
    return text if last and _normalized(last) == tail else ""


def final_line(gray, found, original, assets):
    """Resolve a single substitution in a distorted final word box."""
    bands = _line_bands(found.letters)
    if not 3 <= len(bands) <= 8 or not 25 <= len(_letters(original)) <= 140:
        return None
    clean = np.where(found.erase, gray, 255).astype(np.uint8)

    def read(top, end):
        cols = np.flatnonzero(found.letters[top:end].any(axis=0))
        line = clean[top:end, cols[0]:cols[-1]+1]
        crop = ImageOps.expand(Image.fromarray(line).convert("RGB"), border=6, fill="white")
        return _agree(crop, assets, 3)

    text = read(bands[0][0], bands[-1][1])
    if not text:
        return None
    old, new = _letters(original), _letters(text)
    if len(old) != len(new) or sum(a != b for a, b in zip(old, new)) != 1:
        return None
    tail = _letters(text.split()[-1])
    if (len(tail) < 4 or old[:-len(tail)] != new[:-len(tail)]
            or not tail.isalpha() or not old[-len(tail):].isalpha()):
        return None
    last = read(*bands[-1])
    if last and _letters(last).endswith(tail) and new.endswith(_letters(last)):
        return text
    return ""


def list_heading(gray, boxes, original, assets):
    """Cross-check a long heading above a short, right-aligned list."""
    tokens = original.split()
    if not 6 <= len(boxes) <= 30 or len(tokens) != len(boxes):
        return None
    size = int(np.median([h for x, y, w, h in boxes]))
    if size < 9 or any(min(x, y) < 0 or x+w > gray.shape[1] or y+h > gray.shape[0]
                       or not .65*size <= h <= 1.4*size for x, y, w, h in boxes):
        return None
    rows = []
    for i, (x, y, w, h) in enumerate(boxes):
        if not rows or y > boxes[rows[-1][0]][1] + .6*size:
            rows.append([])
        rows[-1].append(i)
    if len(rows) < 3 or len(rows[0]) < 2 or any(len(row) < 2 for row in rows[1:]):
        return None
    ends = [boxes[row[-1]][0] + boxes[row[-1]][2] for row in rows[1:]]
    if np.ptp(ends) > .5*size or min(boxes[row[0]][0] for row in rows[1:]) < boxes[0][0]+size:
        return None
    first = rows[0]
    if not any(len(tokens[i]) >= 8 for i in first):
        return None

    def read(indices, pad):
        rects = [boxes[i] for i in indices]
        left, top = min(x for x,y,w,h in rects), min(y for x,y,w,h in rects)
        right, bottom = max(x+w for x,y,w,h in rects), max(y+h for x,y,w,h in rects)
        crop = Image.fromarray(gray[top:bottom, left:right]).convert("RGB")
        return _agree(ImageOps.expand(crop, border=pad, fill="white"), assets, 3)

    line = read(first, 6)
    if not line or len(line.split()) != len(first):
        return None
    changes = [(i, word) for i, word in enumerate(line.split()) if _normalized(word) != _normalized(tokens[i])]
    if len(changes) != 1:
        return None
    index, word = changes[0]
    old = tokens[index]
    if not (word.isascii() and word.isalpha() and old.isalpha() and min(len(word), len(old)) >= 8
            and abs(len(word)-len(old)) <= 2 and word[:3].lower() == old[:3].lower()
            and word[-3:].lower() == old[-3:].lower()):
        return None
    if _normalized(read([index], 3) or "") != _normalized(word):
        return ""
    tokens[index] = word
    return " ".join(tokens)


def missing_letter(gray, boxes, original, assets):
    """Require an extra tall component, a word read and a matching full line."""
    tokens = original.split()
    if len(tokens) != len(boxes) or len(tokens) < 2:
        return None

    def read(left, top, right, bottom):
        crop = gray[max(0, top-2):bottom+2, max(0, left-2):right+2]
        view = ImageOps.expand(Image.fromarray(crop), border=4, fill=255)
        return baberu.read(view.convert("RGB"), assets).strip()

    for i, ((x, y, w, h), token) in enumerate(zip(boxes, tokens)):
        if not (9 <= h <= 48 and re.fullmatch(r"[(]?[A-Z]{4,16}[)]?", token)):
            continue
        line = [j for j, (_, t, _, v) in enumerate(boxes) if abs(t+v/2-y-h/2) < .45*h]
        if len(line) < 2 or line != list(range(line[0], line[-1]+1)):
            continue
        ink = gray[max(0, y-1):y+h+1, max(0, x-1):x+w+1] < 90
        if not ink.size:
            continue
        stats = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=4)[2][1:]
        if np.count_nonzero(stats[:, 3] >= .65*h) != len(token)+1:
            continue
        word = read(x, y, x+w, y+h)
        if len(word) != len(token)+1 or not any(
                'A' <= ch <= 'Z' and word[:k]+word[k+1:] == token for k, ch in enumerate(word)):
            continue
        tokens[i] = word
        bounds = [boxes[j] for j in line]
        row = read(min(a for a, _, _, _ in bounds), min(b for _, b, _, _ in bounds),
                   max(a+c for a, _, c, _ in bounds), max(b+d for _, b, _, d in bounds))
        if _normalized(row) != _normalized(" ".join(tokens[j] for j in line)):
            return ""
        return " ".join(tokens)
    return None


# Narrow English checks, not a grammar validator. These only spend another
# local image read: e.g. "can't off the ..." or "didn't down the ...".
# A genuine use such as "didn't down the drink" must still be kept if the
# pixels do not produce a better, consistent transcription.
_MISSING_VERB = re.compile(
    r"\b(?:didn't|doesn't|don't|can't|couldn't|won't|wouldn't|shouldn't|mustn't)\s+"
    r"(?:down|through|across|along|toward[s]?|off|into|onto)\s+"
    r"(?:a|an|the|my|your|his|her|our|their)\s+[a-z]+\b"
)


def broken_latin_quote(text):
    """Long Latin dialogue with an unmatched corner quote is a retry signal."""
    value = _normalized(text)
    pairs = (("「", "」"), ("『", "』"))
    return (any(value.startswith(opener) and value.count(opener) > value.count(closer)
                for opener, closer in pairs)
            and len(re.findall(r"[a-z]+", value)) >= 9)


def suspicious_english(text):
    """Recognize high-signal malformed multi-word Latin dialogue cheaply."""
    return broken_latin_quote(text) or bool(_MISSING_VERB.search(_normalized(text)))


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


def numeric_rows(gray, ink, original, assets):
    """Verify a small numeric caption at line and isolated word scales."""
    def read(patch, pad):
        image = ImageOps.expand(Image.fromarray(patch), border=pad, fill=255).convert("RGB")
        text = unicodedata.normalize("NFKC", baberu.read(image, assets))
        return " ".join(text.replace("【", "[").replace("】", "]").split())

    bands = _line_bands(ink)
    if not 2 <= len(bands) <= 3:
        return None
    result = []
    for top, end in bands:
        cols = np.flatnonzero(ink[top:end].any(axis=0))
        groups = np.split(cols, np.flatnonzero(np.diff(cols) > .36*(end-top))+1)
        if not 2 <= len(groups) <= 7:
            return None
        line = gray[top:end, cols[0]:cols[-1]+1]
        text = read(line, 9)
        if (not re.fullmatch(r"[a-zA-Z0-9 .%\[\]-]+", text) or len(text.split()) != len(groups)
                or not re.search(r"\d", text) or text != read(line, 12)):
            return None
        for word, span in zip(text.split(), groups):
            part = gray[top:end, span[0]:span[-1]+1]
            if read(part, 6).casefold() != word.casefold():
                return None
            if any(c.isdigit() for c in word):
                if not re.fullmatch(r"(?:\d+|\[\d+\])", word) or read(part, 3) != word:
                    return None
                # A bracket or a merged digit must not silently change the count.
                count, _, stats, _ = cv2.connectedComponentsWithStats((part < 155).astype(np.uint8))
                if count-1 != len(word) or np.any(stats[1:, 3] < .55*(end-top)):
                    return None
        result.append(text)
    text = " ".join(result)
    before, after = (re.findall(r"\d+", s) for s in (original, text))
    if (len(before) != len(after) or not re.search(r"[A-Za-z]", text)
            or not any(a == b for a, b in zip(before, after))
            or any(len(a) == len(b) and a != b for a, b in zip(before, after))):
        return None
    return text


def separated_blocks(crop, ink, original, assets):
    """A small, often tilted aside can disappear in the square full-balloon input.

    None means ordinary spacing. An empty string means a detected split failed
    verification, so the full reading cannot be cleared by a language vote.
    """
    bands = _line_bands(ink)
    if not 3 <= len(bands) <= 14 or len(_letters(original)) < 10:
        return None
    size = float(np.median([end - start for start, end in bands]))
    gap, seam = max((b - a, (a + b) // 2) for (_, a), (b, _) in zip(bands, bands[1:]))
    if gap < max(8, size * 1.65):
        return None
    boxes = [_ink_box(ink, start, end, 3) for start, end in ((0, seam), (seam, crop.height))]
    if any(not box or box[2] - box[0] < size * 2 or box[3] - box[1] < size for box in boxes):
        return None
    pieces = []
    for box in boxes:
        piece = _agree(crop.crop(box), assets, 5)
        if not piece or not re.fullmatch("[a-z0-9]{2,}", _letters(piece)) or suspicious_english(piece):
            return ""
        pieces.append(piece)
    # At least one complete block must also be anchored in the initial read.
    first, last = map(_letters, pieces)
    key = _letters(original)
    if not ((len(first) >= 5 and key.startswith(first)) or (len(last) >= 5 and key.endswith(last))):
        return ""
    return " ".join(pieces)


def _confirmed_groups(original, tight, pieces):
    """Trust a complete reread only when each half also has an independent anchor."""
    if not tight or _normalized(tight) != _normalized(" ".join(pieces)):
        return False
    before, after = _letters(original), _letters(tight)
    if (len(after) < 32 or not .85*len(before) <= len(after) <= 1.15*len(before)
            or not re.fullmatch("[a-z]+", after) or re.search(r"\d", original)
            or suspicious_english(tight) or broken_latin_quote(tight)
            or SequenceMatcher(None, after, before, autojunk=False).ratio() < .65):
        return False
    # Anchor both groups in order. A repeated fragment cannot supply both anchors.
    remaining = _normalized(original)
    for piece in pieces:
        words = re.findall(r"[a-z]{4,}", _normalized(piece))
        if not words:
            return False
        match = re.search(r"\b(?:" + "|".join(words) + r")\b", remaining)
        if not match:
            return False
        remaining = remaining[match.end():]
    return True


def retry(crop, ink, original, stable, assets, *, plausibility=None):
    """Return a confirmed alternative, its source, and whether recheck found disagreement."""
    broken_quote = broken_latin_quote(original)
    suspicious = broken_quote or suspicious_english(original)
    if len(_letters(original)) < (12 if suspicious else 18):
        return None, None, False
    bands = _line_bands(ink)
    if len(bands) < (1 if broken_quote else 2 if suspicious else 3):
        return None, None, broken_quote
    margin = max(2, min(6, round(float(np.median([y2-y1 for y1, y2 in bands])) * .35)))
    tight = _ink_box(ink, 0, ink.shape[0], margin)
    if tight is None:
        return None, None, False
    area_ratio = (tight[2] - tight[0]) * (tight[3] - tight[1]) / (crop.width * crop.height)
    if stable and not suspicious and area_ratio > .82:
        return None, None, False
    if suspicious and not broken_quote and len(bands) >= 3:
        # Soft antialiased letters may repeat the same substitution with
        # different padding. Verify the proposed verb against the ink itself.
        bounds = _ink_box(ink, 0, ink.shape[0], 0)
        soft = ImageOps.expand(crop.crop(bounds), border=2, fill="white")
        hard = Image.fromarray(np.where(ink, 0, 255).astype(np.uint8)).crop(bounds).convert("RGB")
        first = " ".join(baberu.read(soft, assets).split())
        second = baberu.read(ImageOps.expand(hard, border=5, fill="white"), assets)
        if (_normalized(first) == _normalized(second) and _close(first, original)
                and not suspicious_english(first)):
            return first, "Zeilen mit und ohne Graustufen", False
    tighter = _agree(crop.crop(tight), assets, margin)

    def preferable(candidate):
        if suspicious and suspicious_english(candidate):
            return False
        if _close(candidate, original):
            return True
        # A badly garbled first result can be far from the true text. Only
        # the narrow malformed-quote case may use such a different read,
        # and only with agreeing image passes and a positive local check.
        if not (broken_quote and plausibility):
            return False
        key = _letters(candidate)
        return (.70 <= len(key) / len(_letters(original)) <= 1.35
                and re.fullmatch(r"[a-z0-9]+", key) is not None
                and len(re.findall(r"[a-z]+", _normalized(candidate))) >= 6
                and plausibility("en", [candidate]) == [True])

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
                if not broken_quote and area_ratio < .55 and _confirmed_groups(original, tighter, pieces):
                    return combined, "Enger Ausschnitt und beide Zeilengruppen", False
    # Stable independent reads may confirm an uncommon but genuine phrase.
    # A grammar heuristic alone must not reject or rewrite it.
    if suspicious and not broken_quote and tighter and _normalized(tighter) == _normalized(original):
        return None, None, not stable
    return None, None, True


def rescue(crop, assets, original=""):
    """Retry a localized English block. Require two matching independent reads."""
    gray = crop.convert("L")
    pixels = np.asarray(gray)
    if np.median(pixels) < 100:
        gray = ImageOps.invert(gray)
    gray = ImageOps.autocontrast(gray)
    ink = np.asarray(gray) < 145
    if not .015 < ink.mean() < .55:
        return None
    box = _ink_box(ink, 0, gray.height, 2)
    if not box:
        return None
    tight = gray.crop(box)
    scale = min(3, 900 / max(tight.size))
    enlarged = tight.resize(tuple(max(1, round(n * scale)) for n in tight.size), Image.Resampling.LANCZOS)

    def read(image):
        padded = ImageOps.expand(image, border=8, fill="white").convert("RGB")
        return " ".join(baberu.read(padded, assets).split())

    def valid(text):
        key = _letters(text)
        return (len(key) >= 4 and len(set(key)) >= 3 and re.fullmatch("[a-z0-9]+", key)
                and not suspicious_english(text) and (not original or _close(text, original)))

    first = read(enlarged)
    # Counteract right-leaning comic lettering with space for the shifted rows.
    width, height = enlarged.size
    straight = enlarged.transform((width + round(.25 * height), height), Image.Transform.AFFINE,
                                  (1, -.25, 0, 0, 1, 0), Image.Resampling.BICUBIC, fillcolor=255)
    second = read(straight)
    if valid(first) and _normalized(first) == _normalized(second):
        return first
    bands = _line_bands(ink)
    if 2 <= len(bands) <= 4 and (valid(first) or valid(second)):
        pieces = [read(gray.crop(_ink_box(ink, top, bottom, 2))) for top, bottom in bands]
        combined = " ".join(pieces)
        if all(pieces) and valid(combined) and _normalized(combined) in {_normalized(first), _normalized(second)}:
            return combined
    return None
