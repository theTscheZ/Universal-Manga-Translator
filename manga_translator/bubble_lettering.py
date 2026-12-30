"""Recover small horizontal lines inside known light speech bubbles."""
from dataclasses import dataclass
import re
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import baberu, render


@dataclass
class Candidate:
    letters: np.ndarray
    erase: np.ndarray
    safe: np.ndarray
    height: int
    textured: bool = False
    leading_dash: bool = False


def manual_candidate(pixels, box, previous_box=None):
    """Only accept isolated, text-sized components on flat, near-white paper."""
    x, y, w, h = box
    crop = pixels[y:y+h, x:x+w]
    if min(w, h) < 12 or crop.shape[:2] != (h, w) or np.ptp(crop, axis=2).max() > 18:
        return None
    if previous_box:
        # Do not let a tighter frame strand part of the old text.
        a, b, c, d = previous_box
        old = pixels[b:b+d, a:a+c]
        rows, cols = np.where(old.min(axis=2) < 210)
        if np.any((cols+a < x) | (cols+a >= x+w) | (rows+b < y) | (rows+b >= y+h)):
            return None
    gray = crop.min(axis=2)
    if min(gray[:2].min(), gray[-2:].min(), gray[:, :2].min(), gray[:, -2:].min()) < 230:
        return None
    ink = (gray < 155).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink)
    heights = stats[1:, 3]
    if np.sum(heights >= 5) < 3 or ink.mean() > .38:
        return None
    size = int(np.median(heights[heights >= 5]))
    if (heights.max() > 2*size or stats[1:, 2].max() > 3*size
            or np.any(stats[1:, 4] > 2*size*size)):
        return None
    erase = cv2.dilate(ink, np.ones((5, 5), np.uint8)) > 0
    paper = gray[~erase]
    if paper.size < .25*w*h or paper.min() < 228 or np.percentile(paper, 10) < 246:
        return None
    return Candidate(ink > 0, erase, np.ones_like(ink), size)


def row_candidate(gray, region, *, split=False):
    """Reconstruct horizontal lines on plain paper without OCR word boxes."""
    crop = region.crop(gray)
    h, w = crop.shape
    valid = region.mask > 0
    paper = crop[valid] if split else crop
    if not (25 <= w <= 320 and 25 <= h <= 360 and paper.size and np.mean(paper > 225) > .62):
        return None
    raw = crop < 155
    _, tags, stats, _ = cv2.connectedComponentsWithStats(raw.astype(np.uint8))
    ids = [i for i, (x, y, width, height, area) in enumerate(stats[1:], 1)
           if 5 <= height <= min(44, h*.35) and width <= height*(6 if split else 5) and area >= height
           and y > 1 and y+height < h-1 and x >= 1 and x+width < w
           and valid[y:y+height, x:x+width].any()]
    if not 1 <= len(ids) <= 120:
        return None
    size = int(np.median(stats[ids, 3]))
    lines = np.flatnonzero(np.isin(tags, ids).any(axis=1))
    bands = np.split(lines, np.flatnonzero(np.diff(lines) > 2)+1)
    if len(bands) > 10 or any(not .55*size <= len(band) <= 1.6*size for band in bands):
        return None
    if any(b[0]-a[-1] > 1.8*size for a, b in zip(bands, bands[1:])):
        return None
    if len(bands) == 1 and (region.detected_text or w > 180 or h > 235):
        return None
    letters = np.isin(tags, ids)
    if region.detected_text and len(bands) >= 3:
        # A contour spanning the crop separates halftone dots from punctuation.
        # Only partition when all line-sized glyphs are on the same side.
        walls = np.flatnonzero(stats[:, 3] > 3*size)
        if len(walls) > 1:
            _, parts = cv2.connectedComponents((~np.isin(tags, walls[walls != 0])).astype(np.uint8),
                                                connectivity=4)
            paper_ids = np.unique(parts[letters])
            if len(paper_ids) == 1 and paper_ids[0]:
                valid &= parts == paper_ids[0]
    # A final letter can be cut out of the balloon mask. Interpolate the
    # side walls from blank rows directly above and below that one word.
    if len(bands) == 1:
        top, bottom = int(lines[0]), int(lines[-1])+1
        if top < 5 or bottom+5 >= h:
            return None
        spans = [np.flatnonzero(valid[y]) for y in (top-4, top-2, bottom+1, bottom+3)]
        if any(not len(s) for s in spans):
            return None
        left, right = max(s[0] for s in spans), min(s[-1] for s in spans)
        if right-left < size*2 or np.ptp([s[0] for s in spans]) > 4 or np.ptp([s[-1] for s in spans]) > 4:
            return None
        if letters[:, :left].any() or letters[:, right+1:].any():
            return None
        # A clipped mask can include the first pixel of the contour itself.
        # Keep any continuous dark columns on the wall untouched.
        for column in (left, right):
            if np.mean(raw[top-2:bottom+2, column]) > .8:
                if column == left:
                    left += 1
                else:
                    right -= 1
        letters[top:bottom, left:right+1] = raw[top:bottom, left:right+1]
    leading_dash = False
    # Keep dots, apostrophes and punctuation; require a clean margin around
    # each non-text component instead of erasing an entire row rectangle.
    for i, (x, y, width, height, area) in enumerate(stats[1:], 1):
        # A leading em dash can be wider than a capital. Only accept it
        # inside a split paragraph, at mid-height beside the first glyph.
        if (split and len(bands) >= 2 and size < width <= 2*size and height <= .3*size
                and area >= width and 1 < x and x+width < w-1
                and abs(y+height/2 - np.mean(bands[0])) <= .2*size
                and valid[y-1:y+height+1, x-1:x+width+1].all()):
            cols = np.flatnonzero(letters[bands[0]].any(axis=0))
            if len(cols) and 0 <= cols[0]-x-width <= .45*size:
                letters[tags == i] = True
                leading_dash = True
        if (1 <= area <= 2*size and height <= .75*size and width <= size and
                any(band[0]-size*.6 <= y <= band[-1]+size*1.65 for band in bands)
                and np.all(valid[y:y+height, x:x+width])):
            letters[y:y+height, x:x+width] |= tags[y:y+height, x:x+width] == i
    if not .008 <= letters.mean() <= .39:
        return None
    kernel = np.ones((3, 3), np.uint8)
    fringe = cv2.dilate(letters.astype(np.uint8), kernel) > 0
    other = raw & ~letters
    if len(bands) == 1:
        if np.any((fringe & other)[:, left:right+1]):
            return None
    elif np.any(fringe & other) or np.any(letters & ~valid):
        return None
    erase = letters | (fringe & valid & ~other & (crop < 240))
    safe = ((crop > 225) | erase) & valid & (cv2.dilate(other.astype(np.uint8), kernel) == 0)
    y, x = np.where(letters)
    window = np.zeros_like(safe)
    window[max(1, y.min()-size*2):min(h-1, y.max()+size*2+1),
           max(1, x.min()-size*2):min(w-1, x.max()+size*2+1)] = True
    return Candidate(letters, erase, (safe & window).astype(np.uint8), size, leading_dash=leading_dash)


def candidate(gray, region, *, open_rim=False):
    """Use connected ink and line geometry, not an engine's word positions."""
    crop = region.crop(gray)
    h, w = crop.shape
    if not (20 <= w <= 150 and 25 <= h <= 240):
        return None
    if open_rim and not (region.extra_outline and w <= 52 and h >= 2 * w):
        return None
    if open_rim:
        x, y, _, _ = region.box
        if x < 1 or np.mean(gray[y:y+h, x-1] < 155) < .92:
            return None
    valid = region.mask > 0
    if not valid.any():
        return None
    local_gray = crop[valid]
    textured = np.mean(local_gray > 225) < .76
    if textured and (open_rim or np.median(local_gray) < 188 or np.mean(local_gray < 120) > .09):
        return None
    # In a narrow panel-edge bubble an open glyph can be part of the panel
    # rule outside this box. The border outside the crop is never touched.
    raw = crop < 155
    # Screentone dots can look like hundreds of tiny characters at the
    # ordinary threshold. Use just high-contrast letter cores to find rows.
    ink = raw if open_rim else ((crop < 120) if textured else raw) & valid
    _, tags, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
    # Exclude balloon contours, continuous rules and unrelated large marks.
    glyphs = []
    for label, (x, y, width, height, area) in enumerate(stats[1:], 1):
        inset = 0 if open_rim else 2
        if (x >= inset and x + width <= w - 2 and y >= 3 and y + height <= h - 3
                and 5 <= height <= min(21, h / 5) and width <= 5 * height
                and area >= max(5, height * .8)):
            glyphs.append(label)
    core = np.isin(tags, glyphs)
    active = np.flatnonzero(core.any(axis=1))
    bands = np.split(active, np.flatnonzero(np.diff(active) > 2) + 1)
    if not 2 <= len(bands) <= 5 or any(len(band) < 5 for band in bands):
        return None
    nominal = int(np.median([len(band) for band in bands]))
    if (any(not .70 * nominal <= len(band) <= 1.4 * nominal for band in bands)
            or any(not 2 <= second[0] - first[-1] <= 1.25 * nominal
                   for first, second in zip(bands, bands[1:]))
            or not .22 * h <= np.mean(active) <= .74 * h):
        return None
    # Keep adjacent punctuation but never unrelated marks outside the rows.
    for band in bands:
        top, bottom = int(band[0]), int(band[-1]) + 1
        _, xs = np.where(core[top:bottom])
        left, right = int(xs.min()), int(xs.max()) + 1
        for label, (x, y, width, height, area) in enumerate(stats[1:], 1):
            if (area <= nominal * 2 and 1 <= height <= nominal * .75
                    and left - 1 <= x and x + width <= min(w-2, right + nominal)
                    and top - 1 <= y and y + height <= bottom + 2):
                glyphs.append(label)
    letters = np.isin(tags, glyphs)
    if textured:
        # Attach tiny low-contrast punctuation on the row baseline when
        # nearby dark cores are absent (e.g. the last dot of an ellipsis).
        _, fringe_tags, fringe_stats, _ = cv2.connectedComponentsWithStats((raw & valid).astype(np.uint8))
        for band in bands:
            top, bottom = int(band[0]), int(band[-1]) + 1
            _, xs = np.where(letters[top:bottom])
            left, right = int(xs.min()), int(xs.max()) + 1
            for label, (x, y, width, height, area) in enumerate(fringe_stats[1:], 1):
                if (left <= x <= right + nominal // 2 and bottom - 3 <= y < bottom
                        and 2 <= area <= 5 and width <= 3 and height <= 3):
                    letters |= fringe_tags == label
    # Protect any true artwork not included in the audited OCR mask.
    other = raw & ~letters
    around = cv2.dilate(letters.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    erase = letters | (around & (crop < 238) & (~other if not textured else (crop >= 120)))
    if not open_rim:
        erase &= valid
    protected = cv2.dilate(other.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    if textured:
        # Typeset on the light area of the screentone, not just its bright
        # pinholes. Preserve all isolated strongly dark art and the contour.
        dark_art = np.isin(tags, [idx for idx, (_, _, w, h, area) in enumerate(stats[1:], 1)
                                if idx not in glyphs and area >= 6 and max(w, h) >= 4])
        safe = ((cv2.GaussianBlur(crop, (5, 5), 0) > 168) | erase)
        safe &= cv2.dilate(dark_art.astype(np.uint8), np.ones((3, 3), np.uint8)) == 0
        safe &= cv2.erode(valid.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    else:
        safe = ((crop > 225) | erase) & ~protected
    if open_rim:
        # The flawed detected interior drops the left rule-adjacent line.
        # The new glyphs can use adjacent clean paper, but stay off the seam.
        ys = np.where(letters)[0]
        safe[:max(0, ys.min() - 3 * nominal)] = False
        safe[min(h, ys.max() + 3 * nominal + 1):] = False
    else:
        safe &= valid
    safe[[0, -1]] = False
    safe[:, [0, -1]] = False
    return Candidate(letters, erase, safe.astype(np.uint8), nominal, textured)


def _key(value):
    return "".join(char for char in unicodedata.normalize("NFKC", value).casefold() if char.isalnum())


def single_candidate(gray, region):
    """Find a centered, isolated stem with distinct top and bottom bars."""
    crop = region.crop(gray)
    h, w = crop.shape
    valid = region.mask > 0
    if region.detected_text or min(w, h) < 40 or max(w, h) > 180 or valid.mean() < .5:
        return None
    inside = cv2.erode(valid.astype(np.uint8), np.ones((5, 5), np.uint8), borderValue=0) > 0
    if not inside.any() or np.mean(crop[inside] > 225) < .94:
        return None
    count, labels, stats, _ = cv2.connectedComponentsWithStats(((crop < 155) & inside).astype(np.uint8))
    if count != 2:
        return None
    x, y, width, height, area = stats[1]
    if (not 10 <= height <= min(32, h*.35) or not .3*height <= width <= .85*height
            or abs(x+width/2-w/2) > .1*w or abs(y+height/2-h/2) > .1*h
            or not .22 <= area/(width*height) <= .65):
        return None
    letters = labels == 1
    spans = letters[y:y+height].sum(axis=1)
    quarter = height//4
    if (min(max(spans[:quarter]), max(spans[-quarter:])) < .8*width
            or max(spans[quarter:-quarter]) > .55*width):
        return None
    fringe = cv2.dilate(letters.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    if np.any(fringe & ~inside):
        return None
    erase = fringe & (crop < 240)
    safe = inside & ((crop > 225) | erase)
    return Candidate(letters, erase, safe.astype(np.uint8), int(height))


def read_single(found, gray, assets):
    y, x = np.where(found.letters)
    patch = gray[y.min()-1:y.max()+2, x.min()-1:x.max()+2]
    crop = Image.fromarray(patch).convert("RGB")
    readings = [baberu.read(ImageOps.expand(crop, border=m, fill="white"), assets).strip()
                for m in (3, 6, 9)]
    if len(set(readings)) == 1 and re.fullmatch("[A-Z]", readings[0]):
        return readings[0]


def paired_labels(gray, region):
    """Two coplanar dense words with a paper constriction above and below."""
    x, y, w, h = region.box
    if region.detected_text or not (25 <= h <= 90 and 1.5*h <= w <= 4*h):
        return []
    crop = region.crop(gray)
    _, tags, stats, _ = cv2.connectedComponentsWithStats((crop < 100).astype(np.uint8))
    ids = [i for i, (a, b, cw, ch, area) in enumerate(stats[1:], 1)
           if min(a, b, w-a-cw, h-b-ch) >= 2 and 8 <= ch <= h*.5 and area >= 2*ch]
    if len(ids) < 6 or np.ptp(stats[ids, 3]) > 2 or np.ptp(stats[ids, 1]) > 2:
        return []
    core = np.isin(tags, ids)
    _, b, _, size = cv2.boundingRect(core.astype(np.uint8))
    if min(b, h-b-size) < size*.65 or abs(2*b+size-h) > size*.5:
        return []
    cols = np.flatnonzero(core.any(axis=0))
    groups = np.split(cols, np.flatnonzero(np.diff(cols)-1 >= .5*size)+1)
    if len(groups) != 2:
        return []
    # A space alone is not evidence that two separate labels share a crop.
    for row in (b-size//2, b+size+size//2):
        paper = region.mask[row] > 0
        centers = [int(g.mean()) for g in groups]
        if not paper[centers].all() or paper[centers[0]:centers[1]].all():
            return []
    parts = []
    for group in groups:
        left, right = int(group[0]), int(group[-1])+1
        body = core[b:b+size, left:right]
        if (right-left < 1.4*size or body.mean() < .55
                or np.mean(crop[b:b+size, left:right] < 155) < .62
                or np.mean(region.mask[b:b+size, left:right] > 0) < .85):
            return []
        rect = np.s_[b-1:b+size+1, left-1:right+1]
        patch = crop[rect]
        if (np.any(patch[1:-1, [0, -1]] < 100)
                or np.any((patch[1:-1, 1:-1] < 100) & ~body & (stats[tags[rect][1:-1, 1:-1], 4] > 3))):
            return []
        letters = patch < 155
        letters[[0, -1]] = False
        letters[:, [0, -1]] = False
        safe = np.zeros_like(patch)
        safe[1:-1, 1:-1] = 255
        erase = (cv2.dilate(letters.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & (patch < 245)
        erase[[0, -1]] &= patch[[0, -1]] >= 155
        box = (x+left-1, y+b-1, patch.shape[1], patch.shape[0])
        parts.append((box, Candidate(letters, erase, safe, int(size))))
    return parts


def read_label_pair(gray, region, original, assets):
    if not re.fullmatch(r"[A-Z]{3,14} [A-Z]{3,14}", original):
        return []
    parts = paired_labels(gray, region)
    if not parts:
        return []
    result = []
    for ((x, y, w, h), _), token in zip(parts, original.split()):
        if not .30 <= (w-2)/((h-2)*len(token)) <= .55:
            return []
        patch = gray[y+1:y+h-1, x:x+w]
        wide = cv2.resize(patch, None, fx=2, fy=1, interpolation=cv2.INTER_CUBIC)
        reads = [baberu.read(ImageOps.expand(Image.fromarray(a).convert("RGB"), border=k,
                                            fill="white"), assets).strip()
                 for a in (patch, wide) for k in (3, 6)]
        word = reads[0]
        if (len(set(reads)) != 1 or not re.fullmatch("[A-Z]+", word) or len(word) != len(token)
                or sum(a != b for a, b in zip(word, token)) > len(token)//2):
            return []
        result.append(((x, y, w, h), word))
    if not any(t == old for (_, t), old in zip(result, original.split())):
        return []
    left, top, _, height = result[0][0]
    right, _, width, _ = result[1][0]
    line = Image.fromarray(gray[top+1:top+height-1, left:right+width]).convert("RGB")
    combined = " ".join(t for _, t in result)
    if all(baberu.read(ImageOps.expand(line, border=k, fill="white"), assets).strip() == combined
           for k in (3, 6)):
        return result
    return []


def dense_label(gray, region):
    """Isolate a single compressed line inside a tight detector rectangle."""
    crop = region.crop(gray)
    h, w = crop.shape
    if not (18 <= h <= 55 and 18 <= w <= 140):
        return None
    # Gray antialias pixels can join the ends of the word to the frame.
    _, tags, stats, _ = cv2.connectedComponentsWithStats((crop < 115).astype(np.uint8))
    ids = [i for i, (x, y, cw, ch, area) in enumerate(stats[1:], 1)
           if x and y and x+cw < w and y+ch < h and ch >= 8 and area >= ch]
    if len(ids) < 3 or np.ptp(stats[ids, 3]) > 2 or np.ptp(stats[ids, 1]) > 2:
        return None
    core = np.isin(tags, ids)
    x, y, width, height = cv2.boundingRect(core.astype(np.uint8))
    if (min(x, w-x-width, y, h-y-height) < 3 or abs(2*y+height-h) > 3
            or abs(2*x+width-w) > height//2 or core.sum() < .62*width*height):
        return None
    inside = np.zeros_like(core)
    inside[y:y+height, x:x+width] = True
    other = (tags > 0) & ~core
    kernel = np.ones((3, 3), np.uint8)
    if (other & (cv2.dilate(inside.astype(np.uint8), kernel) > 0)).any():
        return None
    letters = inside & (crop < 155)
    margin = cv2.dilate(other.astype(np.uint8), kernel) > 0
    fringe = cv2.dilate(letters.astype(np.uint8), kernel) > 0
    erase = letters | (fringe & ~margin & (crop < 245))
    safe = ((crop > 225) | erase) & ~margin
    if not safe[y-2:y+height+2, x+1:x+width-1].all():
        return None
    return Candidate(letters, erase, safe.astype(np.uint8), height)


def compact_capitals(gray, region, original, assets):
    """Recheck a single dense word with a wider aspect ratio before release."""
    if (not re.fullmatch("[A-Z]{3,12}", original)
            or max(region.mask.shape) > 140):
        return None
    found = dense_label(gray, region) if region.detected_text else row_candidate(gray, region)
    if not found:
        return None
    x, y, w, h = cv2.boundingRect(found.letters.astype(np.uint8))
    if (not 9 <= h <= 24 or w > .58*h*len(original) or found.letters.sum() < .62*w*h
            or min(x, region.box[2]-x-w) < 2 or abs(2*x+w-region.box[2]) > h):
        return None
    crop = region.crop(gray)
    if not region.detected_text and np.any(crop[y:y+h, [x-1, x+w]] < 155):
        return None
    patch = crop[y:y+h, x:x+w]
    short = len(original) == 3
    if short:
        # Thin white channels may be partly filled with antialiasing.
        patch = np.where(patch < 115, 0, 255).astype(np.uint8)
    wide = cv2.resize(patch, (2*w, h), interpolation=cv2.INTER_CUBIC)

    def read(pixels, pad):
        view = ImageOps.expand(Image.fromarray(pixels).convert("RGB"), border=pad, fill="white")
        return baberu.read(view, assets).strip()

    word = read(wide if short or region.detected_text else patch, 3)
    if not re.fullmatch(r"[A-Z]+", word) or len(word) != len(original):
        return ""
    if not region.detected_text and not short and word == original and read(patch, 6) == original:
        return original
    if word != read(wide, 6) or word != read(wide, 9):
        return ""
    if sum(a != b for a, b in zip(original, word)) > (2 if short else 1):
        return ""
    return word


def confirm(found, original, assets, *, grayscale=None, allow_completion=False, tiebreak=False,
            short_reply=False, paragraph=False):
    """Baberu must read the entire selected mask twice, without missing words."""
    y, x = np.where(found.letters)
    bounds = np.s_[y.min():y.max()+1, x.min():x.max()+1]
    patch = found.letters[bounds]
    # Retain soft edges on tiny type, but no pixels from neighboring art.
    pixels = (np.where(found.erase[bounds], grayscale[bounds], 255)
              if grayscale is not None else np.where(patch, 0, 255))
    crop = Image.fromarray(pixels.astype(np.uint8)).convert("RGB")
    first = " ".join(baberu.read(ImageOps.expand(crop, border=3, fill="white"), assets).split())
    key = _key(first)
    minimum = 2 if grayscale is not None and original else (3 if short_reply else 4)
    limit = 140 if paragraph and not short_reply and patch.shape[0] >= 5*found.height else 80
    if not (minimum <= len(key) <= limit and re.fullmatch(r"[a-z0-9]+", key) and re.search(r"[a-z]", key)):
        return None
    if original and key != _key(original):
        prefix = _key(original)
        if not (allow_completion and len(prefix) >= 8 and key.startswith(prefix)
                and len(key) <= 2 * len(prefix) and not re.search(r"[.!?]$", original)):
            return None
    second = baberu.read(ImageOps.expand(crop, border=6, fill="white"), assets)
    if len(key) > 80:
        if key != _key(second) or key != _key(baberu.read(ImageOps.expand(crop, border=9, fill="white"), assets)):
            return None
    if found.leading_dash and not all(re.match(r"^[-‐‑–—―]", s.strip()) for s in (first, second)):
        return None
    if short_reply and len(key) == 3:
        if not re.fullmatch(r"[A-Za-z]{3}[!?,.]*", first) or first != second.strip():
            return None
        third = baberu.read(ImageOps.expand(crop, border=9, fill="white"), assets)
        return first if first == third.strip() else None
    if key != _key(second):
        if not tiebreak or len(key) < 10 or len(key) != len(_key(second)) or sum(
                a != b for a, b in zip(key, _key(second))) != 1:
            return None
        if key != _key(baberu.read(ImageOps.expand(crop, border=9, fill="white"), assets)):
            return None
    if allow_completion:
        # A printed line break before an English suffix isn't a compound.
        return re.sub(r"(?i)([a-z]{4})-\s*(able|ible|tion|ment|ness|ing|ly)\b", r"\1\2", first)
    return original or first


def _condensed_word(found, word, path):
    """Keep the ink height of a dense headline instead of shrinking both axes."""
    x, y, width, height = cv2.boundingRect(found.letters.astype(np.uint8))
    if not (9 <= height <= 24 and width >= 1.3*height
            and found.letters.sum() >= .62*width*height and 2 <= len(word) <= 16):
        return None
    font = render._font(path, 4*height)
    left, top, right, bottom = font.getbbox(word, stroke_width=1)
    if right <= left or bottom <= top:
        return None
    ink = Image.new("L", (right-left, bottom-top))
    ImageDraw.Draw(ink).text((-left, -top), word, font=font, fill=255, stroke_width=1)
    if not ink.getbbox():
        return None
    natural = (right-left)/(bottom-top)
    # Keep counters open on very small lettering. Fall back to the normal
    # layout if a long word needs more than a twofold compression.
    for size in range(height, round(.7*height)-1, -1):
        aspect = natural*size
        minimum = int(np.ceil(max(.5*aspect, 3.5*len(word))))
        maximum = min(width+height//2, round(aspect*.8), max(width, minimum))
        for span in range(maximum, minimum-1, -1):
            a, b = x+(width-span)//2, y+(height-size)//2
            if a < 0 or a+span > found.safe.shape[1]:
                continue
            if found.safe[b:b+size, a:a+span].all():
                canvas = Image.new("L", found.letters.shape[::-1])
                canvas.paste(ink.resize((span, size), Image.Resampling.LANCZOS), (a, b))
                return canvas
    return None


def replace(rgb, region, found, text, fonts, *, custom_fonts=None, dry_run=False, compact=False,
            sibling_ink=None):
    x, y, w, h = region.box
    target = rgb[y:y+h, x:x+w]
    words = render._words(text)
    style, paths = render.dialogue_fonts(found.letters, words, fonts, custom_fonts, sibling_ink=sibling_ink)
    # Fused capitals can form one component too wide for stroke sampling.
    # Use the filled area of a single dense line, never the surrounding art.
    _, _, width, height = cv2.boundingRect(found.letters.astype(np.uint8))
    if (style == "Regular" and 9 <= height <= 24 and width >= 1.3*height
            and found.letters.sum() >= .62*width*height and not any(b for _, b in words)):
        style, paths = "Bold", (paths[1], paths[1])
    glyphs = (_condensed_word(found, words[0][0], paths[1])
              if len(words) == 1 and style == "Bold" and not found.textured else None)
    printed = render.source_lines(found.letters, words)
    layout = None
    if glyphs is not None:
        layout = ()
    elif printed:
        layout = render._layout(words, found.safe, paths, 34, min_size=9,
                                source=printed, anchor_y=printed.center)
    if layout is None:
        layout = render._layout(words, found.safe, paths,
                                max(11, min(34, round(found.height * 1.65))), min_size=9)
    if layout is None and found.textured:
        # Keep the new text near the original rows, but allow a small shift
        # if a hand-drawn dot or contour obstructs the centered placement.
        for shift in range(2, 2 * found.height + 1, 2):
            for top, bottom in ((2 * shift, h), (0, h - 2 * shift)):
                if top >= bottom:
                    continue
                moved = render._layout(words, found.safe[top:bottom], paths,
                                       max(11, min(34, round(found.height * 1.65))), min_size=9)
                if moved is not None:
                    layout = [(runs, x0, baseline + top) for runs, x0, baseline in moved]
                    break
            if layout is not None:
                break
    if layout is None and compact:
        layout = render.compact_layout(words, found.safe, paths, 14)
    if layout is None:
        return "text_passt_nicht", style, None
    if not dry_run:
        if found.textured:
            restored = cv2.inpaint(target.copy(), found.erase.astype(np.uint8), 2, cv2.INPAINT_NS)
            target[found.erase] = restored[found.erase]
        else:
            # A pure white fill leaves the old glyph silhouettes on warm paper.
            paper = target[(found.safe > 0) & ~found.erase]
            tone = 255
            erase = found.erase
            if len(paper) >= 16:
                low, middle, high = np.percentile(paper, [10, 50, 90], axis=0)
                if low.min() >= 225 and (high-low).max() <= 6:
                    tone = np.rint(middle)
                    # Pale antialias pixels can fall above the fixed erase threshold.
                    # Only extend onto flat paper directly touching a verified glyph.
                    if np.array_equal(low, high):
                        edge = cv2.dilate(found.letters.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
                        faint = np.all((target >= tone-16) & (target < tone), axis=2)
                        erase = erase | (edge & faint & (found.safe > 0))
            target[erase] = tone
        if glyphs is None:
            glyphs = Image.new("L", (w, h))
            render._draw_lines(ImageDraw.Draw(glyphs), layout, 255)
        alpha = np.asarray(glyphs)[..., None].astype(float) / 255
        drawn = alpha[..., 0] > 0
        target[drawn] = np.round(target[drawn] * (1 - alpha[drawn]) + 25 * alpha[drawn])
    return "übersetzt", style, "sprechblasen_glyphenmaske"
