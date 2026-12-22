"""Find separated English paragraphs inside one proposal, without cutting glyphs."""

import cv2
import numpy as np


def joined_interiors(gray, region):
    """Find separate text-bearing interiors in one small light contour."""
    _, _, width, height = region.box
    if region.detected_text or min(width, height) < 42 or max(width, height) > 300:
        return False
    inside = region.mask > 0
    crop = region.crop(gray)
    if not inside.any() or np.mean(crop[inside] > 225) < .75:
        return False
    distance = cv2.distanceTransform(np.pad(inside.astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    cores = (distance >= .5 * distance.max()).astype(np.uint8)
    _, tags, stats, _ = cv2.connectedComponentsWithStats(cores)
    areas = stats[1:, cv2.CC_STAT_AREA]
    ink = np.bincount(tags[crop < 155], minlength=len(stats))[1:]
    return np.count_nonzero((areas >= .05 * inside.sum()) & (ink >= .05 * areas)) >= 2


def _seams(mask, size):
    # Prefer paragraphs above one another. A column gap can be narrower
    # than a space if two adjacent balloons have different baselines.
    for columns in (False, True):
        used = np.flatnonzero(mask.any(axis=0 if columns else 1))
        seams = []
        for i in np.flatnonzero(np.diff(used)-1 >= size*(.32 if columns else 1.5)):
            gap = int(used[i+1]-used[i]-1)
            seam = int(used[i]+1+gap//2)
            sides = np.split(mask, [seam], axis=1 if columns else 0)
            bounds = [cv2.boundingRect(side.astype(np.uint8)) for side in sides]
            (x, y, w, h), (a, b, c, d) = bounds
            if min(w, c) < 2.4*size or min(h, d) < .7*size:
                continue
            if columns:
                # A short reply can sit diagonally below a longer paragraph.
                # Require whitespace on both axes before accepting one row.
                diagonal = (gap >= 1.25*size and max(h, d) >= 2.2*size
                            and max(b-y-h, y-b-d) >= .5*size)
                if not diagonal and (min(h, d) < 2.2*size or abs(y-b)+abs(y+h-b-d) < size):
                    continue
            elif gap < 4*size and abs(2*x+w-2*a-c) < 3*size:
                continue
            seams.append((gap, seam))
        if seams:
            yield columns, max(seams)[1]


def candidates(gray, region):
    """Propose two disjoint boxes and their visible ink for mask validation."""
    x, y, w, h = region.box
    if min(w, h) < 48 or max(w, h) > 720:
        return
    ink = (region.crop(gray) < 155) & (region.mask > 0)
    if not .008 < ink.mean() < .32:
        return
    _, tags, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
    _, _, width, height, area = stats.T
    ids = np.flatnonzero((height >= 6) & (height <= 40) & (width <= height*4)
                         & (area >= height*1.35) & (area <= width*height*.95))
    if not 6 <= len(ids) <= 240:
        return
    sparse = len(ids) < 8
    size = int(np.median(height[ids]))
    # A row may consist of a fused word and a single remaining character.
    # Estimate the scale from ordinary components before admitting wide ones.
    ids = np.flatnonzero((height >= max(5, size*.65)) & (height <= size*1.5)
                         & (width <= height*6) & (area >= height*1.35)
                         & (area <= width*height*.95))
    if len(ids) > 240:
        return
    # Isolated dots and fragments of the surrounding contour cannot start
    # their own paragraph. Reattach punctuation after finding the split.
    ids = [i for i in ids if np.count_nonzero(abs(stats[ids, 1]-stats[i, 1]) < size*.4) >= 2]
    if not ids:
        return
    letters = np.isin(tags, ids)
    for columns, seam in _seams(letters, size):
        if sparse:
            # Two short replies can contain very few connected components.
            # Require a full paragraph break inside a real balloon.
            rows = np.flatnonzero(letters.any(axis=1))
            if columns or region.detected_text or np.max(np.diff(rows)) < 4*size:
                continue
        side = (np.arange(w)[None, :] if columns else np.arange(h)[:, None]) < seam
        parts = []
        for scope in (side, ~side):
            block = letters & scope
            near = cv2.dilate(block.astype(np.uint8), np.ones((size+1, 2*size+1), np.uint8))
            labels = np.unique(tags[(near > 0) & ink & scope])
            keep = labels[(height[labels] <= size*1.55) & ((width[labels] <= size*4) | np.isin(labels, ids))]
            core = np.isin(tags, keep)
            if np.any(core & ~scope):
                break
            # Do not silently drop a standalone final word or line that
            # failed the row grouping above.
            omitted = np.unique(tags[ink & scope & ~core])
            if np.any((height[omitted] >= .6*size) & (area[omitted] >= size)):
                break
            u, v, bw, bh = cv2.boundingRect(core.astype(np.uint8))
            pad = max(size, bh) if bh < size*1.6 else max(4, round(.4*size))
            left, top = max(0, u-pad), max(0, v-pad)
            end, base = min(w, u+bw+pad), min(h, v+bh+pad)
            if columns:
                if parts:
                    left = max(left, seam)
                else:
                    end = min(end, seam)
            elif parts:
                top = max(top, seam)
            else:
                base = min(base, seam)
            parts.append(((x+left, y+top, end-left, base-top), core[top:base, left:end]))
        if len(parts) == 2:
            yield columns, parts
