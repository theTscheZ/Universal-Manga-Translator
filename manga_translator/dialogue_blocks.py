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


def lobe_pair(gray, region):
    """Separate a short reply beside a paragraph using the balloon's waist."""
    x, y, w, h = region.box
    if region.detected_text or not (48 <= h < w <= 320):
        return None
    valid = region.mask > 0
    ink = (region.crop(gray) < 155) & valid
    cols = np.flatnonzero(ink.any(axis=0))
    if len(cols) < 18 or np.max(np.diff(cols)) < 6:
        return None
    split = int(np.argmax(np.diff(cols)))
    left, right = cols[split:split+2]
    distance = cv2.distanceTransform(np.pad(valid.astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    radius = distance.max(axis=0)
    seam = int(left+1+np.argmin(radius[left+1:right]))
    narrow = min(radius[:seam].max(), radius[seam:].max())
    if narrow < 12 or not 0 < radius[seam] <= .8*narrow:
        return None
    parts = []
    counts = []
    for start, end in ((0, seam), (seam, w)):
        side = ink[:, start:end]
        l, t, u, v = cv2.boundingRect(side.astype(np.uint8))
        rows = np.flatnonzero(side.any(axis=1))
        bands = np.split(rows, np.flatnonzero(np.diff(rows) > 2)+1)
        size = int(np.median([len(b) for b in bands]))
        if (not 6 <= size <= 30 or not 1 <= len(bands) <= 4 or u < 2*size
                or any(not .65*size <= len(b) <= 1.4*size for b in bands)
                or right-left-1 < .8*size):
            return None
        # Both texts must be centered on distinct maxima of the interior,
        # rather than two words spaced apart within a single balloon.
        center = l + u/2
        if abs(center-np.argmax(radius[start:end])) > size:
            return None
        pad = max(9, size) if len(bands) == 1 else max(5, size//2)
        a, b = max(0, l-pad), max(0, t-pad)
        r, s = min(end-start, l+u+pad), min(h, t+v+pad)
        parts.append(((x+start+a, y+b, r-a, s-b), side[b:s, a:r]))
        counts.append(len(bands))
    if min(counts) == 1 and max(counts) >= 2:
        return parts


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


def staggered_pair(gray, region):
    """Find a step between two paragraphs whose adjacent lines overlap in height."""
    x, y, w, h = region.box
    if region.detected_text or min(w, h) < 48 or max(w, h) > 360:
        return None
    ink = (region.crop(gray) < 155) & (region.mask > 0)
    _, tags, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
    _, top, width, height, area = stats.T
    ids = np.flatnonzero((height >= 6) & (height <= 40) & (area >= height) & (width <= 6*height))
    if not 8 <= len(ids) <= 160:
        return None
    size = int(np.median(height[ids]))
    ids = ids[(height[ids] >= .7*size) & (height[ids] <= 1.4*size)]
    ids = ids[np.argsort(top[ids])]
    groups = np.split(ids, np.flatnonzero(np.diff(top[ids]) > .4*size)+1)
    if len(groups) < 4:
        return None
    rows = []
    for group in groups:
        l, t = stats[group, :2].min(axis=0)
        r, b = (stats[group, :2]+stats[group, 2:4]).max(axis=0)
        rows.append((int(l), int(t), int(r-l), int(b-t)))
    for i in range(2, len(rows)-1):
        a, b, u, v = rows[i-1]
        c, d, p, q = rows[i]
        if not (-.35*size <= d-b-v <= .35*size and max(c-a-u, a-c-p) >= .5*size):
            continue
        # A normal word space cannot separate two complete blocks with
        # distinct horizontal centers and a common pitch on either side.
        parts = []
        assigned = np.zeros_like(ink)
        for section, components in ((rows[:i], groups[:i]), (rows[i:], groups[i:])):
            centers = [l+rw/2 for l, _, rw, _ in section]
            gaps = np.diff([t for _, t, _, _ in section])
            if np.ptp(centers) > 1.5*size or min(gaps) < size or max(gaps) > 2.4*size:
                break
            left = max(0, min(r[0] for r in section)-3)
            right = min(w, max(r[0]+r[2] for r in section)+3)
            start = max(0, section[0][1]-3)
            end = min(h, section[-1][1]+section[-1][3]+3)
            # Use whole connected components. Cutting across the bounding
            # rectangle would pick up the first strokes of the other line.
            scope = tags[start:end, left:right]
            small = (height[scope] < .7*size) & (area[scope] > 1)
            part = np.isin(scope, np.concatenate(components)) | small
            if np.any(assigned[start:end, left:right] & part):
                # Even a punctuation mark must belong to only one reading.
                break
            assigned[start:end, left:right] |= part
            parts.append(((x+left, y+start, right-left, end-start), part))
        if len(parts) == 2 and not np.any(ink & ~assigned & (area[tags] >= size)):
            return parts
    return None


def _outside_contour(crop, tags, ids, core, size):
    """Prove that omitted flecks belong to a long stroke outside the text."""
    _, raw, stats, _ = cv2.connectedComponentsWithStats((crop < 155).astype(np.uint8))
    components = np.unique(raw[np.isin(tags, ids)])
    if not len(components) or 0 in components:
        return False
    for label in components:
        x, y, w, h, area = stats[label]
        if min(x, y, crop.shape[1]-x-w, crop.shape[0]-y-h) > 0 or max(w, h) < 4*size:
            return False
        stroke = raw == label
        if np.any(stroke & core) or np.count_nonzero(stroke & (tags > 0)) > .1*area:
            return False
    return True


def _between_walls(ink, tags, stats):
    """Keep only the interior between two thin, full-height lateral contours."""
    h, w = ink.shape
    walls = np.flatnonzero(stats[1:, 3] == h)+1
    if len(walls) != 2:
        return ink
    left, right = sorted(walls, key=lambda i: stats[i, 0])
    if stats[left, 0]+stats[left, 2] > .12*w or stats[right, 0] < .88*w:
        return ink
    # Exterior hatching can touch a wall. Check the inward edge for
    # protruding strokes that could belong to letters instead.
    for stroke in (tags[:, ::-1] == left, tags == right):
        edge = stroke.argmax(axis=1)
        if np.ptp(edge) > .06*w or np.abs(np.diff(edge)).max() > 1:
            return ink
    _, parts = cv2.connectedComponents(((tags != left) & (tags != right)).astype(np.uint8),
                                       connectivity=4)
    return ink & (parts == parts[h//2, w//2])


def candidates(gray, region):
    """Propose two boxes with disjoint ink for mask validation."""
    x, y, w, h = region.box
    if min(w, h) < 48 or max(w, h) > 720:
        return
    if pair := staggered_pair(gray, region):
        yield False, pair
    ink = (region.crop(gray) < 155) & (region.mask > 0)
    if not .008 < ink.mean() < .32:
        return
    _, tags, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
    if region.detected_text:
        interior = _between_walls(ink, tags, stats)
        if interior is not ink:
            ink = interior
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
            u, v, bw, bh = cv2.boundingRect(core.astype(np.uint8))
            significant = omitted[(height[omitted] >= .6*size) & (area[omitted] >= size)]
            if len(significant):
                # Broken diagonal contours can leave a few one-pixel
                # traces far beyond a paragraph. Never include these in
                # the child masks, or discard a nearby or solid stroke.
                if region.detected_text or bh < 3*size or len(significant) > 3:
                    break
                top_y = stats[significant, 1]
                gap = np.maximum(top_y-v-bh, v-top_y-height[significant])
                left_x = stats[significant, 0]
                distance = np.maximum(gap, np.maximum(left_x-u-bw, u-left_x-width[significant]))
                if np.any(distance < size) or np.any(width[significant] < 2):
                    break
                if columns or np.any(gap < 2*size):
                    if not _outside_contour(region.crop(gray), tags, significant, core, size):
                        break
                else:
                    traces = np.isin(tags, significant).astype(np.uint8)
                    if cv2.erode(traces, np.ones((2, 2), np.uint8)).any():
                        break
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
