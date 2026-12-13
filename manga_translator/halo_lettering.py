"""Find dark italic text whose narrow pale halo separates it from artwork."""

import cv2
import numpy as np


def _bounds(stats, groups):
    x, y = min(stats[i, 0] for i in groups), min(stats[i, 1] for i in groups)
    r = max(stats[i, 0] + stats[i, 2] for i in groups)
    b = max(stats[i, 1] + stats[i, 3] for i in groups)
    return x, y, r, b


def detect(gray):
    """Return separated source ink, nearby art, height and tilt or no candidate."""
    h, w = gray.shape
    if min(w, h) < 38 or max(w, h) > 370:
        return None
    _, labs, stats, centers = cv2.connectedComponentsWithStats((gray < 108).astype(np.uint8), connectivity=8)
    glyphs = []
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    for label, (x, y, ww, hh, area) in enumerate(stats[1:], 1):
        if not (6 <= hh <= min(28, h*.23) and 2 <= ww <= 1.65*hh
                and area >= hh and .24 <= area / (ww*hh) <= .74
                and x >= 2 and y >= 2 and x + ww < w-2 and y + hh < h-2):
            continue
        chunk = np.s_[y-2:y+hh+2, x-2:x+ww+2]
        glyph = labs[chunk] == label
        ring = (cv2.dilate(glyph.astype(np.uint8), kernel) > 0) & ~glyph
        coverage = float(np.mean(gray[chunk][ring] >= 207))
        if coverage >= .53:
            glyphs.append((label, coverage))
    if not 16 <= len(glyphs) <= 150:
        return None

    best = None
    for slope in (*np.arange(-.50, -.12, .02), *np.arange(.14, .51, .02)):
        ordered = sorted(((centers[label][1] - slope * centers[label][0], label, light)
                          for label, light in glyphs))
        rows = []
        for pos, index, light in ordered:
            height = stats[index, 3]
            if rows and abs(rows[-1][0] - pos) <= max(1.65, rows[-1][1] * .33):
                row = rows[-1]
                row[2].append((pos, index, light))
                row[0] = float(np.median([value[0] for value in row[2]]))
                row[1] = float(np.median([stats[value[1], 3] for value in row[2]]))
            else:
                rows.append([pos, height, [(pos, index, light)]])
        lines = []
        for pos, size, row in rows:
            kept = [v for v in row if .7*size <= stats[v[1], 3] <= 1.45*size]
            runs = []
            for item in sorted(kept, key=lambda a: stats[a[1], 0]):
                x = stats[item[1], 0]
                if runs and x <= sum(stats[runs[-1][-1][1], [0, 2]]) + 1.6*size:
                    runs[-1].append(item)
                else:
                    runs.append([item])
            for run in runs:
                if len(run) < 4 or np.median([g[2] for g in run]) < .63:
                    continue
                bounds = _bounds(stats, [g[1] for g in run])
                lines.append((pos, size, bounds, run))
        chains = []
        for line in lines:
            pos, size, (x, _, r, _), _ = line
            valid = []
            for old in chains:
                op, os, (ox, _, orbit, _), _ = old[-1]
                if (.74*os <= size <= 1.35*os and .92*os <= pos-op <= 1.90*os
                        and min(r, orbit) - max(x, ox) >= .53 * min(r-x, orbit-ox)):
                    valid.append(old)
            chains.append(max(valid, key=lambda ch: sum(len(v[3]) for v in ch), default=[]) + [line])
        for chain in chains:
            components = sum(len(v[3]) for v in chain)
            if len(chain) < 3 or components < 18:
                continue
            scatter = sum(abs(v[0] - row[0]) for row in chain for v in row[3])
            score = components - .13 * scatter
            if best is None or score > best[0]:
                best = (score, chain, float(slope))
    if best is None:
        return None
    _, chain, slope = best
    size = int(round(np.median([row[1] for row in chain])))
    picked = {value[1] for row in chain for value in row[3]}
    for i, (x, y, ww, hh, area) in enumerate(stats[1:], 1):
        if (i in picked or not (1 <= ww <= .65*size and 1 <= hh <= .65*size and 2 <= area <= 1.4*size)
                or x < 2 or y < 2 or x+ww >= w-2 or y+hh >= h-2):
            continue
        cx, cy = centers[i]
        for pos, _, (left, _, right, _), _ in chain:
            if right-.35*size <= cx <= right+size*2 and -.15*size <= cy-slope*cx-pos <= size*.82:
                local = gray[max(y-1, 0):y+hh+1, max(x-1, 0):x+ww+1]
                if np.mean(local > 207) >= .50:
                    picked.add(i)
    ink = np.isin(labs, list(picked))
    other = (labs != 0) & ~ink
    if np.count_nonzero(ink) < 115 or float(np.mean(ink)) > .27:
        return None
    return ink, other, size, slope
