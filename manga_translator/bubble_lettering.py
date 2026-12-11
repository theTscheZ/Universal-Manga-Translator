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
    if not valid.any() or np.mean(crop[valid] > 225) < .76:
        return None
    # In a narrow panel-edge bubble an open glyph can be part of the panel
    # rule outside this box. The border outside the crop is never touched.
    raw = crop < 155
    ink = raw if open_rim else raw & valid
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
    # Protect any true artwork not included in the audited OCR mask.
    other = raw & ~letters
    around = cv2.dilate(letters.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    erase = letters | (around & (crop < 238) & ~other)
    if not open_rim:
        erase &= valid
    protected = cv2.dilate(other.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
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
    return Candidate(letters, erase, safe.astype(np.uint8), nominal)


def _key(value):
    return "".join(char for char in unicodedata.normalize("NFKC", value).casefold() if char.isalnum())


def confirm(found, original, assets):
    """Baberu must read the entire selected mask twice, without missing words."""
    y, x = np.where(found.letters)
    patch = found.letters[y.min():y.max()+1, x.min():x.max()+1]
    crop = Image.fromarray(np.where(patch, 0, 255).astype(np.uint8)).convert("RGB")
    first = " ".join(baberu.read(ImageOps.expand(crop, border=3, fill="white"), assets).split())
    key = _key(first)
    if not (4 <= len(key) <= 80 and re.fullmatch(r"[a-z0-9]+", key) and re.search(r"[a-z]", key)):
        return None
    if original and key != _key(original):
        return None
    second = baberu.read(ImageOps.expand(crop, border=6, fill="white"), assets)
    return (original or first) if key == _key(second) else None


def replace(rgb, region, found, text, fonts, *, custom_fonts=None, dry_run=False):
    x, y, w, h = region.box
    target = rgb[y:y+h, x:x+w]
    font = custom_fonts / "BoldItalic.ttf" if custom_fonts else fonts / "ComicNeue-BoldItalic.ttf"
    layout = render._layout(render._words(text), found.safe, (font, font),
                            max(11, min(34, round(found.height * 1.65))), min_size=9)
    if layout is None:
        return "text_passt_nicht", "BoldItalic", None
    if not dry_run:
        target[found.erase] = 255
        glyphs = Image.new("L", (w, h))
        render._draw_lines(ImageDraw.Draw(glyphs), layout, 255)
        alpha = np.asarray(glyphs)[..., None].astype(float) / 255
        drawn = alpha[..., 0] > 0
        target[drawn] = np.round(target[drawn] * (1 - alpha[drawn]) + 25 * alpha[drawn])
    return "übersetzt", "BoldItalic", "sprechblasen_glyphenmaske"
