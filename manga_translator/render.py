"""Fit translated text to a region and only edit that region after fitting."""

import re
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


@lru_cache(maxsize=64)
def _font(path, size):
    return ImageFont.truetype(str(path), size)


def font_directory(value):
    if not value:
        return None
    directory = Path(value).expanduser().resolve()
    for style in ("Regular", "Bold", "Italic", "BoldItalic"):
        path = directory / f"{style}.ttf"
        try:
            if not path.is_file():
                raise OSError
            ImageFont.truetype(str(path), 16)
        except OSError as error:
            raise ValueError(f"Originalschrift fehlt oder ist ungültig: {path}") from error
    return str(directory)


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


def _strokes(ink):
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
    return weights, slants


def _style(ink, reading):
    if reading.vertical:
        return "Regular"
    weights, slants = _strokes(ink)
    bold = bool(weights) and np.median(weights) >= 0.19
    italic = len(slants) >= 5 and np.median(slants) > 0.14
    return (("Bold" if bold else "") + ("Italic" if italic else "")) or "Regular"


def emphasis(gray, region, reading, threshold):
    if reading.vertical or not reading.word_texts or len(reading.words) < 2:
        return []
    ink = (region.crop(gray) < threshold) & (region.mask > 0)
    scores = []
    for x, y, width, height in reading.words:
        weights, _ = _strokes(ink[max(0, y):y + height, max(0, x):x + width])
        scores.append(float(np.median(weights)) if len(weights) >= 2 else None)
    valid = [score for score in scores if score is not None]
    if len(valid) < 2:
        return []
    minimum = max(0.19, np.quantile(valid, 0.25) * 1.30)
    return [word for word, score in zip(reading.word_texts, scores, strict=True)
            if score is not None and score >= minimum and any(letter.isalpha() for letter in word)]


def _words(text):
    plain = []
    emphasis_ranges = []
    for index, chunk in enumerate(re.split(r"\*\*([^*]+)\*\*", text)):
        if index % 2:
            emphasis_ranges.append((sum(map(len, plain)), len(chunk)))
        plain.append(chunk)
    clean = "".join(plain)
    return [(word[0], any(word.start() < start + length and word.end() > start
                          for start, length in emphasis_ranges))
            for word in re.finditer(r"\S+", clean)]


def plain_text(text):
    return " ".join(word for word, _ in _words(text))


def _line(words, fonts):
    chunks = []
    for word, bold in words:
        if chunks and chunks[-1][1] == bold:
            chunks[-1] = (chunks[-1][0] + " " + word, bold)
        else:
            chunks.append(((" " if chunks else "") + word, bold))
    runs = []
    advance = 0.0
    bounds = []
    for text, bold in chunks:
        font = fonts[int(bold)]
        x = round(advance)
        left, top, right, bottom = font.getbbox(text, anchor="ls")
        bounds.append((x + left, top, x + right, bottom))
        runs.append((text, x, font))
        advance += font.getlength(text)
    return (min(box[0] for box in bounds), min(box[1] for box in bounds),
            max(box[2] for box in bounds), max(box[3] for box in bounds)), runs


def _layout(words, safe_region, paths, max_size, min_size=11):
    height, width = safe_region.shape
    if not words or len(words) > 160:
        return None

    # Integral sum checks the full text bounding box, including ascenders and descenders.
    blocked = cv2.integral((safe_region == 0).astype(np.uint8))
    for size in range(max_size, min_size - 1, -1):
        fonts = tuple(_font(path, size) for path in paths)
        ascent = max(font.getmetrics()[0] for font in fonts)
        descent = max(font.getmetrics()[1] for font in fonts)
        stride = round((ascent + descent) * 0.95)
        possible = min(len(words), max(1, height // stride))
        target_width = _line(words, fonts)[0][2]

        @lru_cache(maxsize=None)
        def line_layout(first, end):
            return _line(words[first:end], fonts)

        for lines in range(1, possible + 1):
            start = (height - (lines - 1) * stride - ascent - descent) // 2 + ascent
            target = target_width / lines

            @lru_cache(maxsize=None)
            def fit(row, first):
                if row == lines:
                    return (0.0, ()) if first == len(words) else None

                baseline = start + stride * row
                last = len(words) - (lines - row - 1)
                best = None
                for end in range(first + 1, last + 1):
                    (left, top, right, bottom), runs = line_layout(first, end)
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
                        best = penalty, ((runs, x, baseline), *tail[1])
                return best

            best = fit(0, 0)
            if best is not None:
                return best[1]
    return None


def _draw_lines(draw, placements, color):
    for runs, x, baseline in placements:
        for text, offset, font in runs:
            draw.text((x + offset, baseline), text, font=font, anchor="ls", fill=color)


def _scaled_text(words, safe, paths, color):
    # A square centred on the point with the most clearance is wholly inside
    # the safe mask. Scale the complete typeset block into it as a last resort.
    distance = cv2.distanceTransform(cv2.copyMakeBorder(
        safe, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    _, radius, _, (x, y) = cv2.minMaxLoc(distance)
    half = int((radius - 0.5) / np.sqrt(2))
    if radius <= 0:
        return None
    fonts = tuple(_font(path, 24) for path in paths)
    stride = max(sum(font.getmetrics()) for font in fonts)
    width = max(stride * 2, round(np.sqrt(_line(words, fonts)[0][2] * stride)))
    lines = []
    current = []
    for word in words:
        trial = [*current, word]
        if current and _line(trial, fonts)[0][2] > width:
            lines.append(_line(current, fonts))
            current = [word]
        else:
            current = trial
    lines.append(_line(current, fonts))
    width = max(right - left for (left, _, right, _), _ in lines) + 2
    height = stride * len(lines)
    ascent = max(font.getmetrics()[0] for font in fonts)
    layer = Image.new("RGBA", (width, height))
    placements = [(runs, (width - right - left) // 2, ascent + stride * index)
                  for index, ((left, _, right, _), runs) in enumerate(lines)]
    _draw_lines(ImageDraw.Draw(layer), placements, (*color, 255))
    side = 2 * half + 1
    scale = side / max(width, height)
    layer = layer.resize((max(1, int(width * scale)), max(1, int(height * scale))), Image.Resampling.LANCZOS)
    return layer, (x - 1 - layer.width // 2, y - 1 - layer.height // 2)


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


def replace(rgb, gray, region, reading, text, fonts, threshold=155, tight=False, custom_fonts=None):
    source = region.crop(rgb)
    grayscale = region.crop(gray)
    allowed = _word_areas(region, reading)
    ink = (grayscale < threshold) & (allowed > 0) & (region.mask > 0)
    if not np.any(ink):
        return "keine_tintenmaske", None, None
    words = _words(text)
    style = _style(ink, reading)
    if any(bold for _, bold in words) and any(not bold for _, bold in words):
        style = style.removeprefix("Bold") or "Regular"
    italic = "Italic" if style.endswith("Italic") else ""
    styles = (style, f"Bold{italic}")
    paths = tuple(custom_fonts / f"{name}.ttf" if custom_fonts else fonts / f"ComicNeue-{name}.ttf"
                  for name in styles)
    height, width = region.mask.shape
    padding = max(3, round(min(height, width) * 0.065))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (padding * 2 + 1, padding * 2 + 1))
    safe = cv2.erode(region.mask, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)

    maximum = min(72, max(14, round(min(height, width) * 0.31)))
    glyph_axis = 2 if reading.vertical else 3
    original_size = np.median([word[glyph_axis] for word in reading.words])
    maximum = min(maximum, max(14, int(original_size * 1.55)))
    layout = _layout(words, safe, paths, maximum)
    if layout is None and not tight:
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

    dark_core = ink & (grayscale <= np.quantile(grayscale[ink], 0.30))
    color = tuple(int(channel) for channel in np.median(source[dark_core], axis=0))
    rendered = Image.fromarray(cleaned)
    if layout is None:
        layout = _layout(words, erase_area, paths, 10, min_size=7)
        if layout is None:
            scaled = _scaled_text(words, erase_area, paths, color)
            if scaled is None:
                return "text_passt_nicht", style, None
            layer, position = scaled
            rendered.paste(layer, position, layer)
        method += "+enger_satz"
    if layout is not None:
        _draw_lines(ImageDraw.Draw(rendered), layout, color)
    source[:] = np.asarray(rendered)
    return "übersetzt", style, method
