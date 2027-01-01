"""Fit translated text to a region and only edit that region after fitting."""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import open_ink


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
    weights, slants, densities = [], [], []
    for index in range(1, count):
        x, y, width, height, area = stats[index]
        if height < 9 or width < 4 or area < 22 or width > 1.3 * height:
            continue
        component = labels[y:y + height, x:x + width] == index
        values = radii[y:y + height, x:x + width][component]
        weights.append(2 * np.quantile(values, 0.85) / height)
        densities.append(area / height**2)
        top = np.where(component[:height // 3])[1]
        bottom = np.where(component[-(height // 3):])[1]
        if top.size and bottom.size:
            slants.append((top.mean() - bottom.mean()) / height)
    return weights, slants, densities


def _leaning_stems(ink):
    """Measure consistent slight lean without relying on glyph bounding-box symmetry."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
    right = left = total = 0
    thickness = []
    for i, (x, y, w, h, area) in enumerate(stats[1:], 1):
        if not (10 <= h <= 55 and w <= 1.3*h and area >= 18):
            continue
        glyph = labels[y:y+h, x:x+w] == i
        yy, xx = np.where(glyph)
        # A long stem concentrates in a column after undoing its slant.
        # Fractional bins avoid jumps when a small glyph moves by one pixel.
        width = w+2*h
        steps = np.arange(-9, 10)[:, None]
        position = xx+h + steps*.04*yy + (steps+9)*width
        column = position.astype(int)
        fraction = position-column
        profile = (np.bincount(column.ravel(), (1-fraction).ravel(), minlength=19*width)
                   + np.bincount(column.ravel()+1, fraction.ravel(), minlength=19*width))
        scores = (np.maximum(profile.reshape(19, width)/h-.5, 0)**2).sum(axis=1)
        best = int(scores.argmax())
        if scores[best] <= .1:
            continue
        total += 1
        right += 2 <= best-9 <= 6
        left += best-9 <= -2
        edges = np.flatnonzero(np.diff(np.pad(glyph, ((0, 0), (1, 1))).ravel()))
        thickness.extend(np.diff(edges)[::2]/h)
    if total >= 12 and right >= max(5, .19*total, 5*left):
        return float(np.median(thickness))
    return None


def dialogue_fonts(ink, words, fonts, custom_fonts, vertical=False, *, sibling_ink=None):
    weights, slants, densities = ([], [], []) if vertical else _strokes(ink)
    # Pixel rounding can give small regular and bold stems the same radius.
    # Only use ink area as a tie-breaker across several independent glyphs.
    weight = np.median(weights) if weights else 0
    if sibling_ink is not None and .15 <= weight < .19 and len(weights) >= 5:
        other, _, areas = _strokes(sibling_ink)
        # Two short paragraphs in the same balloon can fall either side
        # of the density cutoff despite identical measured stem widths.
        if (len(other) >= 5 and abs(np.median(other)-weight) < .001
                and abs(np.median(densities)-np.median(areas)) < .05):
            densities = densities + areas
    bold = weight >= 0.19 or (weight >= 0.15 and len(weights) >= 5 and np.median(densities) >= 1/3)
    slope = np.median(slants) if slants else 0
    italic = len(slants) >= 5 and slope > 0.14
    if len(slants) >= 10 and slope >= 0.12 and np.mean(np.asarray(slants) > .06) >= .8:
        italic = True
    mixed = any(flag for _, flag in words) and any(not flag for _, flag in words)
    # A single emphasized line can otherwise tilt the whole paragraph.
    if not italic and not mixed and len(slants) >= 12 and slope >= -.03:
        width = _leaning_stems(ink)
        if width is not None:
            italic = True
            bold = width >= .15
    style = (("Bold" if bold else "") + ("Italic" if italic else "")) or "Regular"
    if mixed:
        style = style.removeprefix("Bold") or "Regular"
    return style, _style_paths(style, fonts, custom_fonts)


def _style_paths(style, fonts, custom_fonts):
    italic = "Italic" if style.endswith("Italic") else ""
    styles = (style, f"Bold{italic}")
    paths = tuple(custom_fonts / f"{name}.ttf" if custom_fonts else fonts / f"ComicNeue-{name}.ttf"
                  for name in styles)
    return paths


def _delimited_span(tokens, opening, closing):
    """Return one unambiguous span aligned to complete words."""
    text = " ".join(tokens)
    if text.count(opening) != (2 if opening == closing else 1) or text.count(closing) != text.count(opening):
        return None
    start = next((i for i, t in enumerate(tokens) if t.startswith(opening)), None)
    end = next((i for i, t in enumerate(tokens) if t.rstrip(".,!?").endswith(closing)), None)
    if start is not None and end is not None and start <= end and end-start+1 < len(tokens):
        return range(start, end+1)


def _aligned_spans(source, target):
    """Prefer explicit delimiters, then unique words preserved across languages."""
    for left, right in (("(", ")"), ("[", "]"), ("“", "”"), ('"', '"')):
        src = _delimited_span(source, left, right)
        dst = _delimited_span(target, left, right)
        if left in ('"', "“") and not dst:
            dst = _delimited_span(target, "„", "“")
        if src and dst:
            yield src, dst
    before, after = ([t.strip(".,!?").casefold() for t in tokens] for tokens in (source, target))
    anchors = {}
    for i, word in enumerate(before):
        if (len(word) >= 5 and word.isalpha() and before.count(word) == after.count(word) == 1):
            anchors[i] = after.index(word)
            yield (i,), (anchors[i],)
    # One translated word between the same two unique anchors. Do not
    # guess its position across reordered anchors or a phrase expansion.
    for i, j in anchors.items():
        if (anchors.get(i+2) == j+2 and before[i+1].isalpha() and after[j+1].isalpha()
                and before[i+1] not in after and after[j+1] not in before
                and before.count(before[i+1]) == after.count(after[j+1]) == 1):
            yield (i+1,), (j+1,)


def _slanted_stems(patch):
    """Check whether deskewing concentrates a word's ink in vertical strokes."""
    y, x = np.where(patch < 200)
    if not len(x):
        return False
    weight = (255.0 - patch[y, x]) / 255.0
    width = patch.shape[1] + 2 * patch.shape[0] + 1

    def concentration(step):
        # Split each pixel between adjacent columns to avoid rounding peaks.
        position = x + patch.shape[0] + step * .02 * y
        left = position.astype(int)
        fraction = position - left
        profile = (np.bincount(left, weight * (1-fraction), minlength=width)
                   + np.bincount(left+1, weight * fraction, minlength=width))
        return profile @ profile

    scores = [concentration(step) for step in range(-15, 16)]
    best = int(np.argmax(scores))
    return 5 <= best-15 <= 14 and scores[best] >= 1.06 * scores[15]


def _local_italics(gray, reading, words, paths, fonts, custom_fonts):
    """Transfer slant only for a reliably aligned word or phrase."""
    source = reading.word_texts
    if reading.vertical or not source or len(source) != len(reading.words):
        return words, paths
    target = [word for word, _ in words]
    measured = None
    italic = set()
    for src, dst in _aligned_spans(source, target):
        if measured is None:
            # Inspect the dark cores before adjacent anti-aliased letters merge.
            measured, patches = [], []
            for x, y, w, h in reading.words:
                patch = gray[max(y, 0):max(y+h, 0), max(x, 0):max(x+w, 0)]
                patches.append(patch)
                measured.append(_strokes(patch < 95)[1] if patch.size else [])
        normal = [s for i, slopes in enumerate(measured) if i not in src for s in slopes]
        phrase = [s for i in src for s in measured[i]]
        if min(len(normal), len(phrase)) < 5:
            continue
        base, tilt = np.median(normal), np.median(phrase)
        if base > .07:
            continue
        if tilt < .14 or tilt-base < .12:
            if (len(src) != 1 or tilt < .07 or tilt-base < .07
                    or not _slanted_stems(patches[src[0]])):
                continue
        italic.update(dst)
    if italic:
        # Indices 0/1 retain the regular/bold choice, 2/3 are their italic variants.
        extra = tuple(custom_fonts / f"{name}.ttf" if custom_fonts else fonts / f"ComicNeue-{name}.ttf"
                      for name in ("Italic", "BoldItalic"))
        return [(word, int(bold)+2 if i in italic else bold)
                for i, (word, bold) in enumerate(words)], paths + extra
    return words, paths


def emphasis(gray, region, reading, threshold):
    if reading.vertical or not reading.word_texts or len(reading.words) < 2:
        return []
    ink = (region.crop(gray) < threshold) & (region.mask > 0)
    scores = []
    for x, y, width, height in reading.words:
        weights, _, _ = _strokes(ink[max(0, y):y + height, max(0, x):x + width])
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


def line_bounds(boxes):
    """Word geometry grouped in reading-line order (without trusting Tesseract text)."""
    groups = []
    for left, top, width, height in sorted(boxes, key=lambda box: box[1] + box[3] / 2):
        center = top + height / 2
        if groups and abs(groups[-1][0] - center) < min(groups[-1][1], height) * .55:
            groups[-1][2].append((left, top, width, height))
        else:
            groups.append((center, height, [(left, top, width, height)]))
    return [(min(b[0] for b in group), min(b[1] for b in group),
             max(b[0] + b[2] for b in group), max(b[1] + b[3] for b in group))
            for _, _, group in groups]


def tiny_uncovered_rim(grayscale, region, reading, threshold):
    """Flag a short word whose missing side stroke appears inside the balloon."""
    height, width = grayscale.shape
    if region.detected_text or width > 68 or reading.vertical or len(reading.words) != 1:
        return None
    x, y, w, h = reading.words[0]
    if h < 6 or h > 23 or w < h * 2 or y < 5 or y + h + 5 >= height:
        return None
    mask = region.mask > 0
    rows = np.r_[y - 4:y - 1, y + h + 1:y + h + 4]
    spans = [np.flatnonzero(mask[row]) for row in rows]
    if any(not len(span) for span in spans):
        return None
    lefts = [span[0] for span in spans]
    rights = [span[-1] for span in spans]
    if np.ptp(lefts) > 4 or np.ptp(rights) > 4:
        return None
    left, right = int(np.median(lefts)), int(np.median(rights))
    y1, y2 = y - 1, y + h + 1
    # Look just next to the placed word, inside a contour interpolated from
    # clean rows above and below. Don't mistake the dark outline for a glyph.
    for a, b in ((max(left + 2, x + w - 1), min(right - 1, x + w + h + 1)),
                 (max(left + 2, x - h - 1), min(right - 1, x + 1))):
        if b <= a:
            continue
        missing = (grayscale[y1:y2, a:b] < threshold) & ~mask[y1:y2, a:b]
        if np.count_nonzero(missing) >= max(6, h) and np.count_nonzero(np.any(missing, axis=1)) >= h * .55:
            return (left + 1, y, right, y + h)
    return None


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


@lru_cache(maxsize=1)
def _german_hyphenator():
    try:
        from pyphen import Pyphen
        return Pyphen(lang="de_DE", left=3, right=3)
    except (ImportError, OSError, KeyError):
        # Existing installations still render if setup has not been rerun.
        return None


@lru_cache(maxsize=4096)
def _word_breaks(word):
    # Keep punctuation attached and avoid splitting acronyms, numbers, links
    # or stylized non-dictionary tokens. Existing hyphens remain a valid break.
    if len(word) > 64:
        return ()
    match = re.fullmatch(r"[„‚«»\"'(]*([A-Za-zÄÖÜäöüßẞ]+(?:-[A-Za-zÄÖÜäöüßẞ]+)*)(?:[.,!?…;:„“”‚‘’«»\"')]+)?", word)
    if not match:
        return ()
    body = match[1]
    offset = match.start(1)
    breaks = []
    dictionary = None
    for part in body.split("-"):
        if offset != match.start(1) and len(part) >= 2:
            breaks.append((offset, ""))
        if len(part) >= 6 and not part.isupper():
            dictionary = dictionary or _german_hyphenator()
            if dictionary:
                # The algorithm inserts only a visible line-final hyphen. Skip
                # any special patterns which would alter the spelling itself.
                breaks.extend((offset + int(position), "-") for position in dictionary.positions(part)
                              if not getattr(position, "data", None))
        offset += len(part) + 1
    return tuple(breaks)


def _line_options(words, breaks, first):
    """Yield the visible words and continuation state at each legal line end."""
    index, offset = first
    complete = []
    for i in range(index, len(words)):
        word, bold = words[i]
        start = offset if i == index else 0
        for split, suffix in breaks[i]:
            if split - start >= 3:
                yield (*complete, (word[start:split] + suffix, bold)), (i, split), bool(suffix)
        complete.append((word[start:], bold))
        yield tuple(complete), (i + 1, 0), False


def _stepped_caption(mask):
    """Find two rectangular text zones in a joined, upper-right to lower-left caption."""
    ys = np.flatnonzero(np.any(mask != 0, axis=1))
    if len(ys) < 30:
        return None
    top, height = ys[0], ys[-1] - ys[0] + 1
    width = mask.shape[1]
    tolerance = max(2, round(width * .018))

    def band(start, end):
        spans = []
        for row in mask[top + round(height * start):top + round(height * end)]:
            active = np.flatnonzero(row)
            if not len(active) or len(active) < active[-1] - active[0] + 1 - tolerance:
                return None
            spans.append((active[0], active[-1]))
        left, right = np.array(spans).T
        if np.ptp(left) > tolerance or np.ptp(right) > tolerance:
            return None
        return float(np.median(left)), float(np.median(right))

    upper, middle, lower = band(.12, .24), band(.43, .57), band(.77, .89)
    if any(part is None for part in (upper, middle, lower)):
        return None
    left_top, right_top = upper
    left_mid, right_mid = middle
    left_bottom, right_bottom = lower
    if not (abs(left_mid - left_bottom) <= tolerance and abs(right_mid - right_top) <= tolerance
            and left_top - left_bottom >= width * .19 and right_top - right_bottom >= width * .19
            and right_bottom - left_top >= max(6, width * .07)
            and right_top - left_top >= width * .25 and right_bottom - left_bottom >= width * .25):
        return None

    # The shoulder and notch reconstruct the two overlapping rectangles.
    # Let both blocks use their full height. A line can borrow a small
    # amount of width at the join; the real outline still clips the mask.
    shared = []
    for y in ys:
        xs = np.flatnonzero(mask[y])
        if xs[0] <= (left_bottom + left_top) / 2 and xs[-1] >= (right_bottom + right_top) / 2:
            shared.append(int(y))
    if len(shared) < height * .12:
        return None
    borrow = max(3, round(width * .10))
    return ((max(0, round(left_top) - borrow), int(top), round(right_top) + 1, shared[-1] + 1),
            (round(left_bottom), shared[0], min(width, round(right_bottom) + 1 + borrow), int(ys[-1]) + 1))


def _placement_bounds(layout):
    line_boxes = []
    for runs, x, baseline in layout:
        boxes = [(left + x + offset, top + baseline, right + x + offset, bottom + baseline)
                 for text, offset, font in runs
                 for left, top, right, bottom in (font.getbbox(text, anchor="ls"),)]
        line_boxes.append((min(box[0] for box in boxes), min(box[1] for box in boxes),
                           max(box[2] for box in boxes), max(box[3] for box in boxes)))
    return line_boxes


def _separate_blocks(first, second, gap):
    # The overlap is shared layout space, not part of either printed block.
    # Avoid collisions, but don't leave an artificial horizontal gutter.
    one, two = _placement_bounds(first), _placement_bounds(second)
    return (one[0][1] < two[0][1] and
            all(r1 + gap <= l2 or r2 + gap <= l1 or b1 + gap <= t2 or b2 + gap <= t1
                for l1, t1, r1, b1 in one for l2, t2, r2, b2 in two))


def _stepped_layout(words, safe, boxes, paths, maximum, minimum):
    if not words or len(words) > 160:
        return None
    def text_masks(bounds):
        return tuple(safe[y0:y1, x0:x1] for x0, y0, x1, y1 in bounds)

    masks = text_masks(boxes)
    if any(not mask.size for mask in masks):
        return None

    def place(group, index, size, bounds=boxes, regions=masks):
        if (local := _layout(group, regions[index], paths, size, min_size=size)) is not None:
            x0, y0, _, _ = bounds[index]
            return [(runs, x + x0, baseline + y0) for runs, x, baseline in local]
        return None

    # A very short caption can read naturally as one block. For longer ones
    # keep complete words in each box whenever the readable font range allows.
    if len(words) < 4:
        for size in range(maximum, minimum - 1, -1):
            if (layout := place(words, 0, size)) is not None:
                return layout
    areas = [np.count_nonzero(mask) for mask in masks]
    if not all(areas):
        return None
    upper_share = areas[0] / sum(areas)
    lengths = [len(word) + 1 for word, _ in words]
    cumulative = np.cumsum(lengths) / sum(lengths)

    def cost(split):
        prefix = words[split - 1][0].rstrip('”»“"’)')
        boundary = .13 if prefix.endswith((".", "!", "?", "…", ";", ":")) else .08 if prefix.endswith(",") else 0
        return abs(cumulative[split - 1] - upper_share) - boundary

    min_words = 2 if len(words) >= 4 else 1
    splits = sorted(range(min_words, len(words) - min_words + 1), key=cost)
    upper, lower = boxes
    seam = round((upper[3] + lower[1]) / 2)
    for size in range(maximum, minimum - 1, -1):
        gap = max(3, round(size * .35))
        for split in splits:
            first = place(words[:split], 0, size)
            if first is not None and (second := place(words[split:], 1, size)) is not None:
                if _separate_blocks(first, second, gap):
                    return first + second
        # If both centered blocks need the same pixels, use the invisible
        # seam as a fallback instead of letting the blocks overlap.
        divided = ((*upper[:3], seam - gap // 2),
                   (lower[0], seam + (gap + 1) // 2, *lower[2:]))
        trimmed = text_masks(divided)
        if all(mask.size for mask in trimmed):
            for split in splits:
                first = place(words[:split], 0, size, divided, trimmed)
                if first is not None and (second := place(words[split:], 1, size, divided, trimmed)) is not None:
                    return first + second
    return None


@dataclass(frozen=True)
class SourceLines:
    count: int
    height: float
    pitch: float
    center: float


def source_lines(ink, words):
    """Measure printed rows without counting isolated punctuation as words."""
    if len(words) > 24:
        # Long captions use the paragraph width estimate in _layout.
        return None
    ys = np.flatnonzero(ink.any(axis=1))
    if not len(ys):
        return None
    bands = np.split(ys, np.flatnonzero(np.diff(ys) > 1) + 1)
    bands = [b for b in bands if len(b) >= 5]
    if not 1 <= len(bands) <= 12:
        return None
    row_height = float(np.median([len(b) for b in bands]))
    if any(not .65 * row_height <= len(b) <= 1.45 * row_height for b in bands):
        return None
    centers = [(b[0] + b[-1] + 1) / 2 for b in bands]
    gaps = np.diff(centers)
    if len(gaps) and (min(gaps) < row_height or max(gaps) > 2.2 * row_height):
        return None
    # Descenders and accents can extend beyond the typical capital height.
    stats = cv2.connectedComponentsWithStats(ink.astype(np.uint8))[2][1:]
    heights = stats[:, cv2.CC_STAT_HEIGHT]
    letters = heights[(heights >= .45 * row_height) & (heights <= 1.35 * row_height)]
    if len(letters) < 3:
        return None
    cap = float(np.clip(np.percentile(letters, 80), .75 * row_height, row_height))
    return SourceLines(len(bands), cap, float(np.median(gaps)) if len(gaps) else 1.5 * cap,
                       float((centers[0] + centers[-1]) / 2))


def _narrow_breaks(word):
    # Only for a final tight fit. Keep the actual capitals in the drawn runs.
    if re.fullmatch(r"[A-ZÄÖÜẞ]{9,}[.!?…-]*", word):
        return _word_breaks(word.rstrip("-").lower())
    if re.fullmatch(r"\d+-[A-Za-zÄÖÜäöüß]+(?:-[A-Za-zÄÖÜäöüß]+)*[.!?…]*", word):
        return tuple((m.end(), "") for m in re.finditer("-", word))
    return _word_breaks(word)


def _layout(words, safe_region, paths, max_size, min_size=11, *, min_lines=1, anchor_y=None,
            source=None, narrow=False):
    height, width = safe_region.shape
    if not words or len(words) > 160:
        return None

    # Integral sum checks the full text bounding box, including ascenders and descenders.
    blocked = cv2.integral((safe_region == 0).astype(np.uint8))
    whole_words = ((),) * len(words)
    hyphenated = None
    fallback = None
    end = (len(words), 0)
    if source:
        # Point sizes are not comparable across fonts. Scale from the actual
        # capital height, including when the user has selected a custom font.
        _, top, _, bottom = _font(paths[0], 100).getbbox("H")
        target_size = max(1, round(100 * source.height / max(1, bottom - top)))
        max_size = min(max_size, max(min_size, target_size))
    for size in range(max_size, min_size - 1, -1):
        if fallback and size < fallback[0]:
            break
        fonts = tuple(_font(path, size) for path in paths)
        ascent = max(font.getmetrics()[0] for font in fonts)
        descent = max(font.getmetrics()[1] for font in fonts)
        stride = round((ascent + descent) * 0.95)
        possible = max(1, height // stride)
        if len(words) > 24:
            # Measuring a whole paragraph with getbbox also rasterizes its
            # glyphs. Only a width estimate is needed for balancing lines.
            advances = {item: fonts[int(item[1])].getlength(item[0]) for item in set(words)}
            target_width = sum(advances[item] for item in words) + (len(words)-1)*fonts[0].getlength(" ")
        else:
            bounds = _line(words, fonts)[0]
            target_width = bounds[2] - bounds[0]
            if source:
                # Keep visible ascenders and descenders apart even with
                # umlauts and mixed styles, without reserving unused space.
                ascent, descent = -bounds[1], bounds[3]
                extent = ascent + descent
                stride = max(extent + 2, round(source.pitch * size / target_size))
                possible = 1 + (height - extent) // stride
        # Skip impossible sizes before enumerating all hyphenation paths.
        # Allow generous slack for kerning and omitted spaces at line ends.
        min_rows = max(min_lines, int(np.ceil(target_width / ((width + size) * 1.15))))
        if min_rows > possible:
            continue

        @lru_cache(maxsize=2048)
        def measure(pieces):
            return _line(pieces, fonts)

        @lru_cache(maxsize=2048)
        def position(bounds, baseline):
            left, top, right, bottom = bounds
            x = (width - right - left) // 2
            x1, x2 = x + left, x + right + 1
            y1, y2 = baseline + top, baseline + bottom + 1
            if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
                return None
            if blocked[y2, x2] - blocked[y1, x2] - blocked[y2, x1] + blocked[y1, x1]:
                columns = blocked[y2] - blocked[y1]
                span = x2 - x1
                starts = np.flatnonzero(columns[span:] == columns[:-span])
                if not len(starts):
                    return None
                x = int(starts[np.argmin(abs(starts - x1))]) - left
            return x

        # In a short shout, try a slightly smaller unbroken word before
        # committing to a dictionary break. Keep the best split as a fallback.
        for split_words in ((False,) if fallback else (False, True)):
            if split_words and hyphenated is None:
                hyphenated = tuple((_narrow_breaks if narrow else _word_breaks)(word) for word, _ in words)
            breaks = hyphenated if split_words else whole_words
            if split_words and not any(breaks):
                continue
            max_lines = min(160, possible, len(words) + sum(map(len, breaks)))

            @lru_cache(maxsize=2048)
            def visible_lines(first):
                options = []
                for pieces, after, with_hyphen in _line_options(words, breaks, first):
                    extent, runs = measure(pieces)
                    if extent[2] - extent[0] + 1 > width:
                        # An appended hyphen may make a split wider than a
                        # later unhyphenated end, so stop only at a whole word.
                        if not after[1]:
                            break
                        continue
                    options.append((extent, runs, after, with_hyphen))
                return options

            counts = range(min_rows, max_lines + 1)
            if source:
                preferred = min(source.count, len(words))
                counts = sorted(counts, key=lambda count: abs(count - preferred))
            for lines in counts:
                span = (lines - 1) * stride + ascent + descent
                start = (height - span) // 2 + ascent
                if anchor_y is not None:
                    # Shift the entire block, not just individual lines, and
                    # keep ordinary line spacing and font metrics intact.
                    start = int(np.clip(round(anchor_y - span / 2), 0, max(0, height - span))) + ascent
                target = target_width / lines

                @lru_cache(maxsize=None)
                def fit(row, first):
                    if row == lines:
                        return (0.0, ()) if first == end else None
                    if first == end:
                        return None
                    baseline = start + stride * row
                    best = None
                    for bounds, runs, after, with_hyphen in visible_lines(first):
                        if (row + 1 == lines) != (after == end):
                            continue
                        x = position(bounds, baseline)
                        if x is None:
                            continue
                        tail = fit(row + 1, after)
                        if tail is None:
                            continue
                        left, _, right, _ = bounds
                        penalty = (right - left - target) ** 2 + tail[0]
                        # Prefer to keep a delimited italic phrase on one line
                        # when it fits without reducing the lettering size.
                        if len(paths) == 4 and after != end:
                            next_word, offset = after
                            if words[next_word][1] >= 2 and (offset or words[next_word-1][1] >= 2):
                                penalty += (.85 * target) ** 2
                        if with_hyphen:
                            penalty += (size * 1.5) ** 2
                            if first[1]:
                                penalty += size ** 2
                        if best is None or penalty < best[0]:
                            best = penalty, ((runs, x, baseline), *tail[1])
                    return best

                best = fit(0, (0, 0))
                if best is not None:
                    if split_words and 1 < len(words) <= 8 and size >= 18:
                        ratio = .65 if size >= 36 and len(words) == 2 else .76
                        fallback = (max(14, round(size*ratio)), best[1])
                        break
                    return best[1]
    return fallback[1] if fallback else None


def _narrow_glyphs(words, safe, paths, maximum):
    """Try condensed lettering without expanding the permitted painted area."""
    h, w = safe.shape
    if not (w <= 100 and h > w and len(words) <= 12):
        return None
    for scale in (1, 1.15, 1.3, 1.45):
        wide = cv2.resize(safe, (round(w*scale), h), interpolation=cv2.INTER_NEAREST)
        layout = _layout(words, wide, paths, min(maximum, 15), min_size=8, narrow=True)
        if layout:
            mask = Image.new("L", (wide.shape[1], h))
            _draw_lines(ImageDraw.Draw(mask), layout, 255)
            alpha = np.asarray(mask.resize((w, h), Image.Resampling.BILINEAR))
            if not np.any((alpha > 0) & (safe == 0)):
                return alpha
    return None


def _stacked_vowel(reading, words, safe, paths):
    """Preserve a one-letter-per-row yell without stretching ordinary dialogue."""
    rows = line_bounds(reading.words)
    if (len(rows) < 7 or len(words) != 1 or len(rows) != len(reading.words)
            or not .65*len(rows) <= len(reading.text) <= 1.5*len(rows)
            or not re.fullmatch(r"(?i)[a-z]{1,3}([aeiou])\1{5,}", reading.text)):
        return None
    word, style = words[0]
    vowel = re.search(r"[aeiouäöü]", word, re.I)
    if not vowel or not word.isalpha() or not 2 <= len(word) < len(rows):
        return None
    end = vowel.end()
    stretched = (word[:end] + vowel[0]*(len(rows)-len(word)) + word[end:]).upper()
    pitch = np.median(np.diff([t for _, t, _, _ in rows]))
    for size in range(round(pitch*1.55), 8, -1):
        fonts = tuple(_font(path, size) for path in paths)
        placements = []
        previous = -1
        for c, (l, t, r, b) in zip(stretched, rows):
            (x0, y0, x1, y1), runs = _line([(c, style)], fonts)
            x = round((l+r-x0-x1)/2)
            y = round((t+b-y0-y1)/2)
            if (x+x0 < 0 or y+y0 <= previous or x+x1 > safe.shape[1] or y+y1 > safe.shape[0]
                    or not safe[y+y0:y+y1, x+x0:x+x1].all()):
                break
            previous = y+y1
            placements.append((runs, x, y))
        else:
            return placements
    return None


def compact_layout(words, safe, paths, maximum, anchor=None):
    """Last fit attempt for opt-in rendering, keeping the same pixel mask."""
    center = round(safe.shape[0] / 2 if anchor is None else anchor)
    for offset in (0, -1, 1, -2, 2, -4, 4):
        layout = _layout(words, safe, paths, maximum, min_size=8, anchor_y=center+offset)
        if layout:
            return layout
    return None


def _draw_lines(draw, placements, color):
    for runs, x, baseline in placements:
        for text, offset, font in runs:
            draw.text((x + offset, baseline), text, font=font, anchor="ls", fill=color)


def _nearby_letters(raw, ink, interior, glyph_size, vertical):
    # OCR word boxes may miss a letter or a short line. Recover adjacent
    # glyph-sized components only when entirely inside the known bubble.
    _, labels, stats, _ = cv2.connectedComponentsWithStats(raw.astype(np.uint8))
    reach = max(4, round(glyph_size * .85))
    # A missed line can be farther away than the gap between letters.
    along_line = 2 * reach + 1
    across_lines = 2 * max(reach, round(glyph_size * 1.8)) + 1
    window = (across_lines, along_line) if vertical else (along_line, across_lines)
    search = cv2.dilate(ink.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, window)) > 0
    nearby = np.unique(labels[search & raw])
    unsafe = set(np.unique(labels[raw & ~interior]))
    out = ink.copy()
    for index in nearby:
        if index in unsafe:
            continue
        x, y, w, h, area = stats[index]
        width, height = (h, w) if vertical else (w, h)
        if area >= 3 and width <= 5 * glyph_size and height <= 1.65 * glyph_size:
            out[y:y+h, x:x+w] |= labels[y:y+h, x:x+w] == index
    return out


def _exact_word_area(shape, words):
    area = np.zeros(shape, np.uint8)
    for x, y, w, h in words:
        cv2.rectangle(area, (x, y), (x + w - 1, y + h - 1), 255, cv2.FILLED)
    return area > 0


def _small_rim_overlap(raw, safe, words):
    confirmed = raw & _exact_word_area(raw.shape, words)
    outside = np.count_nonzero(confirmed & ~safe)
    inside = np.count_nonzero(confirmed & safe)
    return 0 < outside <= 12 and outside <= .014 * inside


def _verified_rim_clip(raw, interior, words):
    """Allow a little clipping only when the exact OCR boxes mostly remain inside."""
    confirmed = raw & _exact_word_area(raw.shape, words)
    outside = np.count_nonzero(confirmed & ~interior)
    inside = np.count_nonzero(confirmed & interior)
    if not (inside >= 32 and 0 < outside <= 96 and outside <= .20 * inside):
        return False
    for x, y, w, h in words:
        area = np.s_[max(0, y):y + h, max(0, x):x + w]
        exact = confirmed[area]
        # Never erase a word that's essentially outside the usable contour.
        if np.count_nonzero(exact & ~interior[area]) > .28 * np.count_nonzero(exact):
            return False
    return True



def _outlined_edge(rgb, region, reading, text, fonts, *, custom_fonts=None, dry_run=False):
    """Large, saturated display letters with a pale rim and offset shadow."""
    if not region.detected_text or reading.vertical or len(reading.words) < 2:
        return None
    source = region.crop(rgb)
    height, width = source.shape[:2]
    if min(height, width) < 120:
        return None
    _, sat, value = cv2.split(cv2.cvtColor(source, cv2.COLOR_RGB2HSV))
    core = (sat >= 105) & (value <= 222)
    pale = (sat < 33) & (value >= 231)
    expected = _exact_word_area(core.shape, reading.words)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(core.astype(np.uint8))
    def grow(mask, radius):
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
        return cv2.dilate(mask.astype(np.uint8), kernel) > 0

    nominal = np.median([word[3] for word in reading.words])
    rim_size = max(3, min(5, round(nominal * .03)))
    glyphs = []
    for index, (x, y, w, h, area) in enumerate(stats[1:], 1):
        if not (8 <= h <= nominal * 1.12 and 4 <= w <= nominal and area >= 30
                and area >= .14 * w * h):
            continue
        part = np.s_[max(0, y-rim_size):y+h+rim_size, max(0, x-rim_size):x+w+rim_size]
        component = labels[part] == index
        if np.count_nonzero(component & expected[part]) < .84 * area:
            continue
        collar = grow(component, rim_size) & ~component
        if np.count_nonzero(collar & pale[part]) >= .54 * np.count_nonzero(collar):
            glyphs.append((index, x, y, w, h))
    body = [row for row in glyphs if row[4] >= max(18, nominal * .24)]
    expected_count = sum(character.isalnum() or character in "!?" for character in reading.text)
    if not 6 <= expected_count <= 75 or not .80 * expected_count <= len(body) <= 1.20 * expected_count:
        return None
    size = int(np.median([h for _, _, _, _, h in body]))
    if size < 24 or any(not .69 * size <= h <= 1.5 * size for _, _, _, _, h in body):
        return None
    bodies = np.isin(labels, [entry[0] for entry in body])
    if not all(np.count_nonzero(bodies[y:y+h, x:x+w]) >= size for x,y,w,h in reading.words):
        return None
    nearby = grow(bodies, max(6, round(size * .32)))
    dots = [index for index,x,y,w,h in glyphs if h < .4 * size
            and np.any(nearby[y:y+h, x:x+w])]
    selected = bodies | np.isin(labels, dots)
    outline = grow(selected, min(12, max(4, round(size * .08))))
    # The visible text may cast an offset shadow. Only follow dark pixels a
    # short distance down/right of the verified stroke, not connected art.
    shadow_zone = np.zeros_like(core)
    for dx, dy in ((.05, .06), (.08, .11), (.11, .16)):
        sx, sy = round(size*dx), round(size*dy)
        shadow_zone[sy:, sx:] |= outline[:-sy, :-sx]
    erase = outline | (grow(shadow_zone & (value < 150), 2) & grow(outline, round(size * .20)))
    if erase.mean() > .47 or np.any(erase[[0,-1]]) or np.any(erase[:,[0,-1]]):
        return None
    ys, xs = np.where(outline)
    margin = max(4, round(size * .14))
    top, bottom = max(0, int(ys.min()) - margin), min(height, int(ys.max()) + 1 + margin)
    left, right = max(0, int(xs.min()) - margin), min(width, int(xs.max()) + 1 + margin)
    allowed = np.full((bottom-top, right-left), 255, np.uint8)
    allowed[[0, -1]] = 0
    allowed[:, [0, -1]] = 0
    font = custom_fonts / "BoldItalic.ttf" if custom_fonts else fonts / "ComicNeue-BoldItalic.ttf"
    words = _words(text)
    layout = _layout(words, allowed, (font, font), min(115, round(size * 1.02)), min_size=14,
                     min_lines=min(3, len(words)))
    if layout is None:
        return None
    if not dry_run:
        rgb_colors = source.copy()
        fallback_color = np.median(source[selected], axis=0)
        # Multi-scale inpaint keeps a large brush-stroke repair local, without
        # turning the entire detector rectangle into one flat color.
        divisor = max(1, round(size / 28))
        dimensions = (max(1, width//divisor), max(1, height//divisor))
        small_image = cv2.resize(source, dimensions, interpolation=cv2.INTER_AREA)
        small_mask = cv2.resize(erase.astype(np.float32), dimensions, interpolation=cv2.INTER_AREA) > .05
        restored = cv2.inpaint(small_image, small_mask.astype(np.uint8), 3, cv2.INPAINT_TELEA)
        restored = cv2.resize(restored, (width, height), interpolation=cv2.INTER_CUBIC)
        source[erase] = restored[erase]
        piece = source[top:bottom, left:right]
        for line in layout:
            glyph = Image.new("L", (right-left, bottom-top))
            _draw_lines(ImageDraw.Draw(glyph), [line], 255)
            alpha = np.asarray(glyph).astype(np.float32) / 255
            ys_ink = np.flatnonzero(alpha.any(axis=1))
            if not len(ys_ink):
                continue
            center = top + np.mean(ys_ink)
            color_zone = selected[max(0, round(center-size*.55)):min(height, round(center+size*.55))]
            original_zone = rgb_colors[max(0, round(center-size*.55)):min(height, round(center+size*.55))]
            color = np.median(original_zone[color_zone], axis=0) if color_zone.any() else fallback_color
            stroke_size = max(2, round(size * .046))
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*stroke_size+1, 2*stroke_size+1))
            edge = cv2.dilate(alpha, kernel)
            visible = edge > 0
            piece[visible] = np.round(piece[visible]*(1-edge[visible,None]) +
                                      (edge-alpha)[visible,None]*255 + alpha[visible,None]*color).astype(np.uint8)
    return "übersetzt", "BoldItalic", "rand_erzwungen"


def _oversized_word(reading):
    # Older checkpoints may include part of a drawing beside several
    # regular text rows. Do not treat that tall outlier as a word stencil.
    heights = [box[3] for box in reading.words]
    return not reading.vertical and len(heights) >= 5 and max(heights) >= 3 * np.median(heights)


def _isolated_rows(raw, inside, boxes, footprint):
    """Recover full ink rows when overlapping word boxes include a curved rim."""
    bounds = line_bounds(boxes)
    if len(bounds) < 3 or not any(a[3] > b[1] for a, b in zip(bounds, bounds[1:])):
        return None
    ink = raw & inside
    outside = raw & ~inside
    if not (outside & footprint).any() or not ink.any():
        return None
    # Never clip a fused letter to the balloon mask. Let the original
    # forced replacement handle actual contact.
    kernel = np.ones((3, 3), np.uint8)
    fringe = cv2.dilate(ink.astype(np.uint8), kernel) > 0
    if (fringe & outside).any():
        return None
    _, tags, stats, _ = cv2.connectedComponentsWithStats(outside.astype(np.uint8))
    for i in np.unique(tags[outside & footprint]):
        x, y, w, h, area = stats[i]
        if area >= 3 and x and y and x+w < raw.shape[1] and y+h < raw.shape[0]:
            return None
    rows = np.flatnonzero(ink.any(axis=1))
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > 2)+1)
    if len(bands) != len(bounds):
        return None
    if any(not ink[y:y+h, x:x+w].any() for x, y, w, h in boxes):
        return None
    for band, (left, top, right, bottom) in zip(bands, bounds):
        height = int(band[-1]-band[0]+1)
        if height < 6 or band[0] < top-2 or band[-1] >= bottom+2:
            return None
        cols = np.flatnonzero(ink[band].any(axis=0))
        if max(abs(cols[0]-left), abs(cols[-1]+1-right)) > .75*height:
            return None
    # Dots beyond the last word box can still belong to an ellipsis.
    # Only small disconnected marks may extend past the padded stencil.
    if np.any(ink & ~footprint):
        _, labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
        if np.any(stats[np.unique(labels[ink & ~footprint]), 4] > 6):
            return None
    return fringe & inside


def replace_at_edge(rgb, gray, region, reading, text, fonts, threshold=155, *,
                    custom_fonts=None, dry_run=False):
    """Last resort for confirmed positions: overpaint only near original glyphs."""
    source = region.crop(rgb)
    grayscale = region.crop(gray)
    height, width = grayscale.shape
    boxes = reading.words
    if not boxes or any(w < 2 or h < 2 or x < 0 or y < 0 or x+w > width or y+h > height
                        for x, y, w, h in boxes):
        return None
    rows = len(line_bounds(boxes))
    if (not reading.vertical and rows >= 3 and re.search(r"[~～〜]{4,}", reading.text)
            and sum(char.isalnum() for char in reading.text) < 2 * rows):
        return None
    if outlined := _outlined_edge(rgb, region, reading, text, fonts,
                                  custom_fonts=custom_fonts, dry_run=dry_run):
        return outlined
    if _oversized_word(reading):
        return None
    # Oversized word boxes can contain an entire part of the drawing.
    # For open lettering never use those boxes as an erase stencil.
    if (region.detected_text and not reading.vertical and len(boxes) >= 3
            and max(b[3] for b in boxes) > .48*height):
        return None
    core = _exact_word_area(grayscale.shape, boxes)
    # A giant rectangular detector box on artwork is not a glyph mask.
    if (region.detected_text and core.mean() > .42
            and np.median([word[3] for word in boxes]) >= 48
            and np.mean(np.ptp(source, axis=2) > 24) > .12):
        return None
    raw = grayscale < threshold
    inside = region.mask > 0
    exact = raw & core
    if np.count_nonzero(exact) < 8:
        return None
    for x, y, w, h in boxes:
        word = exact[y:y+h, x:x+w]
        # An empty/misaligned box or one with no visible glyphs inside the old
        # contour is not reliable enough to sacrifice the artwork around it.
        if (np.count_nonzero(word) < 3 or
                np.count_nonzero(word & inside[y:y+h, x:x+w]) < max(2, np.count_nonzero(word) * .40)):
            return None

    size = np.median([word[2 if reading.vertical else 3] for word in boxes])
    pad = max(2, min(4, round(size * .20)))
    dilate = lambda mask, n: cv2.dilate(mask.astype(np.uint8),
                                       np.ones((n * 2 + 1, n * 2 + 1), np.uint8)) > 0
    footprint = dilate(core, pad)
    if region.detected_text:
        # A detector crop often cuts through the balloon wall itself. Keep
        # strokes which run out of the crop separate from enclosed glyphs.
        _, labels = cv2.connectedComponents(raw.astype(np.uint8))
        boundary = np.unique(np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1])))
        wall = raw & np.isin(labels, boundary)
        if wall.any():
            if np.count_nonzero(wall & exact) > .12 * np.count_nonzero(exact):
                return None
            footprint &= ~dilate(wall, 1)
            if any(not (exact & footprint)[y:y+h, x:x+w].any() for x, y, w, h in boxes):
                return None
    # Include antialiasing and just the adjacent dark ink, never propagate
    # through a connected component that could include an entire drawing.
    erase = dilate(raw & footprint, 1) & footprint
    if not region.detected_text and not reading.vertical:
        isolated = _isolated_rows(raw, inside, boxes, footprint)
        if isolated is not None:
            erase = isolated
    exterior = erase & ~inside
    exterior_count = np.count_nonzero(exterior)
    if exterior_count > max(32, .35 * np.count_nonzero(erase)):
        # When a thin contour runs directly through several verified letters,
        # the fraction outside can be misleading. Accept more only within a
        # shallow strip next to this contour; every pixel must still be in the
        # padded word stencil, never a flood-fill through attached artwork.
        edge_width = max(3, min(9, round(size * .55)))
        close_to_word = dilate(core, 1)
        if (reading.vertical or region.detected_text or inside.mean() < .20
                or exterior_count > .52 * np.count_nonzero(erase)
                or exterior_count > .40 * np.count_nonzero(core)
                or np.any(exterior & ~dilate(inside, edge_width))
                or np.count_nonzero(exterior & ~close_to_word) > max(4, .15 * exterior_count)):
            return None
    pale = inside & ~footprint & (grayscale >= max(195, threshold + 15))
    if np.count_nonzero(pale) < 18:
        return None
    lo, hi = np.quantile(source[pale], [.1, .9], axis=0)
    textured = np.max(hi - lo) > 24
    if textured:
        # Use the surrounding light paper rather than a flat patch, but only
        # on small lettering where the nearby background still gives enough
        # support. A detector covering mostly illustration is not a mask.
        surroundings = dilate(footprint, max(4, min(12, round(size * .58)))) & ~footprint & inside
        if (reading.vertical or size > 35 or len(boxes) > 20 or np.mean(erase) > .27
                or np.count_nonzero(pale & surroundings) < max(18, .38 * np.count_nonzero(surroundings))):
            return None
    # New lettering stays entirely within the existing contour, never over
    # unrelated dark ink that is outside the localized erase footprint.
    safe = cv2.erode(region.mask, np.ones((5, 5), np.uint8),
                     borderType=cv2.BORDER_CONSTANT, borderValue=0)
    safe[dilate(raw & ~erase, 1)] = 0
    words = _words(text)
    style, paths = dialogue_fonts(exact, words, fonts, custom_fonts, reading.vertical)
    if style == "Regular":
        words, paths = _local_italics(grayscale, reading, words, paths, fonts, custom_fonts)
    maximum = min(72, max(14, round(min(height, width) * .31)), max(14, round(size * 1.55)))
    anchor = None if reading.vertical else float(np.median([(t+b)/2 for _,t,_,b in line_bounds(boxes)]))
    layout = compact_layout(words, safe, paths, maximum, anchor)
    if layout is None and anchor is not None and abs(anchor-height/2) > 4:
        layout = compact_layout(words, safe, paths, maximum)
    if layout is None:
        return None
    if not dry_run:
        cleaned = source.copy()
        if textured:
            reconstructed = cv2.inpaint(source.copy(), erase.astype(np.uint8), 3, cv2.INPAINT_TELEA)
            cleaned[erase] = reconstructed[erase]
        else:
            cleaned[erase] = np.median(source[pale], axis=0)
        rendered = Image.fromarray(cleaned)
        color = tuple(int(channel) for channel in np.median(source[exact], axis=0))
        _draw_lines(ImageDraw.Draw(rendered), layout, color)
        source[:] = np.asarray(rendered)
    return "übersetzt", style, "rand_erzwungen"



def _paper_specks(source, erase, safe):
    """Include isolated neutral compression specks next to ink on white paper."""
    near = cv2.dilate(erase.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    low = source.min(axis=2)
    # Label the entire residual, including pixels outside the permitted area.
    # Otherwise a crossing stroke could look like an isolated dot at the edge.
    residual = (low < 248) & ~erase
    candidate = residual & near & (safe > 0) & (low >= 225) & (source.max(axis=2)-low <= 4)
    if candidate.sum() < 8:
        return erase
    count, labels, stats, _ = cv2.connectedComponentsWithStats(residual.astype(np.uint8))
    small = stats[:, cv2.CC_STAT_AREA] <= 4
    small[0] = False
    small[np.unique(labels[~candidate])] = False
    return erase | small[labels] if small.sum() >= 6 else erase


def _paper_layout(source, mask, reading):
    """Exclude pale artwork and balloon tails from the typesetting area."""
    if reading.vertical or len(reading.words) < 2:
        return mask, None
    paper = (source.min(axis=2) >= 239) & (mask > 0)
    if not .25 < paper.mean() < .96 or not np.any((mask > 0) & (np.ptp(source, axis=2) > 24)):
        return mask, None
    # Fill only enclosed holes (printed letters), never the outside of the contour.
    contours, _ = cv2.findContours(paper.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    interior = np.zeros_like(mask)
    cv2.drawContours(interior, [max(contours, key=cv2.contourArea)], -1, 255, cv2.FILLED)
    if any(np.mean(interior[y:y+h, x:x+w] > 0) < .94 for x, y, w, h in reading.words):
        return mask, None
    height, width = mask.shape
    rows = line_bounds(reading.words)
    size = int(np.median([b-t for _, t, _, b in rows]))
    radius = max(2, size//2)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*radius+1, 2*radius+1))
    interior = cv2.morphologyEx(interior, cv2.MORPH_OPEN, kernel)
    interior[mask == 0] = 0
    if len(rows) >= 2:
        gap, start, end = max((b[1]-a[3], a[3], b[1]) for a, b in zip(rows, rows[1:]))
        if gap >= size and 0 < start < end < height:
            widths = np.count_nonzero(interior, axis=1)
            seam = start + int(np.argmin(widths[start:end]))
            if widths[seam] < .8*min(widths[:start].max(), widths[end:].max()):
                boxes = []
                for top, bottom in ((0, seam), (seam, height)):
                    yy, xx = np.where(interior[top:bottom])
                    boxes.append((int(xx.min()), top+int(yy.min()), int(xx.max()+1), top+int(yy.max()+1)))
                return interior, tuple(boxes)
    return interior, None



def replace(rgb, gray, region, reading, text, fonts, threshold=155, tight=False, custom_fonts=None, *,
            dry_run=False, allow_edge_sliver=False, allow_rim_clip=False, compact=False,
            enclosed_paper=False):
    if _oversized_word(reading):
        return "tinte_am_rand", None, None
    source = region.crop(rgb)
    grayscale = region.crop(gray)
    allowed = _word_areas(region, reading)
    ink = (grayscale < threshold) & (allowed > 0) & (region.mask > 0)
    if not np.any(ink):
        return "keine_tintenmaske", None, None
    isolated = None
    screened = False
    if allow_rim_clip and region.detected_text:
        # Only run this after a normal crop runs into its margin. For open
        # text the rectangular crop is not a real contour of the lettering.
        h, w = grayscale.shape
        guard = max(3, round(min(h, w) * .065))
        if (ink[:guard].any() or ink[-guard:].any() or ink[:, :guard].any() or ink[:, -guard:].any()):
            isolated = open_ink.framed_rows(grayscale, reading)
            if isolated is None:
                isolated = open_ink.separate(grayscale, allowed, reading, threshold)
                if compact and isolated and (screen := open_ink.light_screen(grayscale, isolated, reading)) is not None:
                    isolated = screen
                    screened = True
            if isolated is not None:
                ink = isolated[0]
    if tiny_uncovered_rim(grayscale, region, reading, threshold):
        # A partial mask must not produce translated text beside a surviving
        # original letter, including when reusing an older OCR checkpoint.
        return "tinte_am_rand", None, None
    words = _words(text)
    style, paths = dialogue_fonts(ink, words, fonts, custom_fonts, reading.vertical)
    if style == "Regular":
        words, paths = _local_italics(grayscale, reading, words, paths, fonts, custom_fonts)
    height, width = region.mask.shape
    tall_shout = (not region.detected_text and not reading.vertical and height >= 1.65 * width
                  and len(line_bounds(reading.words)) >= 3)
    if tall_shout and re.search(r"[~～〜]{4,}", reading.text) and sum(
            char.isalnum() for char in reading.text) < 2 * len(line_bounds(reading.words)):
        # A stale full-crop reading may contain only an opening interjection
        # and a long wave. Don't erase the untouched words from other rows.
        return "tinte_am_rand", style, None
    if tall_shout:
        # Keep vocal stretching, but don't let an ornamental wave consume
        # the entire line's width and force the dialogue to microscopic type.
        words = [(re.sub(r"[~～〜]{4,}", "~~", word), bold) for word, bold in words]
    padding = max(3, round(min(height, width) * 0.065))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (padding * 2 + 1, padding * 2 + 1))
    safe = cv2.erode(region.mask, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
    if isolated is not None:
        safe = np.where((safe > 0) & isolated[2], 255, 0).astype(np.uint8)

    maximum = min(72, max(14, round(min(height, width) * 0.31)))
    glyph_axis = 2 if reading.vertical else 3
    original_size = np.median([word[glyph_axis] for word in reading.words])
    maximum = min(72 if region.detected_text else maximum, max(14, int(original_size * 1.55)))
    minimum = min(maximum, max(11, round(original_size * .85)))
    if height > width*1.5 and len(words) == 2 and original_size >= 40:
        minimum = min(minimum, round(original_size*.75))
    paper, lobes = (region.mask, None) if region.detected_text else _paper_layout(source, region.mask, reading)
    boxes = None if region.detected_text else lobes or _stepped_caption(paper)
    printed = None if boxes or reading.vertical or tall_shout else source_lines(ink, words)
    if printed and printed.height > max(2.5 * original_size, 1.5 * max(w[3] for w in reading.words)):
        printed = None

    # Limit off-centre dialogue to a window around the source glyphs. Preserve
    # the dedicated two-lobe layout and the confirmed tall-balloon fallback.
    window = None
    if not boxes and not reading.vertical and not tall_shout:
        rows = line_bounds(reading.words)
        left, top = min(r[0] for r in rows), min(r[1] for r in rows)
        right, bottom = max(r[2] for r in rows), max(r[3] for r in rows)
        if abs(left + right - width) > 3 * original_size or abs(top + bottom - height) > 3 * original_size:
            pad = round(original_size * 2)
            window = (max(0, left-pad), max(0, top-pad), min(width, right+pad), min(height, bottom+pad))

    def fit(mask, floor=None, *, anchor_y=None):
        font_floor = minimum if floor is None else min(minimum, floor)
        if printed and anchor_y is None:
            x, y, end_x, end_y = window or (0, 0, width, height)
            layout = _layout(words, mask[y:end_y, x:end_x], paths, min(72, round(2 * printed.height)),
                             min_size=font_floor, source=printed, anchor_y=printed.center - y)
            if layout:
                return [(runs, dx+x, baseline+y) for runs, dx, baseline in layout]
        if window:
            x, y, end_x, end_y = window
            layout = _layout(words, mask[y:end_y, x:end_x], paths, maximum,
                             min_size=font_floor,
                             anchor_y=(top + bottom) / 2 - y)
            return [(runs, dx+x, baseline+y) for runs, dx, baseline in layout] if layout else None
        if boxes:
            # The two individual boxes are narrower than the joined mask.
            # Let the text give up a little size instead of orphaning a word.
            lobe_minimum = min(maximum, max(11, round(original_size * .78)))
            return _stepped_layout(words, mask, boxes, paths, maximum,
                                   lobe_minimum if floor is None else min(lobe_minimum, floor))
        if tall_shout and len(words) >= 2:
            moderate = min(3, len(words))
            if result := _layout(words, mask, paths, maximum, min_size=font_floor, min_lines=moderate,
                                 anchor_y=anchor_y):
                return result
        return _layout(words, mask, paths, maximum, min_size=font_floor, anchor_y=anchor_y)

    margin = cv2.erode(paper, np.ones((13, 13), np.uint8),
                       borderType=cv2.BORDER_CONSTANT, borderValue=0) if boxes and padding > 6 else safe
    if paper is not region.mask:
        margin = cv2.bitwise_and(margin, cv2.erode(paper, np.ones((7, 7), np.uint8)))
    condensed = None
    layout = None
    if tall_shout:
        # Wide individual capitals have too few ordinary vertical stems
        # for the paragraph-level weight estimate.
        emphatic = np.median([w/max(1, h) for _, _, w, h in reading.words]) > 1.3
        shout_style = "BoldItalic" if emphatic else style
        layout = _stacked_vowel(reading, words, margin, _style_paths(shout_style, fonts, custom_fonts))
        if layout:
            style = shout_style
    if layout is None:
        layout = fit(margin)
    tighter = False
    if layout is None:
        # Keep the contour untouched, but give a long German line the usable
        # inner rim before shrinking it below the normal relative font floor.
        narrow = cv2.erode(paper, np.ones((5, 5), np.uint8),
                           borderType=cv2.BORDER_CONSTANT, borderValue=0)
        if isolated is not None:
            narrow = np.where((narrow > 0) & isolated[2], 255, 0).astype(np.uint8)
        if not region.detected_text:
            layout = fit(narrow)
        if layout is None:
            layout = fit(narrow, floor=9)
        if layout is None and compact and not boxes and not window:
            layout = compact_layout(words, narrow, paths, min(maximum, 14))
        if (layout is None and allow_rim_clip and not region.detected_text and not reading.vertical and not boxes):
            # A balloon's tail or asymmetric border can displace the bounding
            # box center from its actual lettering area. Use the confirmed
            # source rows as alternative anchors, without borrowing outside the
            # same inset contour or lowering the existing readability floor.
            rows = line_bounds(reading.words)
            if rows:
                line_centers = [(top + bottom) / 2 for _, top, _, bottom in rows]
                center = float(np.median(line_centers))
                midpoint = height / 2
                for anchor in (center, (midpoint + center) / 2, center - original_size / 2,
                               center + original_size / 2):
                    if abs(anchor - midpoint) >= 2 and (layout := fit(narrow, floor=9, anchor_y=anchor)):
                        break
        if layout is None and not region.detected_text and not boxes and not window and not reading.vertical:
            condensed = _narrow_glyphs(words, narrow, paths, maximum)
        tighter = layout is not None or condensed is not None
    if layout is None and condensed is None:
        return "text_passt_nicht", style, None

    # Typesetting needs a visual margin. Erasing recognised letters can go closer
    # to a known bubble boundary without erasing its outline.
    erase_area = safe
    clipped = False
    if not region.detected_text:
        outline_margin = np.ones((3, 3) if enclosed_paper else (5, 5), np.uint8)
        erase_area = cv2.erode(region.mask, outline_margin, borderType=cv2.BORDER_CONSTANT, borderValue=0)
        raw = (grayscale < threshold) & (region.mask > 0)
        if np.any(ink & (erase_area == 0)):
            # Preserve the rim. A verified tiny intrusion must not invalidate
            # all the other letters; larger overlaps still stop the erase.
            touches_word = np.any(ink & (erase_area == 0) & _exact_word_area(ink.shape, reading.words))
            if touches_word:
                tiny = allow_edge_sliver and _small_rim_overlap(raw, erase_area > 0, reading.words)
                clipped = (not tiny and allow_rim_clip
                           and _verified_rim_clip(raw, erase_area > 0, reading.words))
                if not (tiny or clipped):
                    return "tinte_am_rand", style, None
                if clipped:
                    ink &= _exact_word_area(ink.shape, reading.words)
            ink &= erase_area > 0
            if not np.any(ink):
                return "keine_tintenmaske", None, None
        if not clipped:
            ink = _nearby_letters(raw, ink, erase_area > 0, original_size, reading.vertical)
    if isolated is not None:
        erase = isolated[1]
    else:
        erase = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        erase &= erase_area > 0
    if np.any(ink & ~erase):
        return "tinte_am_rand", style, None
    background = source[(safe > 0) & ~erase & (grayscale >= threshold)]
    if not len(background):
        return "kein_sicherer_hintergrund", style, None

    lo, hi = np.quantile(background, [0.1, 0.9], axis=0)
    if region.detected_text and np.max(hi - lo) > 10 and not (
            screened and np.min(lo) >= 205 and np.max(hi-lo) <= 45 and np.max(np.ptp(background, axis=1)) <= 10):
        return "kein_sicherer_hintergrund", style, None
    flat = np.max(hi - lo) <= 8 or (region.detected_text and np.max(hi - lo) <= 10)
    method = (("flach" if flat else "telea") + ("+schrift_getrennt" if isolated is not None else "")
              + ("+rand_geclippt" if clipped else "")
              + ("+enger_satz" if tighter else ""))
    if dry_run:
        return "übersetzt", style, method
    cleaned = source.copy()
    if flat:
        if not (isolated or clipped or screened) and np.min(lo) >= 253:
            erase = _paper_specks(source, erase, safe)
        cleaned[erase] = np.median(background, axis=0)
    else:
        reconstruction = cv2.inpaint(source.copy(), erase.astype(np.uint8), 3, cv2.INPAINT_TELEA)
        cleaned[erase] = reconstruction[erase]

    dark_core = ink & (grayscale <= np.quantile(grayscale[ink], 0.30))
    color = tuple(int(channel) for channel in np.median(source[dark_core], axis=0))
    rendered = Image.fromarray(cleaned)
    if condensed is None:
        _draw_lines(ImageDraw.Draw(rendered), layout, color)
    else:
        rendered.paste(color, (0, 0, width, height), Image.fromarray(condensed))
    source[:] = np.asarray(rendered)
    return "übersetzt", style, method
