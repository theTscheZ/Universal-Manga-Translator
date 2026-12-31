"""Find aligned Latin lettering with a light outline on variable backgrounds."""

import re
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import baberu, dark_lettering
from .outlined_text import _kernel, _normalized


def _lines(gray, labels, stats):
    x, y, w, h, area = stats.T
    valid = ((h >= 10) & (h <= 110) & (w >= .20*h) & (w <= 2.45*h)
             & (area >= .14*w*h) & ((area <= .90*w*h) | ((h > 40) & (w < .35*h) & (area <= .95*w*h)))
             & (x >= 2) & (y >= 2) & (x+w <= gray.shape[1]-2) & (y+h <= gray.shape[0]-2))
    ids = []
    for i in np.flatnonzero(valid):
        patch = np.s_[y[i]-2:y[i]+h[i]+2, x[i]-2:x[i]+w[i]+2]
        glyph = labels[patch] == i
        rim = (cv2.dilate(glyph.astype(np.uint8), _kernel(2)) > 0) & ~glyph
        if np.mean(gray[patch][rim] > 180) >= .69:
            ids.append(i)
    if not ids or len(ids) > 1800:
        return []
    ids = np.asarray(ids)
    unused = np.zeros(len(stats), bool)
    unused[ids] = True
    lines = []
    for i in ids[np.argsort(-h[ids], kind="stable")]:
        if not unused[i]:
            continue
        candidates = ids[unused[ids] & (np.abs(y[ids]+h[ids]-y[i]-h[i]) <= .22*h[i])
                         & (h[ids] >= .56*h[i]) & (h[ids] <= 1.35*h[i])]
        order = candidates[np.argsort(x[candidates])]
        for group in np.split(order, np.flatnonzero(x[order[1:]]-x[order[:-1]]-w[order[:-1]] > h[i]) + 1):
            if len(group) < 2 or i not in group:
                continue
            unused[group] = False
            lines.append((int(x[group].min()), int(y[group].min()), int((x[group]+w[group]).max()),
                          int((y[group]+h[group]).max()), int(np.median(h[group])), list(group)))
    return sorted(lines)


def adjacent_lettering(gray, box, size):
    """Look past one mask for similar glyphs on the same or adjacent line."""
    x, y, width, height = box
    if not 8 <= size <= 42 or height > 2.4 * size:
        return False
    margin = round(2.4 * size)
    left, top = max(0, x - margin), max(0, y - margin)
    crop = gray[top:y+height+margin, left:x+width+margin]
    x, y = x-left, y-top
    right, bottom = x+width, y+height
    _, labels, stats, _ = cv2.connectedComponentsWithStats((crop < 115).astype(np.uint8))
    # One omitted letter is too small to form a second row. At the page
    # edge even that one letter can reveal a cut-off caption.
    for a, b, w, h, area in stats[1:]:
        gap = max(x-a-w, a-right)
        if (-min(w*.4, size*.25) <= gap <= .35*size and .65*size <= h <= 1.35*size and .2*h <= w <= 1.4*h
                and abs(b+h-bottom) <= .3*size and .15*w*h <= area <= .85*w*h
                and (left+a <= .5*size or left+a+w >= gray.shape[1]-.5*size)):
            return True
    if np.mean(crop > 215) > .64:
        return False
    for a, b, end, base, other_size, glyphs in _lines(crop, labels, stats):
        if len(glyphs) < 3 or not .65 * size <= other_size <= 1.45 * size:
            continue
        x_gap = max(x-end, a-right)
        y_gap = max(y-base, b-bottom)
        if 0 <= x_gap <= 1.65 * size and abs(bottom-base) <= .34 * size:
            return True
        overlap = min(right, end) - max(x, a)
        if -.20 * size <= y_gap <= 1.25 * size and overlap >= .55 * min(width, end-a):
            return True
    return False


def _thin_ends(gray, labels, stats, row):
    """Recover light end strokes only next to a well-aligned capital row."""
    left, top, right, bottom, size, group = row
    if len(group) < 4 or size > 40 or bottom-top > 1.15*size:
        return row
    x, y, w, h, area = stats.T
    nearby = ((abs(y-top) <= .12*size) & (abs(y+h-bottom) <= .12*size)
              & (w >= .12*h) & (w <= 1.35*h) & (area >= .09*w*h)
              & ((area < .14*w*h) | (w < .20*h) | ((w <= .3*h) & (area > .90*w*h)))
              & (x >= 2) & (y >= 2) & (x+w <= gray.shape[1]-2) & (y+h <= gray.shape[0]-2))
    for gap in (left-x-w, x-right):
        hits = np.flatnonzero(nearby & (gap >= 0) & (gap <= .35*size))
        if len(hits) != 1:
            continue
        i = hits[0]
        patch = np.s_[y[i]-2:y[i]+h[i]+2, x[i]-2:x[i]+w[i]+2]
        glyph = labels[patch] == i
        rim = (cv2.dilate(glyph.astype(np.uint8), _kernel(2)) > 0) & ~glyph
        if np.mean(gray[patch][rim] > 180) < .74:
            continue
        group = [*group, i]
        left, right = min(left, int(x[i])), max(right, int(x[i]+w[i]))
        top, bottom = min(top, int(y[i])), max(bottom, int(y[i]+h[i]))
    return left, top, right, bottom, size, group


def _mixed_background(gray, left, top, right, bottom, size):
    """Look for a caption crossing from white paper into a shaded background."""
    above = gray[max(0, top-size):top, left:right]
    below = gray[bottom:bottom+size, left:right]
    if not above.size or not below.size:
        return False
    dark = [np.mean(strip < 195) for strip in (above, below)]
    return min(dark) < .15 and max(dark) > .35


def _baseline_ends(gray, labels, stats, row):
    """Follow tightly spaced lowercase letters missed by the initial height filter."""
    left, top, right, bottom, size, group = row
    if not 10 <= size <= 24 or len(group) < 3:
        return row
    ids = list(group)
    for leading in (True, False):
        for _ in range(4):
            edge = left if leading else right
            nearby = labels[max(0, bottom-size):bottom, max(0, edge-size):edge+size]
            hits = []
            for i in np.unique(nearby):
                if not i or i in ids:
                    continue
                x, y, w, h, area = stats[i]
                gap = left-x-w if leading else x-right
                if (not 0 <= gap <= .25*size or abs(y+h-bottom) > .12*size
                        or not .72*size <= h <= 1.35*size or not .12*h <= w <= 1.35*h
                        or area < .2*w*h or min(x, y) < 2 or x+w+2 > gray.shape[1] or y+h+2 > gray.shape[0]):
                    continue
                patch = np.s_[y-2:y+h+2, x-2:x+w+2]
                glyph = labels[patch] == i
                rim = (cv2.dilate(glyph.astype(np.uint8), _kernel(2)) > 0) & ~glyph
                if np.mean(gray[patch][rim] > 165) >= .62:
                    hits.append(i)
            if len(hits) != 1:
                break
            i = hits[0]
            ids.append(i)
            x, y, w, h, _ = stats[i]
            left, right = min(left, int(x)), max(right, int(x+w))
            top = min(top, int(y))
    return left, top, right, bottom, size, ids


def _screen_dots(gray, labels, stats, bounds, size):
    """Match tiny components to the paper pattern above and below the text."""
    left, top, right, bottom = bounds
    margin = min(size, 28)
    x, y = max(0, left-3*size), max(0, top-margin)
    crop = gray[y:bottom+margin, x:right+3*size]
    known = np.ones(crop.shape, bool)
    known[max(0, top-y-2):bottom-y+2] = False
    if np.count_nonzero(known & (crop < 115)) < 20:
        return set()
    tile = dark_lettering._repeating_tile(np.repeat(crop[:, :, None], 3, axis=2), crop, known)
    if tile is None:
        return set()
    local = labels[y:y+crop.shape[0], x:x+crop.shape[1]]
    rows, cols = np.where(local > 0)
    ids = local[rows, cols]
    expected = tile[rows % tile.shape[0], cols % tile.shape[1], 0]
    # A white halo can lighten the underlying dots. Keep any component
    # with a darker stroke or a pixel outside the repeated pattern.
    matches = (expected < 115) & (crop[rows, cols].astype(int) >= expected.astype(int) - 6)
    unique, counts = np.unique(ids[matches], return_counts=True)
    return set(unique[(counts == stats[unique, 4]) & (stats[unique, 2:4].max(axis=1) <= 4)])


def _trailing_marks(stats, row, screen):
    """Pair detached !/? tops with baseline dots, even past the word margin."""
    _, top, right, bottom, size, _ = row
    x, y, w, h, area = stats.T
    tail = (x >= right-size*.16) & (x <= right+size*2.7) & (area >= 4)
    dots = np.flatnonzero(tail & (abs(y+h-bottom) <= size*.15) & (h <= size*.32) & (w >= size*.07)
                          & (w <= size*.40) & (area >= w*h*.42))
    stems = np.flatnonzero(tail & (abs(y-top) <= size*.16) & (h >= size*.52)
                           & (h <= size*.83) & (w <= size*.94) & (area >= w*h*.27))
    found = []
    edge = right
    for i in dots[np.argsort(x[dots])]:
        if i in screen:
            continue
        if x[i]-edge > size*.48:
            break
        # A slanted mark can have its dot slightly left of the stem.
        pair = [j for j in stems if j not in found and -.06*size <= y[i]-y[j]-h[j] <= .20*size
                and x[i]-.16*size <= x[j] <= x[i]+.35*size]
        if pair:
            stem = min(pair, key=lambda j: abs(int(x[j]-x[i])))
            found.append(stem)
            edge = max(edge, x[stem]+w[stem])
        elif size > 40 or h[i] > size*.25:
            break
        found.append(i)
        edge = max(edge, x[i]+w[i])
    return found


def detect(gray):
    _, labels, stats, _ = cv2.connectedComponentsWithStats((gray < 115).astype(np.uint8))
    lines = _lines(gray, labels, stats)
    while lines:
        first = lines.pop(0)
        left, top, right, bottom, size, group = first
        ids = list(group)
        rows = [first]
        for row in lines.copy():
            a, b, c, d, height, group = row
            if (abs(height-size) <= size*.24 and max(a, left) < min(c, right)
                    and 0 < max(b-bottom, top-d) < size*.85):
                lines.remove(row)
                rows.append(row)
                left, top, right, bottom = min(left, a), min(top, b), max(right, c), max(bottom, d)
                ids.extend(group)
        large = size > 40
        if len(ids) < 3 or len(ids) > 48 or bottom-top > 6*size:
            continue
        expected = None
        expanded = False
        if len(rows) > 1 and not large and _mixed_background(gray, left, top, right, bottom, size):
            rows = [_baseline_ends(gray, labels, stats, row) for row in rows]
            extended = [i for row in rows for i in row[-1]]
            if len(extended) > len(ids):
                expanded = True
                ids = extended
                left, top, right = min(r[0] for r in rows), min(r[1] for r in rows), max(r[2] for r in rows)
        if len(rows) == 1:
            row = _thin_ends(gray, labels, stats, first)
            if len(row[-1]) > len(ids):
                left, top, right, bottom, size, ids = row
                # Short islands between outlined strokes are not letters.
                expected = int(np.count_nonzero(stats[ids, 3] >= .8*size))
                rows = [row]
        screen = _screen_dots(gray, labels, stats, (left, top, right, bottom), size) if not large else set()
        # A narrow upright stem can be completely filled. Only include it
        # inside a line between two letters with the same baseline.
        for a, b, c, d, height, group in rows:
            for i in np.unique(labels[b:d, a:c]):
                if not i or i in ids:
                    continue
                xx, yy, ww, hh, area = stats[i]
                if (ww <= .22*height and hh*.1 <= ww and area >= .65*ww*hh
                        and abs(yy-b) <= .16*height and abs(yy+hh-d) <= .16*height
                        and 0 < xx-a and xx+ww < c
                        and any(0 <= xx-stats[j, 0]-stats[j, 2] <= .85*height for j in group)
                        and any(0 <= stats[j, 0]-xx-ww <= .85*height for j in group)
                        and any(0 <= max(xx-stats[j, 0]-stats[j, 2], stats[j, 0]-xx-ww) <= .35*height
                                for j in group)):
                    ids.append(i)
                    if expected is not None:
                        expected += 1
            if not large:
                # A leading ellipsis often lies outside the word rectangle.
                x0 = max(0, a-height*2)
                dots = []
                for i in np.unique(labels[d-height//3:d+2, x0:a]):
                    xx, yy, ww, hh, area = stats[i]
                    if (i and i not in screen and abs(yy+hh-d) <= height*.12 and 2 <= ww <= height*.3
                            and 2 <= hh <= height*.3 and area >= .5*ww*hh and xx+ww <= a):
                        dots.append(i)
                dots.sort(key=lambda i: stats[i, 0])
                if (len(dots) == 3 and a-stats[dots[-1], 0] <= .42*height
                        and np.ptp(np.diff(stats[dots, 0])) <= .15*height
                        and np.max(np.diff(stats[dots, 0])) <= .5*height):
                    ids.extend(dots)
                    left = min(left, int(stats[dots[0], 0]))
        for row in rows:
            for i in _trailing_marks(stats, row, screen):
                ids.append(i)
                right = max(right, int(stats[i, 0]+stats[i, 2]))
        short = len(ids) == 3 and not large and right-left >= 2.3*size
        if short:
            a, b, w, h, area = stats.T
            dash = np.flatnonzero((a >= right) & (a-right <= size*.32) & (abs(b-top-size*.45) < size*.2)
                                   & (w >= .3*size) & (w <= .65*size) & (h <= size*.23) & (area > 5))
            if len(dash) != 1:
                continue
            ids.append(dash[0])
            right = int(a[dash[0]]+w[dash[0]])
        if len(ids) < (4 if large or short else 5) or right-left < (2.1 if large else 2.6)*size:
            continue
        margin = 10 if large else max(7, round(size*.85))
        x, y = max(0, left-margin), max(0, top-margin)
        end, base = min(gray.shape[1], right+margin), min(gray.shape[0], bottom+margin)
        local = labels[y:base, x:end]
        # Include nearby dots, apostrophes and exclamation marks, never rays.
        for i in (() if large else np.unique(local)):
            a, b, w, h, area = stats[i]
            if expanded and not any(l-size*.2 <= a < r and t-1 <= b and b+h <= base_y+2
                                    for l, t, r, base_y, _, _ in rows):
                continue
            if (expanded and i and h >= .72*size and w <= .35*size
                    and any(l <= a and a+w <= r and abs(b+h-base_y) <= 1 for l, _, r, base_y, _, _ in rows)):
                ids.append(i)
            if (i and i not in screen and area >= 3 and w <= size*.88 and h <= size*.81
                    and left-size*.2 <= a and a+w <= right+margin-1
                    and top-size*.1 <= b and b+h <= bottom+size*.26):
                part = np.s_[b-1:b+h+1, a-1:a+w+1]
                glyph = labels[part] == i
                rim = (cv2.dilate(glyph.astype(np.uint8), _kernel(1)) > 0) & ~glyph
                if rim.any() and np.mean(gray[part][rim] > 160) >= .68:
                    ids.append(i)
        ink = np.isin(local, ids)
        if not .045 <= ink.mean() <= (.72 if large else .44):
            continue
        near = cv2.dilate(ink.astype(np.uint8), _kernel(min(6, max(3, round(.21*size))))) > 0
        other = (local > 0) & ~ink
        safe = np.zeros_like(ink, dtype=np.uint8)
        cv2.fillConvexPoly(safe, cv2.convexHull(cv2.findNonZero(ink.astype(np.uint8))), 1)
        safe = cv2.dilate(safe, _kernel(max(3, size//3)))
        # Preserve continuous ink crossing the footprint. A screen of small
        # disconnected dots may sit under the lettering or between words.
        protected = other & (stats[local, 4] > size*size*.8)
        if np.median(gray[y:base, x:end]) > 120:
            safe[protected & ~near] = 0
        safe[:2] = safe[-2:] = safe[:, :2] = safe[:, -2:] = 0
        if not safe.any():
            continue
        yy, xx = np.where(ink)
        tight = ink[yy.min():yy.max()+1, xx.min():xx.max()+1]
        image = ImageOps.expand(Image.fromarray(np.where(tight, 0, 255).astype(np.uint8)).convert("RGB"),
                                border=4, fill="white")
        yield dark_lettering.Candidate((x, y, end-x, base-y), image, near & ~other, safe*255,
                                       size, outlined=True, floating=True, display_ink=ink if large else None,
                                       expected_letters=expected, screen_ink=ink if screen else None)


def _plausible(text, minimum=5):
    key = _normalized(text)
    return (re.fullmatch(r"[a-zA-Z ,.!?'-]+", text) and len(key) >= minimum
            and len(re.findall(r"\b[A-Z]\b", text)) < 3
            and re.search("[aeiouy]", key) and len(set(key)) >= 3)


def read(candidate, assets):
    crop = candidate.ocr_image
    first = " ".join(unicodedata.normalize("NFKC", baberu.read(crop, assets)).split())
    large = candidate.display_ink is not None
    minimum = 4 if large else 5
    if not large and re.fullmatch("[a-zA-Z]{3}-", first):
        minimum = 3
    if not _plausible(first, minimum):
        return ""
    second = " ".join(unicodedata.normalize("NFKC", baberu.read(
        ImageOps.expand(crop, border=5, fill="white"), assets)).split())
    if candidate.expected_letters is not None:
        if len(_normalized(first)) != candidate.expected_letters or first.casefold() != second.casefold():
            return ""
        return first
    if large:
        # All large capitals were segmented individually. Do not typeset
        # a partial word or remove punctuation omitted from the reading.
        count = cv2.connectedComponents(candidate.display_ink.astype(np.uint8))[0]-1
        if (count != len(_normalized(first))+2*len(re.findall("[?!]", first))
                or first.casefold() != second.casefold()):
            return ""
        return first
    if _normalized(first) == _normalized(second) and (minimum != 3 or first == second):
        if first.replace(" ", "") == second.replace(" ", "") and first != second:
            wider = baberu.read(ImageOps.expand(crop, border=9, fill="white"), assets)
            if " ".join(unicodedata.normalize("NFKC", wider).split()) == second:
                return second
        return first
    if _plausible(second, minimum) and minimum != 3:
        wider = baberu.read(ImageOps.expand(crop, border=9, fill="white"), assets)
        if _normalized(first) == _normalized(wider):
            return first
        if _normalized(second) == _normalized(wider):
            return second
    return ""
