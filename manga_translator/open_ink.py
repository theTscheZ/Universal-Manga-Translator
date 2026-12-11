"""Recover discrete, confirmed lettering next to continuous panel strokes."""

import cv2
import numpy as np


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
