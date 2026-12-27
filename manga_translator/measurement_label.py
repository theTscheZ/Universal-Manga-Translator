"""Small two-level captions with numeric units cut by a detector boundary."""

from dataclasses import dataclass
import re
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import baberu, small_print
from .footer_lettering import Candidate


@dataclass
class Label:
    box: tuple
    header: Candidate
    values: Candidate


def _line(gray, box, top, end):
    size = end-top
    ink = gray < 155
    cols = np.flatnonzero(ink[top:end].any(axis=0))
    gaps = np.diff(cols)-1
    wide = gaps[gaps >= max(4, .25*size)]
    if not len(wide):
        return None
    groups = np.split(cols, np.flatnonzero(gaps >= max(4, .25*size, .72*np.median(wide)))+1)
    words = [(int(g[0]), int(g[-1])+1) for g in groups]
    if any(b-a > 8*size or ink[top:end, a:b].any(axis=1).sum() < .5*size for a, b in words):
        return None
    return Candidate(box, gray, ink, words, (top, end))


def detect(rgb, box, *, extend=False):
    x, y, w, h = box
    if min(x, y) < 0 or not (24 <= h <= 82 and w >= 6*h):
        return None
    crop = rgb[y:y+h+(h//2 if extend else 0), x:x+w]
    if crop.shape[1] != w or crop.shape[0] < h:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    rows = np.flatnonzero((gray < 155).any(axis=1))
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > 1)+1)
    if len(bands) < 2:
        return None
    a, b = bands[:2]
    if not (a[0] >= 3 and 12 <= len(a) <= 32 and 9 <= len(b) <= .8*len(a)
            and 3 <= b[0]-a[-1]-1 <= len(a)):
        return None
    height = int(b[-1])+3
    if (height > len(gray) or (extend and not b[0] < h <= b[-1]+1)
            or (not extend and height != h) or (len(bands) > 2 and bands[2][0] < height)):
        return None
    gray = gray[:height]
    ink = gray < 155
    near = cv2.dilate(ink.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    if (ink[:, :3].any() or ink[:, -3:].any() or np.min(gray[~near]) < 227
            or np.median(gray[~near]) < 250 or np.ptp(crop[:height], axis=2).max() > 12):
        return None
    split = int((a[-1]+1+b[0])//2)
    header = _line(gray[:split], (x, y, w, split), int(a[0]), int(a[-1])+1)
    values = _line(gray[split:], (x, y+split, w, height-split), int(b[0])-split, int(b[-1])+1-split)
    if not header or not values or not (3 <= len(header.words) <= 10 and 2 <= len(values.words) <= 8):
        return None
    if (abs(header.words[0][0]-values.words[0][0]) > .4*len(a)
            or header.words[-1][1]-header.words[0][0] < .8*w or values.words[-1][1] > .8*w):
        return None
    return Label((x, y, w, height), header, values)


def _bracket(ink):
    """Identify a square bracket at the right edge, independently of transcription."""
    cols = np.flatnonzero(ink.any(axis=0))
    gaps = np.flatnonzero(np.diff(cols) > 1)
    if not len(gaps):
        return None
    start = int(cols[gaps[-1]+1])
    part = ink[:, start:]
    part = part[part.any(axis=1)]
    h, w = part.shape
    if not (4 <= w <= .45*h and h >= .5*len(ink) and part[0].all() and part[-1].all() and part[:, -1].all()
            and not part[h//4:3*h//4, :w//2].any()):
        return None
    return w


def _read_line(line, assets, units):
    words = line.words.copy()
    a, b = words[-1]
    closing = _bracket(line.ink[:, a:b]) if not units else None
    opening = None
    if closing:
        words[-1] = (a, b-closing-1)
        for i, (a, b) in enumerate(words):
            width = _bracket(line.ink[:, a:b][:, ::-1])
            if width:
                if opening is not None or abs(width-closing) > 1:
                    return None
                opening = i
                words[i] = (a+width+1, b)
        if opening is None:
            return None

    clean = line.image.copy()
    if opening is not None:
        clean[:, line.words[opening][0]:words[opening][0]] = 255

    def read(i, j, pad):
        patch = clean[:, words[i][0]:words[j-1][1]]
        rows = np.flatnonzero((patch < 155).any(axis=1))
        image = Image.fromarray(patch[rows[0]:rows[-1]+1]).convert("RGB")
        raw = baberu.read(ImageOps.expand(image, border=pad, fill="white"), assets)
        return unicodedata.normalize("NFKC", raw).strip()

    result = []
    for i, (a, b) in enumerate(words):
        word = read(i, i+1, 3)
        if not re.fullmatch(r"(?:[A-Za-z]+|[0-9]+|\([0-9]+\))", word) or word != read(i, i+1, 6):
            return None
        if word[0].isdigit() or word.startswith("("):
            _, _, stats, _ = cv2.connectedComponentsWithStats(line.ink[:, a:b].astype(np.uint8))
            if len(stats)-1 != len(word) or np.any(stats[1:, 3] < .55*(line.rows[1]-line.rows[0])):
                return None
        result.append(word)
    if units and not re.fullmatch(r"(?:[0-9]+ [A-Za-z]{1,4} ?)+", " ".join(result)):
        return None
    for i in range(0, len(words), 2):
        j = min(i+2, len(words))
        i = j-2
        for pad in (6, 9):
            if "".join(read(i, j, pad).split()) != "".join(result[i:j]):
                return None
    if opening is not None:
        result[opening] = "["+result[opening]
        result[-1] += "]"
    return " ".join(result)


def read(label, assets):
    values = _read_line(label.values, assets, True)
    if values:
        header = _read_line(label.header, assets, False)
        if header and re.search("[A-Za-z]", header):
            return header, values
    return None


def recover(rgb, records, assets):
    for record in records:
        if (record.get("baberu_recheck_status") != "kein_konsens" or record.get("vertical")
                or record.get("sound_effect") or record.get("status") != "ocr_unsicher"):
            continue
        label = detect(rgb, record["box"], extend=True)
        if not label:
            continue
        x, y, w, h = label.box
        if any(a < x+w and a+u > x and b < y+h and b+v > y
               for a, b, u, v in (r["box"] for r in records if r is not record)):
            continue
        result = read(label, assets)
        if result:
            header, units = result
            previous = re.findall(r"\d+", record.get("original", ""))
            if previous and previous != re.findall(r"\d+", header+" "+units):
                continue
            record.setdefault("baberu_first_pass", record.get("original", ""))
            record.update(original=header+" "+units, box=list(label.box), units=units,
                          status="offen", text_confirmed=True, glyph_mask="measurement_label",
                          baberu_recheck_status="bestätigt", reason="Beschriftung und Maße in Wortpaaren bestätigt")


def replace(rgb, label, text, units, fonts, **options):
    # The smaller measurement row is already correct if the target retains it.
    if not units or not text.endswith(" "+units):
        return "bildbereich_unsicher", None, None
    return small_print.replace(rgb, label.header, text[:-len(units)].rstrip(), fonts, **options)
