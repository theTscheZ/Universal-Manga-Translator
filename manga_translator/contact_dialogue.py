"""Recover and replace an entire narrow balloon when lettering touches nearby art."""

from dataclasses import dataclass
import re
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import baberu, render


@dataclass
class Candidate:
    rows: tuple
    erase: np.ndarray
    safe: np.ndarray
    glyph_height: int
    repaired_positions: bool = False


def clipped_row(gray, region, reading):
    """Find strokes cut out of a regular balloon mask at either end of a row."""
    if region.detected_text or region.extra_outline or reading.vertical:
        return False
    rows = render.line_bounds(reading.words)
    if len(rows) < 2:
        return False
    valid = region.mask > 0
    h, w = valid.shape
    dark = region.crop(gray) < 155
    excluded = dark & ~valid
    for left, top, right, bottom in rows:
        size = bottom-top
        if not 7 <= size <= 40 or top < 3 or bottom+3 >= h:
            continue
        for side, missing, strokes, margin in (
                (valid, excluded, dark, left),
                (valid[:, ::-1], excluded[:, ::-1], dark[:, ::-1], w-right)):
            # Estimate the original wall from the blank paper just above
            # and below the line. A connected stem can push it inward.
            outside = side[[top-3, top-2, bottom+1, bottom+2]]
            if not outside.any(axis=1).all():
                continue
            walls = outside.argmax(axis=1)
            if np.ptp(walls) > .6*size or margin > max(walls)+1.2*size:
                continue
            # A crossbar can extend past the word box into the two-pixel
            # erase guard even with white paper between it and the wall.
            if 2 <= margin < w:
                for row in (top, top+1, bottom-2, bottom-1):
                    start = int(side[row].argmax()) + 1
                    if start < margin and side[row, start:margin+1].all() and strokes[row, start:margin+1].all():
                        return True
            prediction = np.linspace(walls[:2].mean(), walls[2:].mean(), size+2)
            zone = np.arange(w)[None, :] - prediction[:, None]
            intrusion = missing[top-1:bottom+1] & (zone >= .5) & (zone <= size)
            if intrusion.sum() >= .5*size and np.any(intrusion & (zone >= .18*size)):
                return True
            # A thin terminal stroke may leave only two columns of ink
            # inside the crop. Look for an abrupt step at the baseline.
            for edge, reference in ((top, walls[:2]), (bottom-2, walls[2:])):
                if np.ptp(reference) == 0:
                    start = reference[0]
                    if missing[edge:edge+2, start:start+2].sum() == 4:
                        return True
    return False


def _repair_edge_box(words, width):
    """Align one narrow, trailing-off-canvas glyph to its intact row neighbor."""
    if len(words) < 5:
        return None
    nominal = float(np.median([h for _, _, _, h in words]))
    anomalies = [i for i, (x, _, w, h) in enumerate(words)
                 if .25 * nominal <= w <= .75 * nominal and h >= 1.55 * nominal
                 and (-3 <= x < 0 or width < x+w <= width+3)]
    if len(anomalies) != 1:
        return None
    index = anomalies[0]
    x, y, w, h = words[index]
    candidates = [(yy, hh) for j, (xx, yy, ww, hh) in enumerate(words) if j != index
                  and .75 * nominal <= hh <= 1.25 * nominal and ww >= nominal
                  and 0 <= xx < xx+ww <= width
                  and abs((y+h/2) - (yy+hh/2)) <= .30 * nominal
                  and yy >= y and yy+hh <= y+h
                  and 0 <= max(xx-(x+w), x-(xx+ww)) <= 1.25 * nominal]
    if len(candidates) != 1:
        return None
    top, height = candidates[0]
    left = max(0, x)
    right = min(width, x+w)
    fixed = list(words)
    fixed[index] = (left, top, right-left, height)
    return fixed


def _crossing_strokes(dark, zone, height):
    """Keep broad diagonal strokes that continue well beyond a contact zone."""
    radius = max(6, round(.65*height))
    result = np.zeros_like(dark)
    for slope in (-1, 1):
        kernel = np.zeros((2*radius+1, 2*radius+1), np.uint8)
        delta = slope * round(radius/2)
        cv2.line(kernel, (0, radius-delta), (2*radius, radius+delta), 1, 2)
        strokes = cv2.morphologyEx(dark.astype(np.uint8), cv2.MORPH_OPEN, kernel,
                                   borderType=cv2.BORDER_CONSTANT, borderValue=0)
        _, labels = cv2.connectedComponents(strokes)
        for i in np.unique(labels[zone & (strokes > 0)]):
            part = labels == i
            if np.count_nonzero(part & ~zone) >= height*2:
                result |= part
    fringe = cv2.dilate(result.astype(np.uint8), np.ones((3, 1), np.uint8)) > 0
    return fringe & dark


def candidate(gray, region, reading, threshold, *, allow_position_repair=False):
    """Make a bounded overpaint stencil from originally located word rows."""
    _, _, w, h = region.box
    if not (region.extra_outline and not region.detected_text and not reading.vertical
            and 34 <= w <= 105 and h >= 1.45 * w):
        return None
    repaired = _repair_edge_box(reading.words, w) if allow_position_repair else None
    rows = tuple(render.line_bounds(repaired or reading.words))
    if not 4 <= len(rows) <= 8:
        return None
    glyph_height = round(float(np.median([y2-y1 for _, y1, _, y2 in rows])))
    if not 8 <= glyph_height <= 23 or any(
            x1 < 0 or y1 < 0 or x2 > w or y2 > h or y2-y1 < .60 * glyph_height
            or y2-y1 > 1.60 * glyph_height or x2-x1 < glyph_height
            for x1, y1, x2, y2 in rows):
        return None
    if any(not 2 <= after[1]-before[3] <= .9 * glyph_height for before, after in zip(rows, rows[1:])):
        return None
    gray = region.crop(gray)
    mask = region.mask > 0
    dark = gray < threshold
    top = max(0, rows[0][1] - glyph_height // 2)
    bottom = min(h, rows[-1][3] + glyph_height // 2)
    local_paper = gray[top:bottom][mask[top:bottom]]
    if not len(local_paper) or np.mean(local_paper >= 225) < .57:
        return None

    missing_ink = dark & ~mask
    zone = np.zeros_like(mask)
    touched = []
    reach = max(3, round(glyph_height * .35))
    extension = max(3, round(glyph_height * 1.12))
    for index, (x1, y1, x2, y2) in enumerate(rows):
        right = np.count_nonzero(missing_ink[y1:y2, max(0, x2-1):min(w, x2+reach)])
        left = np.count_nonzero(missing_ink[y1:y2, max(0, x1-reach):min(w, x1+1)])
        trailing = right >= max(3, glyph_height // 4)
        leading = left >= max(3, glyph_height // 4)
        if trailing or leading:
            touched.append(index)
        a = max(0, x1 - (extension if leading else 2))
        b = min(w, x2 + (extension if trailing else 2))
        zone[max(0, y1-2):min(h,y2+2), a:b] = True
    # True contact is limited to few adjoining rows, not throughout the art.
    if not touched or len(touched) > 2 or any(b != a+1 for a,b in zip(touched,touched[1:])):
        return None
    erase = zone & (gray < 245)
    if repaired:
        strokes = _crossing_strokes(dark, zone, glyph_height)
        erase &= ~strokes
    if not erase.any() or np.count_nonzero(erase & ~mask) > glyph_height ** 2 * len(touched):
        return None
    protected = cv2.dilate((dark & ~erase).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    safe = ((mask & (gray >= 225)) | zone) & ~protected
    safe[:top] = safe[bottom:] = False
    safe[:, [0, -1]] = False
    return Candidate(rows, erase, safe.astype(np.uint8), glyph_height, bool(repaired))


def _key(text):
    return "".join(char for char in unicodedata.normalize("NFKC", text).casefold() if char.isalnum())


def full_read(image, region, found, partial, assets):
    """Both unmasked crops must agree and retain the established clean lines."""
    x, y, w, h = region.box
    left = min(rect[0] for rect in found.rows)
    right = max(rect[2] for rect in found.rows)
    start, end = found.rows[0][1], found.rows[-1][3]
    height = found.glyph_height
    partial = _key(partial)
    if len(partial) < 6:
        return None
    readings = []
    for up, down, extra in ((.35, .64, 1.), (.45, .5, .35)):
        bounds = (x+max(0,left-round(.45*height)), y+max(0,start-round(up*height)),
                  x+min(w,right+round(extra*height)), y+min(h,end+round(down*height)))
        crop = ImageOps.expand(image.crop(bounds), border=5, fill="white")
        text = " ".join(baberu.read(crop, assets).split())
        key = _key(text)
        if (not re.fullmatch(r'''[A-Za-z0-9 ,.!?‘'’—–-]+''', text)
                or not key.endswith(partial) or not 2 <= len(key)-len(partial) <= 12):
            return None
        readings.append(text)
    return readings[0] if _key(readings[0]) == _key(readings[1]) else None


def replace(rgb, region, found, text, fonts, *, custom_fonts=None, dry_run=False, compact=False):
    """Overpaint only the audited rows, then render the German as one block."""
    source = region.crop(rgb)
    y1 = max(0, found.rows[0][1] - found.glyph_height // 2)
    y2 = min(source.shape[0], found.rows[-1][3] + found.glyph_height // 2)
    font = custom_fonts / "BoldItalic.ttf" if custom_fonts else fonts / "ComicNeue-BoldItalic.ttf"
    layout = render._layout(render._words(text), found.safe[y1:y2], (font, font),
                            max(11, min(34, round(found.glyph_height * 1.55))), min_size=9)
    if layout is None and compact:
        layout = render.compact_layout(render._words(text), found.safe[y1:y2], (font, font), 14)
    if layout is None:
        return "text_passt_nicht", "BoldItalic", None
    if not dry_run:
        safe = found.safe > 0
        white = source[safe & ~found.erase]
        color = np.median(white, axis=0).astype(np.uint8) if len(white) else np.array((255, 255, 255), np.uint8)
        source[found.erase] = color
        glyphs = Image.new("L", (source.shape[1], y2-y1))
        render._draw_lines(ImageDraw.Draw(glyphs), layout, 255)
        alpha = np.asarray(glyphs)[...,None].astype(float) / 255
        visible = (alpha[...,0] > 0) & safe[y1:y2]
        piece = source[y1:y2]
        piece[visible] = np.round(piece[visible]*(1-alpha[visible]) + 25*alpha[visible]).astype(np.uint8)
    return "übersetzt", "BoldItalic", "rand_erzwungen" if found.repaired_positions else "lokal_uebermalt"
