"""Read condensed white Latin lettering on a strongly chromatic wide strip."""
from dataclasses import dataclass
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import baberu, render


@dataclass
class Candidate:
    box: tuple
    image: np.ndarray
    ink: np.ndarray
    words: tuple
    rows: tuple
    expanded: bool = False


def _fine_line(row, words, assets):
    """Vote at word boundaries so a bad token cannot shift the rest of a line."""
    votes = [{} for _ in words]

    def sample(start, end, margin=2):
        x0 = max(0, words[start][0, 0]-margin)
        x1 = words[end-1][-1, 1]+margin
        image = Image.fromarray(255-row[:, x0:x1]).convert("RGB")
        tokens = baberu.read(image, assets).split()
        if len(tokens) != end-start:
            return
        for i, token in enumerate(tokens, start):
            if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9,.!?'/’:-]*", token):
                key = token.casefold()
                old, count = votes[i].get(key, (token, 0))
                votes[i][key] = old, count+1

    def winner(i):
        ranked = sorted(votes[i].values(), key=lambda item: -item[1])
        if not ranked or ranked[0][1] < 2 or (len(ranked) > 1 and ranked[1][1] == ranked[0][1]):
            return ""
        return ranked[0][0]

    for i in range(len(words)-1):
        sample(i, i+2)
    for i in range(len(words)):
        if not winner(i):
            start = max(0, min(len(words)-3, i-1))
            sample(start, start+3)
        if not winner(i):
            sample(i, i+1)
            if not winner(i):
                sample(i, i+1, 4)
    tokens = [winner(i) for i in range(len(words))]
    return " ".join(token or "[…]" for token in tokens) if sum(map(bool, tokens)) >= .85*len(words) else None


def dark_footer(gray, box, assets):
    """Read very wide fine print for the inspector. Preserve credit lines."""
    x, y, w, h = box
    if not (w >= .75*gray.shape[1] and y >= .88*gray.shape[0] and 10*h <= w and h >= 24):
        return None
    crop = gray[y:y+h, x:x+w]
    ink = crop > 100
    active = np.flatnonzero(ink.any(axis=1))
    if not .035 < ink.mean() < .24 or not len(active):
        return None
    bands = np.split(active, np.flatnonzero(np.diff(active) > 2)+1)
    if len(bands) != 2 or min(map(len, bands)) < h*.24:
        return None
    cut = min(max(h//2, int(bands[0][-1])+1), int(bands[1][0]))
    readings = []
    for row in (crop[:cut], crop[cut:]):
        spans = np.flatnonzero(np.diff(np.r_[False, (row > 100).any(axis=0), False])).reshape(-1, 2)
        gaps = spans[1:, 0]-spans[:-1, 1]
        words = np.split(spans, np.flatnonzero(gaps >= max(4, round(.09*h)))+1)
        if not 10 <= len(words) <= 35:
            return None
        text = _fine_line(row, words, assets)
        if not text:
            return None
        readings.append(text)
    return "\n".join(readings)


def candidate_from_box(rgb, box):
    candidate = _strip(rgb, box)
    if not candidate:
        return None
    x, y, w, h = box
    left, right = candidate.words[0][0], candidate.words[-1][1]
    if left > 1 and right < w-1:
        return candidate
    # A proposal can stop inside a word. Revalidate spacing across the
    # entire enlarged strip, without absorbing another word or caption.
    pad = round(.65*h)
    start = max(0, x-pad) if left <= 1 else x
    end = min(rgb.shape[1], x+w+pad) if right >= w-1 else x+w
    full = _strip(rgb, (start, y, end-start, h))
    if (full and len(full.words) == len(candidate.words)
            and full.words[0][0] > 1 and full.words[-1][1] < end-start-1):
        full.expanded = True
        return full
    return None


def _strip(rgb, box):
    x, y, w, h = box
    if not (w >= 220 and 18 <= h <= 125 and w / h >= 9):
        return None
    crop = rgb[y:y+h, x:x+w]
    if crop.shape[:2] != (h, w):
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_RGB2HSV)
    hue, sat, value = cv2.split(hsv)
    if np.mean(((hue <= 13) | (hue >= 171)) & (sat >= 95) & (value >= 60)) < .20:
        return None
    white = (sat < 60) & (value > 192)
    rows = np.flatnonzero(white.sum(axis=1) >= max(6, round(.012*w)))
    if not len(rows) or not .42*h <= len(rows) <= .83*h or np.any(np.diff(rows) > 1):
        return None
    top, bottom = int(rows[0]), int(rows[-1]+1)
    white[:top] = white[bottom:] = False
    if not .11 <= white.mean() <= .42:
        return None
    spans = np.flatnonzero(np.diff(np.r_[False, white.sum(axis=0) >= 2, False])).reshape(-1, 2)
    if len(spans) < 14:
        return None
    gaps = spans[1:, 0] - spans[:-1, 1]
    cut = max(4, round((bottom-top)*.22))
    words = tuple((int(group[0, 0]), int(group[-1, 1]))
                  for group in np.split(spans, np.flatnonzero(gaps >= cut)+1))
    if not 6 <= len(words) <= 16 or words[-1][1] - words[0][0] < .85*w:
        return None
    major = gaps[gaps >= cut]
    minor = gaps[gaps < cut]
    if major.min() < 1.65 * max(1, int(minor.max(initial=0))) or major.max() > 2.2 * major.min():
        return None
    return Candidate(tuple(box), crop, white, words, (top, bottom))


def _tokens(text):
    words = text.split()
    if not words or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9'’.,!?:-]*", word) for word in words):
        return []
    return words


def read(candidate, assets):
    """Assemble corroborated local reads, with no manufactured or skipped words."""
    words = candidate.words
    votes = [dict() for _ in words]
    top, bottom = candidate.rows
    tall = bottom-top
    y0, y1 = max(0, top-round(tall*.10)), min(candidate.image.shape[0], bottom+round(tall*.19))
    attempts = set()

    def check(i, j, targets=None):
        if (i, j) in attempts:
            return
        attempts.add((i, j))
        margin = max(3, round(tall*.13))
        x0, x1 = max(0, words[i][0]-margin), min(candidate.image.shape[1], words[j-1][1]+margin)
        source = candidate.image[y0:y1, x0:x1].astype(np.uint16)
        images = (255-source[..., 1], 255-(source[..., 1]+source[..., 2])//2)
        # Recovered, clipped strips are particularly sensitive to small
        # encoder differences. Keep their overlapping votes on one backend.
        options = {"cpu": True} if candidate.expanded else {}
        texts = [_tokens(str(baberu.read(Image.fromarray(gray.astype(np.uint8)).convert("RGB"), assets, **options)))
                 for gray in images]
        if len(texts[0]) != j-i or [w.casefold() for w in texts[0]] != [w.casefold() for w in texts[1]]:
            return
        for offset, token in enumerate(texts[0], i):
            if targets is not None and offset not in targets:
                continue
            key = token.casefold()
            old, count = votes[offset].get(key, (token, 0))
            votes[offset][key] = old, count + 1

    def winner(index, minimum):
        ranked = sorted(votes[index].values(), key=lambda item: -item[1])
        if not ranked or ranked[0][1] < minimum:
            return ""
        if len(ranked) > 1 and ranked[0][1] <= ranked[1][1]:
            return ""
        return ranked[0][0]

    for i in range(0, len(words)-2, 2):
        check(i, i+3)
    check(len(words)-3, len(words))
    # Usually the first tightly spaced reading covers the strip. If one
    # window agrees on the wrong string, a different word context gets a
    # vote rather than discarding every word after that local disagreement.
    contested = {i for i, variants in enumerate(votes) if len(variants) != 1}
    if not contested:
        return " ".join(winner(i, 1) for i in range(len(words)))
    for size in (3, 2, 4, 1):
        need = {i for i in contested if not winner(i, 2)}
        if not need:
            break
        for i in range(len(words)-size+1):
            if not any(j in need for j in range(i, i+size)):
                continue
            # A one-word view cannot establish an unknown word on its own.
            # It may corroborate a word already seen in adjacent context.
            if size == 1 and not votes[i]:
                continue
            check(i, i+size, need)
    result = [winner(i, 2 if i in contested else 1) for i in range(len(words))]
    return " ".join(result) if all(result) else ""


def replace(rgb, found, text, fonts, *, custom_fonts=None, dry_run=False, compact=False):
    x, y, w, h = found.box
    target = rgb[y:y+h, x:x+w]
    safe = np.ones((h, w), np.uint8)
    safe[:3] = safe[-3:] = safe[:, :3] = safe[:, -3:] = 0
    font = custom_fonts / "Bold.ttf" if custom_fonts else fonts / "ComicNeue-Bold.ttf"
    glyph_height = found.rows[1]-found.rows[0]
    layout = render._layout(render._words(text), safe, (font, font), max(14, round(glyph_height*1.10)),
                            min_size=max(10, round(glyph_height*.54)))
    if layout is None and compact:
        layout = render.compact_layout(render._words(text), safe, (font, font), 14)
    if layout is None:
        return "text_passt_nicht", "Bold", None
    if not dry_run:
        radius = min(8, max(2, round(glyph_height * .19)))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*radius+1, 2*radius+1))
        erase = cv2.dilate(found.ink.astype(np.uint8), kernel) > 0
        restored = cv2.inpaint(target.copy(), erase.astype(np.uint8), 3, cv2.INPAINT_NS)
        target[erase] = restored[erase]
        glyphs = Image.new("L", (w, h))
        render._draw_lines(ImageDraw.Draw(glyphs), layout, 255)
        white = np.asarray(glyphs).astype(np.float32)/255
        edge = cv2.dilate(white, np.ones((5, 5), np.uint8))
        visible = (edge > 0) & (safe > 0)
        mix = target[visible] * (1-edge[visible, None]) + np.array([56, 6, 9]) * edge[visible, None]
        target[visible] = np.round(mix * (1-white[visible, None]) + 255 * white[visible, None])
    return "übersetzt", "Bold", "footer_glyphenmaske"
