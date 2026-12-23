"""Recover discrete, confirmed lettering next to continuous panel strokes."""

import cv2
import numpy as np


def _border(gray):
    """Follow a continuous dark contour near the outer edge, one pixel per row."""
    h, w = gray.shape
    strip = gray[:, :max(3, w//4)]
    rule = np.flatnonzero((strip < 130).all(axis=0))
    if len(rule):
        return np.full(h, rule[-1], dtype=int)
    # Prefer the inner side of a nearly black line. A detached letter or
    # a gap in the frame cannot serve as a continuous protective boundary.
    cost = strip.astype(float) + np.arange(strip.shape[1])[::-1] * .6
    cost[strip >= 130] = np.inf
    back = np.zeros_like(strip, dtype=np.int8)
    for y in range(1, h):
        prev = np.pad(cost[y-1], 1, constant_values=np.inf)
        paths = np.stack((prev[:-2]+6, prev[1:-1], prev[2:]+6))
        back[y] = paths.argmin(axis=0) - 1
        cost[y] += paths.min(axis=0)
    if not np.isfinite(cost[-1]).any():
        return None
    edge = np.empty(h, dtype=int)
    edge[-1] = cost[-1].argmin()
    for y in range(h-1, 0, -1):
        edge[y-1] = edge[y] + back[y, edge[y]]
    return edge


def framed_rows(gray, reading):
    """Separate tall shouts between two lines even when glyphs touch both."""
    h, w = gray.shape
    if (reading.vertical or reading.language != "en" or len(reading.words) < 3
            or not 45 <= w <= 360 or not 1.3*w <= h <= min(5*w, 800)):
        return None
    left = _border(gray)
    right = _border(gray[:, ::-1])
    if left is None or right is None:
        return None
    xs = np.arange(w)[None, :]
    inside = (xs > left[:, None]) & (xs < w-1-right[:, None])
    ink = (gray < 155) & inside
    active = np.flatnonzero(ink.sum(axis=1) > .12*w)
    rows = np.split(active, np.flatnonzero(np.diff(active) > 3)+1)
    if not 3 <= len(rows) <= 10 or min(map(len, rows)) < 9:
        return None
    size = int(np.median([len(row) for row in rows]))
    if any(not .70*size <= len(row) <= 1.35*size for row in rows):
        return None
    bands = np.zeros(h, bool)
    for row in rows:
        bands[max(0, row[0]-3):row[-1]+4] = True
    # Require flat paper between all rows, and regular, glyph-sized strokes.
    if (np.count_nonzero(~bands) < h*.15
            or np.mean(gray[inside & ~bands[:, None]] < 215) > .045):
        return None
    ink &= bands[:, None]
    parts = cv2.connectedComponentsWithStats(ink.astype(np.uint8))[2][1:]
    count = sum(.55*size <= gh <= 1.4*size and 2 <= gw <= size*1.6 for _, _, gw, gh, _ in parts)
    expected = sum(c.isalnum() for c in reading.text)
    if expected < 7 or not .72*expected <= count <= 1.6*expected:
        return None
    erase = (cv2.dilate(ink.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & inside
    safe = cv2.erode(inside.astype(np.uint8), np.ones((5, 5), np.uint8))
    return ink, erase, safe > 0


def light_screen(gray, isolated, reading):
    """Allow type over isolated light dots, keeping nearby outlines protected."""
    ink, erase, safe = isolated
    if max(gray.shape) > 240 or not .03 <= ink.mean() <= .28 or np.mean(gray >= 218) < .6:
        return None
    dots = (gray < 218) & ~erase
    _, labels, stats, _ = cv2.connectedComponentsWithStats(dots.astype(np.uint8), connectivity=4)
    small = np.flatnonzero(stats[:, 4] <= 3)
    small = small[small != 0]
    if len(small) < 10:
        return None
    # A detached punctuation dot can fall just outside the original
    # dilation. Require a matching stem, a word box and a clear paper rim.
    if reading.text.rstrip().endswith(("?", "!")) and reading.words:
        x, y, w, h = reading.words[-1]
        for i, (a, b, u, v, area) in enumerate(stats[1:], 1):
            if not (1 <= u <= 3 and 1 <= v <= 3 and area >= 2 and a >= 2 and b >= 4
                    and x+.65*w <= a < a+u <= x+w and y+.55*h <= b < b+v <= y+h
                    and a+u+2 <= gray.shape[1] and b+v+2 <= gray.shape[0]):
                continue
            dot = labels == i
            if gray[dot].min() >= 110 or not ink[b-4:b, a:a+u].any():
                continue
            margin = cv2.dilate(dot.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
            if not np.any(margin & dots & ~dot):
                erase = erase | (cv2.dilate(dot.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
                ink = ink | dot
                dots &= ~erase
    protected = (dots & ~np.isin(labels, small)) | ((gray < 185) & ~erase)
    blocked = cv2.dilate(protected.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    return ink, erase, safe | erase | (dots & ~blocked)


def separate(gray, allowed, reading, threshold):
    """Return all glyphs and an edit mask, or None without changing pixels.

    A rectangular detector crop has no real bubble outline. Its edges can
    contain hair or a panel divider, even inside padded word boxes.
    """
    if reading.vertical or len(reading.words) < 2 or np.mean(gray >= 224) < .64:
        return None
    h, w = gray.shape
    size = float(np.median([height for _, _, _, height in reading.words]))
    if size < 12:
        return None
    _, labels, stats, centers = cv2.connectedComponentsWithStats((gray < min(threshold, 162)).astype(np.uint8))
    picked = []
    counts = [0] * len(reading.words)
    for index, (x, y, width, height, area) in enumerate(stats[1:], 1):
        # Exclude dark components continuing out of the crop, including panels
        # and hair. A separate apostrophe may be shorter than the capitals.
        if (x < 2 or y < 2 or x + width > w - 2 or y + height > h - 2
                or height > size * 1.27 or width > size * 1.45
                or area < max(4, height * .6) or area < .16 * width * height
                or not allowed[y:y+height, x:x+width].any()):
            continue
        cx, cy = centers[index]
        rows = [i for i, (left, top, sw, sh) in enumerate(reading.words)
                if left - .14 * size <= cx <= left + sw + .14 * size
                and top - .12 * size <= cy <= top + sh + .12 * size]
        if not rows:
            continue
        if height >= .34 * size:
            counts[rows[0]] += 1
        picked.append(index)
    if any(n == 0 for n in counts) or sum(counts) < 5:
        return None
    # Keep this fallback for complete text blocks, not accidental stroke clusters.
    if reading.word_texts:
        for expected, found in zip(reading.word_texts, counts):
            letters = sum(char.isalnum() for char in expected)
            if letters and not (.70 * letters <= found <= 1.6 * letters + 1):
                return None
    ink = np.isin(labels, picked)
    other = (labels != 0) & ~ink
    kernel = np.ones((3, 3), np.uint8)
    protected = cv2.dilate(other.astype(np.uint8), kernel) > 0
    protected[:2] = protected[-2:] = protected[:, :2] = protected[:, -2:] = True
    if np.any(ink & protected):
        return None
    fringe = np.ones((5, 5), np.uint8)
    erase = (cv2.dilate(ink.astype(np.uint8), fringe) > 0) & ~protected
    area = ((gray >= 218) | erase) & ~protected
    return ink, erase, area
