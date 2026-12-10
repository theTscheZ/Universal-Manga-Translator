"""Fit translated text to a region and only edit that region after fitting."""

from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


@lru_cache(maxsize=64)
def _font(path, size):
    return ImageFont.truetype(str(path), size)


def _word_areas(region, reading):
    allowed = np.zeros_like(region.mask)
    padding = max(2, round(min(region.mask.shape) * 0.025))
    for x, y, width, height in reading.words:
        cv2.rectangle(allowed, (x - padding, y - padding),
                      (x + width + padding, y + height + padding), 255, cv2.FILLED)
    axis = 2 if reading.vertical else 3
    gap = max(3, round(np.median([word[axis] for word in reading.words]) * 0.85))
    gap |= 1
    kernel = np.ones((gap, 1) if reading.vertical else (1, gap), np.uint8)
    return cv2.morphologyEx(allowed, cv2.MORPH_CLOSE, kernel)


def _style(ink, reading):
    if reading.vertical:
        return "Regular"
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
    radii = cv2.distanceTransform(ink.astype(np.uint8), cv2.DIST_L2, 3)
    weights, slants = [], []
    for index in range(1, count):
        x, y, width, height, area = stats[index]
        if height < 9 or width < 4 or area < 22 or width > 1.3 * height:
            continue
        component = labels[y:y + height, x:x + width] == index
        values = radii[y:y + height, x:x + width][component]
        weights.append(2 * np.quantile(values, 0.85) / height)
        top = np.where(component[:height // 3])[1]
        bottom = np.where(component[-(height // 3):])[1]
        if top.size and bottom.size:
            slants.append((top.mean() - bottom.mean()) / height)
    bold = bool(weights) and np.median(weights) >= 0.19
    italic = len(slants) >= 5 and np.median(slants) > 0.14
    return (("Bold" if bold else "") + ("Italic" if italic else "")) or "Regular"


def _layout(text, safe_region, path, max_size):
    height, width = safe_region.shape
    words = text.split()
    if not words or len(words) > 160:
        return None

    # Integral sum checks the full text bounding box, including ascenders and descenders.
    blocked = cv2.integral((safe_region == 0).astype(np.uint8))
    for size in range(max_size, 10, -1):
        font = _font(path, size)
        ascent, descent = font.getmetrics()
        stride = round((ascent + descent) * 0.95)
        possible = min(len(words), max(1, height // stride))
        for lines in range(1, possible + 1):
            start = (height - (lines - 1) * stride - ascent - descent) // 2 + ascent
            target = font.getlength(text) / lines

            @lru_cache(maxsize=None)
            def fit(row, first):
                if row == lines:
                    return (0.0, ()) if first == len(words) else None

                baseline = start + stride * row
                last = len(words) - (lines - row - 1)
                best = None
                for end in range(first + 1, last + 1):
                    line = " ".join(words[first:end])
                    left, top, right, bottom = font.getbbox(line, anchor="ls")
                    if right - left + 1 > width:
                        break
                    x = (width - right - left) // 2
                    x1, x2 = x + left, x + right + 1
                    y1, y2 = baseline + top, baseline + bottom + 1
                    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
                        continue
                    if blocked[y2, x2] - blocked[y1, x2] - blocked[y2, x1] + blocked[y1, x1]:
                        continue
                    tail = fit(row + 1, end)
                    if tail is None:
                        continue
                    penalty = (right - left - target) ** 2 + tail[0]
                    if best is None or penalty < best[0]:
                        best = penalty, ((line, x, baseline), *tail[1])
                return best

            best = fit(0, 0)
            if best is not None:
                return font, best[1]
    return None


def _nearby_letters(raw, ink, interior, glyph_size, vertical):
    # OCR word boxes may miss a letter or a short line. Recover adjacent
    # glyph-sized components only when entirely inside the known bubble.
    _, labels, stats, _ = cv2.connectedComponentsWithStats(raw.astype(np.uint8))
    reach = max(4, round(glyph_size * .85))
    search = cv2.dilate(ink.astype(np.uint8), cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (2 * reach + 1, 2 * reach + 1))) > 0
    nearby = np.unique(labels[search & raw])
    unsafe = set(np.unique(labels[raw & ~interior]))
    out = ink.copy()
    for index in nearby:
        if index in unsafe:
            continue
        x, y, w, h, area = stats[index]
        width, height = (h, w) if vertical else (w, h)
        if area >= 3 and width <= 3 * glyph_size and height <= 1.65 * glyph_size:
            out[y:y+h, x:x+w] |= labels[y:y+h, x:x+w] == index
    return out


def replace(rgb, gray, region, reading, text, fonts, threshold=155):
    source = region.crop(rgb)
    grayscale = region.crop(gray)
    allowed = _word_areas(region, reading)
    ink = (grayscale < threshold) & (allowed > 0) & (region.mask > 0)
    if not np.any(ink):
        return "keine_tintenmaske", None, None
    style = _style(ink, reading)
    font_path = fonts / f"ComicNeue-{style}.ttf"
    height, width = region.mask.shape
    padding = max(3, round(min(height, width) * 0.065))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (padding * 2 + 1, padding * 2 + 1))
    safe = cv2.erode(region.mask, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)

    maximum = min(72, max(14, round(min(height, width) * 0.31)))
    glyph_axis = 2 if reading.vertical else 3
    original_size = np.median([word[glyph_axis] for word in reading.words])
    maximum = min(maximum, max(14, int(original_size * 1.55)))
    layout = _layout(text, safe, font_path, maximum)
    if layout is None:
        return "text_passt_nicht", style, None

    # Typesetting needs a visual margin. Erasing recognised letters can go closer
    # to a known bubble boundary without erasing its outline.
    erase_area = safe
    if not region.detected_text:
        outline_margin = np.ones((5, 5), np.uint8)
        erase_area = cv2.erode(region.mask, outline_margin, borderType=cv2.BORDER_CONSTANT, borderValue=0)
        raw = (grayscale < threshold) & (region.mask > 0)
        ink = _nearby_letters(raw, ink, erase_area > 0, original_size, reading.vertical)
    erase = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    erase &= erase_area > 0
    if np.any(ink & ~erase):
        return "tinte_am_rand", style, None
    background = source[(safe > 0) & ~erase & (grayscale >= threshold)]
    if not len(background):
        return "kein_sicherer_hintergrund", style, None

    cleaned = source.copy()
    lo, hi = np.quantile(background, [0.1, 0.9], axis=0)
    if region.detected_text and np.max(hi - lo) > 10:
        return "kein_sicherer_hintergrund", style, None
    if np.max(hi - lo) <= 8 or region.detected_text:
        cleaned[erase] = np.median(background, axis=0)
        method = "flach"
    else:
        reconstruction = cv2.inpaint(source.copy(), erase.astype(np.uint8), 3, cv2.INPAINT_TELEA)
        cleaned[erase] = reconstruction[erase]
        method = "telea"

    font, placements = layout
    dark_core = ink & (grayscale <= np.quantile(grayscale[ink], 0.30))
    color = tuple(int(channel) for channel in np.median(source[dark_core], axis=0))
    rendered = Image.fromarray(cleaned)
    draw = ImageDraw.Draw(rendered)
    for line, x, baseline in placements:
        draw.text((x, baseline), line, font=font, anchor="ls", fill=color)
    source[:] = np.asarray(rendered)
    return "übersetzt", style, method
