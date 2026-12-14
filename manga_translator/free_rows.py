"""Find aligned Latin lettering with a light outline on variable backgrounds."""

import re

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import baberu, dark_lettering
from .outlined_text import _kernel, _normalized


def _lines(gray, labels, stats):
    x, y, w, h, area = stats.T
    valid = ((h >= 10) & (h <= 110) & (w >= .20*h) & (w <= 2.45*h)
             & (area >= .14*w*h) & (area <= .90*w*h)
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


def detect(gray):
    _, labels, stats, _ = cv2.connectedComponentsWithStats((gray < 115).astype(np.uint8))
    lines = _lines(gray, labels, stats)
    while lines:
        left, top, right, bottom, size, ids = lines.pop(0)
        for row in lines.copy():
            a, b, c, d, height, group = row
            if (abs(height-size) <= size*.24 and max(a, left) < min(c, right)
                    and 0 < max(b-bottom, top-d) < size*.85):
                lines.remove(row)
                left, top, right, bottom = min(left, a), min(top, b), max(right, c), max(bottom, d)
                ids.extend(group)
        if not 5 <= len(ids) <= 48 or right-left < 2.6*size or bottom-top > 6*size:
            continue
        margin = max(7, round(size*.85))
        x, y = max(0, left-margin), max(0, top-margin)
        end, base = min(gray.shape[1], right+margin), min(gray.shape[0], bottom+margin)
        local = labels[y:base, x:end]
        # Include nearby dots, apostrophes and exclamation marks, never rays.
        for i in np.unique(local):
            a, b, w, h, area = stats[i]
            if (i and area >= 3 and w <= size*.88 and h <= size*.81
                    and left-size*.2 <= a and a+w <= right+margin-1
                    and top-size*.1 <= b and b+h <= bottom+size*.26):
                part = np.s_[b-1:b+h+1, a-1:a+w+1]
                glyph = labels[part] == i
                rim = (cv2.dilate(glyph.astype(np.uint8), _kernel(1)) > 0) & ~glyph
                if rim.any() and np.mean(gray[part][rim] > 160) >= .68:
                    ids.append(i)
        ink = np.isin(local, ids)
        if not .045 <= ink.mean() <= .44:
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
                                       size, outlined=True, floating=True)


def _plausible(text):
    key = _normalized(text)
    return (re.fullmatch(r"[a-zA-Z ,.!?'-]+", text) and len(key) >= 5
            and len(re.findall(r"\b[A-Z]\b", text)) < 3
            and re.search("[aeiouy]", key) and len(set(key)) >= 3)


def read(candidate, assets):
    crop = candidate.ocr_image
    first = " ".join(baberu.read(crop, assets).split())
    if not _plausible(first):
        return ""
    second = " ".join(baberu.read(ImageOps.expand(crop, border=5, fill="white"), assets).split())
    if _normalized(first) == _normalized(second):
        return first
    if _plausible(second):
        wider = baberu.read(ImageOps.expand(crop, border=9, fill="white"), assets)
        if _normalized(second) == _normalized(wider):
            return second
    return ""
