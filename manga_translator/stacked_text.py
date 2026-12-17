"""English shouts printed one upright letter per row on plain white paper."""

import re

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import baberu, render


def isolated_columns(gray, occupied, assets):
    """Find missed upright lettering without extending any detector box."""
    height, width = gray.shape
    radius = max(6, min(32, height // 90))
    joined = cv2.dilate((gray < 155).astype(np.uint8), np.ones((2*radius+1, 1), np.uint8))
    stats = cv2.connectedComponentsWithStats(joined)[2][1:]
    for row in stats[(stats[:, 2] >= 10) & (stats[:, 3] >= 3*stats[:, 2]+2*radius)]:
        x, y, w, h, _ = map(int, row)
        h -= 2*radius
        if not (10 <= w <= 120 and 3*w <= h <= 1190):
            continue
        pad = max(5, w//5, (25-w)//2)
        x, y, w, h = x-pad, y+radius-4, w+2*pad, h+8
        if x < 0 or y < 0 or x+w > width or y+h > height:
            continue
        if any(x < a+c and a < x+w and y < b+d and b < y+h for a, b, c, d in occupied):
            continue
        crop = gray[y:y+h, x:x+w]
        found = column(crop)
        if found and not found[3].any() and (text := read(crop, found, assets)):
            if re.fullmatch(r"[a-zA-Z]{4,}", text) and len(set(text.lower())) >= 3:
                yield (x, y, w, h), text


def column(crop):
    h, w = crop.shape
    if not (24 <= w <= 140 and 3*w <= h <= 1200 and np.mean(crop > 225) > .70):
        return None
    _, labels, stats, _ = cv2.connectedComponentsWithStats((crop < 155).astype(np.uint8))
    ids = [i for i, (x, y, a, b, _) in enumerate(stats[1:], 1)
           if min(x, y, w-x-a, h-y-b) >= 2]
    if not 4 <= len(ids) <= 42:
        return None
    size = int(np.median(stats[ids, 3]))
    if not .25*w <= size <= .85*w:
        return None
    mask = np.isin(labels, ids)
    active = np.flatnonzero(mask.any(axis=1))
    bands = np.split(active, np.flatnonzero(np.diff(active) > max(2, size*.18))+1)
    if not 4 <= len(bands) <= 32 or active[-1]-active[0] < .8*h:
        return None
    glyphs = []
    for band in bands:
        top, bottom = int(band[0]), int(band[-1])+1
        x = np.where(mask[top:bottom])[1]
        left, right = int(x.min()), int(x.max())+1
        if not (.7*size <= bottom-top <= 1.35*size and .15*size <= right-left <= 2*size
                and abs((left+right)-w) < .6*w):
            return None
        glyphs.append((left, top, right, bottom))
    other = (crop < 155) & ~mask
    if len(bands) == 4 or h <= 5*w:
        # Compact columns can also be rows of tiny words or fragments of art.
        left, top, right, bottom = np.array(glyphs).T
        if (len(ids) != len(bands) or other.any() or np.ptp(left+right) > .6*size
                or np.ptp(bottom-top) > .25*size or np.ptp(np.diff(top)) > .3*size
                or max(right-left) > 1.4*size):
            return None
    fringe = cv2.dilate(mask.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    if (other & fringe).any():
        return None
    return glyphs, size, fringe & (crop < 245), other


def read(crop, found, assets):
    glyphs, size, erase, _ = found
    if len(glyphs) > 16:
        # Very long repeated cries lose letters when resized as a single line.
        pieces = [read(crop, (glyphs[i:i+8], *found[1:]), assets) for i in range(0, len(glyphs), 8)]
        if all(pieces) and len(set("".join(pieces).upper())) <= 4:
            return "".join(pieces)
        return None
    parts = []
    last = None
    for left, top, right, bottom in glyphs:
        if last is not None:
            gap = size if top-last > size*.75 else max(2, size//9)
            parts.append(Image.new("L", (gap, 1), 255))
        patch = np.s_[top:bottom, left:right]
        parts.append(Image.fromarray(np.where(erase[patch], crop[patch], 255)))
        last = bottom
    line = Image.new("RGB", (sum(p.width for p in parts)+20, size*2), "white")
    x = 10
    for part in parts:
        line.paste(part, (x, (line.height-part.height)//2))
        x += part.width
    first = " ".join(baberu.read(line, assets).split())
    if crop.shape[0] <= 5*crop.shape[1] and not re.fullmatch(r"[a-zA-Z]+", first):
        return None
    if not re.fullmatch(r"[a-zA-Z'!? .-]+", first) or len(first.replace(" ", "")) != len(glyphs):
        return None
    second = baberu.read(line.resize((round(line.width*.65), line.height)), assets)
    if first.casefold() == " ".join(second.split()).casefold():
        return first


def replace(target, found, text, fonts, custom_fonts, dry_run):
    _, size, erase, other = found
    h, w = erase.shape
    chars = " ".join(render.plain_text(text).upper().split())
    font_path = custom_fonts / "BoldItalic.ttf" if custom_fonts else fonts / "ComicNeue-BoldItalic.ttf"
    for pt in range(min(round(size*1.6), (h-6)//len(chars)), 10, -1):
        font = render._font(font_path, pt)
        layer = Image.new("L", (w, h))
        draw = ImageDraw.Draw(layer)
        for i, char in enumerate(chars):
            draw.text((w//2, (h-len(chars)*pt)//2+i*pt+pt//2), char, font=font, anchor="mm", fill=255)
        ink = np.asarray(layer)
        if (ink[:, [0, -1]].any() or ink[[0, -1]].any()
                or np.any((ink > 0) & (other | ((target.min(axis=2) < 225) & ~erase)))):
            continue
        if not dry_run:
            target[erase] = 255
            alpha = ink[..., None]/255
            target[:] = np.rint(target*(1-alpha) + 25*alpha)
        return "übersetzt", "BoldItalic", "senkrechte_einzelbuchstaben"
    return "text_passt_nicht", "BoldItalic", None
