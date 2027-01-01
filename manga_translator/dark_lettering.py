"""Protect separated background marks around dark open lettering."""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import halo_lettering, render
from .outlined_text import _kernel, read as read_mask


@dataclass
class Candidate:
    box: tuple[int, int, int, int]
    ocr_image: Image.Image
    erase: np.ndarray
    safe: np.ndarray
    glyph_height: int
    light_halo: bool = False
    outlined: bool = False
    floating: bool = False
    display_ink: np.ndarray | None = None
    expected_letters: int | None = None
    screen_ink: np.ndarray | None = None
    screen_tile: np.ndarray | None = None
    screen_periods: tuple[int, int] | None = None


def read(candidate, assets):
    if not candidate.outlined:
        return read_mask(candidate, assets)
    # Long paragraphs shrink too far in Baberu's fixed-size input. Keep
    # every line, requiring both views of each smaller group to agree.
    ink = np.asarray(candidate.ocr_image.convert("L")) < 128
    active = np.flatnonzero(ink.any(axis=1))
    bands = np.split(active, np.flatnonzero(np.diff(active) > 2) + 1)
    if len(bands) < 5:
        return read_mask(candidate, assets)
    parts = []
    for group in np.array_split(np.arange(len(bands)), (len(bands) + 3) // 4):
        top, bottom = bands[group[0]][0], bands[group[-1]][-1] + 1
        x = np.where(ink[top:bottom])[1]
        crop = candidate.ocr_image.crop((x.min(), top, x.max()+1, bottom))
        sub = Candidate(candidate.box, ImageOps.expand(crop, border=3, fill="white"),
                        candidate.erase, candidate.safe, candidate.glyph_height)
        if not (text := read_mask(sub, assets)):
            return ""
        parts.append(text)
    return " ".join(parts)


def _tilted_outline(gray, box):
    """Deskew a connected white outline on solid black, only for reading."""
    h, w = gray.shape
    if not (w >= h and np.mean(gray < 35) > .58):
        return None
    _, labels, stats, _ = cv2.connectedComponentsWithStats((gray > 115).astype(np.uint8))
    if len(stats) < 2:
        return None
    largest = 1 + np.argmax(stats[1:, 4])
    x, y, a, b, area = stats[largest]
    if min(x, y, w-x-a, h-y-b) < 2 or area < .12*w*h or a < .7*w:
        return None
    body = labels == largest
    points = cv2.findNonZero(body.astype(np.uint8))
    _, _, angle = cv2.minAreaRect(points)
    angle = round(((angle+45) % 90 - 45)/5)*5
    if not 10 <= abs(angle) <= 35:
        return None
    hull = np.zeros_like(gray)
    cv2.fillConvexPoly(hull, cv2.convexHull(points), 1)
    other = (gray > 115) & ~body & (hull == 0)
    if np.mean(other) > .012:
        return None
    rotated = Image.fromarray(gray).rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    bounds = cv2.boundingRect((np.asarray(rotated) > 115).astype(np.uint8))
    l, t, width, height = bounds
    crop = rotated.crop((l, t, l+width, t+height)).convert("RGB")
    image = ImageOps.expand(crop, border=3, fill="white")
    erase = (cv2.dilate(hull, _kernel(1)) > 0) & ~other
    safe = cv2.dilate(hull, _kernel(4))*255
    safe[cv2.dilate(other.astype(np.uint8), _kernel(2)) > 0] = 0
    return Candidate(box, image, erase, safe, max(9, h//5), outlined=True)


def outlined_candidate(rgb, box):
    """Find horizontal rows of dark letter cores enclosed by a white stroke.

    Looking for connected white components alone merges the outline into
    hair or the face. Work from the dark counters and measure their rims.
    """
    x, y, w, h = box
    source = rgb[y:y+h, x:x+w]
    if not (38 <= h <= 240 and 45 <= w <= 380 and source.shape[:2] == (h, w)):
        return None
    gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
    if np.mean(gray < 170) < .32 or np.mean(np.ptp(source, axis=2) > 24) > .08:
        return None
    if tilted := _tilted_outline(gray, box):
        return tilted
    _, labels, stats, _ = cv2.connectedComponentsWithStats((gray < 115).astype(np.uint8))
    letters = []
    for i, (a, b, width, height, area) in enumerate(stats[1:], 1):
        if (min(a, b, w-a-width, h-b-height) < 2 or not (7 <= height <= min(42, h*.39))
                or not (2 <= width <= 2.6*height) or area < height):
            continue
        part = np.s_[b-2:b+height+2, a-2:a+width+2]
        glyph = labels[part] == i
        rim = (cv2.dilate(glyph.astype(np.uint8), _kernel(2)) > 0) & ~glyph
        if np.mean(gray[part][rim] > 180) >= .49:
            letters.append(i)
    if not 8 <= len(letters) <= 100:
        return None
    size = int(np.median(stats[letters, 3]))
    rows = []
    for i in sorted(letters, key=lambda j: sum(stats[j, [1, 3]])):
        _, b, _, height, _ = stats[i]
        if not .65*size <= height <= 1.45*size:
            continue
        if not rows or b+height - rows[-1][0] > .36*size:
            rows.append((b+height, []))
        rows[-1][1].append(i)
    if (len(rows) < 2 or min(len(ids) for _, ids in rows) < 3 or
            any(not .95*size <= b-a <= 2.1*size for (a, _), (b, _) in zip(rows, rows[1:]))):
        return None
    picked = []
    for baseline, ids in rows:
        left = min(stats[ids, 0])
        right = max(stats[ids, 0] + stats[ids, 2])
        for i, (a, b, width, height, area) in enumerate(stats[1:], 1):
            if (left <= a <= right+size and width <= size*.6 and height <= size*.65
                    and area >= 2 and abs(b+height-baseline) <= size*.35
                    and np.mean(gray[b-1:b+height+1, a-1:a+width+1] > 175) > .25
                    and np.mean(gray[b-1:b+height+1, a-1:a+width+1] > 225) > .23):
                ids.append(i)
        picked.extend(ids)
    ink = np.isin(labels, picked)
    if not .04 < ink.mean() < .36:
        return None
    # Keep the new lettering in the original text footprint, away from
    # nearby illustrations. Remove only the letter and its narrow light rim.
    radius = max(3, round(size*.27))
    near = cv2.dilate(ink.astype(np.uint8), _kernel(radius)) > 0
    erase = ink | (near & (gray >= 115))
    if np.median(gray) < 30:
        # Include the soft outer white fringe on black paper.
        erase |= near & (gray > 30)
    area = np.zeros_like(gray)
    cv2.fillConvexPoly(area, cv2.convexHull(cv2.findNonZero(ink.astype(np.uint8))), 255)
    safe = cv2.dilate(area, _kernel(max(3, size//3)))
    # Avoid spans bridging a separate, strong mark between two rows.
    if np.median(gray) < 30:
        safe[(gray > 180) & ~near] = 0
    safe[:3] = safe[-3:] = safe[:, :3] = safe[:, -3:] = 0
    image = Image.fromarray(np.where(ink, 0, 255).astype(np.uint8)).convert("RGB")
    return Candidate(box, image, erase, safe, size, outlined=True)


def caption_candidate(rgb, box):
    """Reconstruct a complete outlined caption on plain or repeating midtones."""
    x, y, w, h = box
    if min(x, y, rgb.shape[1]-x-w, rgb.shape[0]-y-h) < 1:
        return None
    candidate = outlined_candidate(rgb, box)
    if candidate is None or candidate.display_ink is not None:
        return None
    source = rgb[y:y+h, x:x+w]
    paper = source[~candidate.erase]
    if len(paper) < .25*w*h or not 120 <= np.median(paper) <= 200:
        return None
    ink = np.asarray(candidate.ocr_image.convert("L")) < 128
    if ink.shape != (h, w) or np.any((source.max(axis=2) < 110) & ~ink):
        return None
    if np.max(np.ptp(paper, axis=0)) > 12:
        gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
        tile = _repeating_tile(source, gray, ~candidate.erase)
        if tile is None:
            return None
        # A mostly periodic crop can still contain a thin drawn line.
        # Check every visible cell before allowing a replacement.
        y, x = np.indices(gray.shape)
        background = tile[y % tile.shape[0], x % tile.shape[1]]
        delta = source.astype(np.int16) - background
        if np.any(np.abs(delta[~candidate.erase]) > 6):
            return None
        # Beyond the antialiased letter edge a white rim can only brighten paper.
        edge = cv2.dilate(ink.astype(np.uint8), _kernel(2)) > 0
        if np.any(delta[~edge] < -6):
            return None
        candidate.screen_tile = tile
    candidate.screen_ink = ink
    return candidate


def candidate_from_box(rgb, box):
    if candidate := _plain_candidate(rgb, box):
        return candidate
    x, y, w, h = map(int, box)
    if x < 0 or y < 0 or x + w > rgb.shape[1] or y + h > rgb.shape[0] or min(w, h) < 38:
        return None
    local = rgb[y:y+h, x:x+w]
    if np.mean(np.ptp(local, axis=2) > 24) > .12:
        return None
    gray = cv2.cvtColor(local, cv2.COLOR_RGB2GRAY)
    if (result := halo_lettering.detect(gray)) is None:
        return None
    ink, other, size, _ = result
    border = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), dtype=np.uint8)) > 0
    erase = ink | (border & (gray < 234) & ~other)
    # Allow letters over original white knockout, but never over a dark
    # component from the drawing. The halo itself remains in the source.
    area = np.zeros_like(gray)
    points = cv2.findNonZero(cv2.dilate(ink.astype(np.uint8), _kernel(max(3, size//2))))
    cv2.fillConvexPoly(area, cv2.convexHull(points), 255)
    safe = (area > 0) & ~(cv2.dilate(other.astype(np.uint8), _kernel(1)) > 0)
    safe[:2] = safe[-2:] = safe[:, :2] = safe[:, -2:] = False
    ocr = Image.fromarray(np.where(ink, 0, 255).astype(np.uint8)).convert("RGB")
    return Candidate((x, y, w, h), ocr, erase, safe.astype(np.uint8) * 255, size, True)


def _plain_candidate(rgb, box):
    """Validate a detector proposal locally, dropping rays and unaligned components."""
    x, y, w, h = map(int, box)
    if x < 0 or y < 0 or min(w, h) < 24 or x + w > rgb.shape[1] or y + h > rgb.shape[0]:
        return None
    gray = cv2.cvtColor(rgb[y:y+h, x:x+w], cv2.COLOR_RGB2GRAY)
    if np.mean(gray >= 224) < .63:
        return None
    if np.mean(np.ptp(rgb[y:y+h, x:x+w], axis=2) > 24) > .12:
        return None

    _, labels, stats, centers = cv2.connectedComponentsWithStats((gray < 118).astype(np.uint8), connectivity=8)
    letters = []
    for index, (left, top, width, height, area) in enumerate(stats[1:], 1):
        cx, cy = centers[index]
        if (height >= 6 and height <= min(44, max(10, h * .30)) and 2 <= width <= height * 2.45
                and area >= height and .30 <= area / (width * height) <= .74
                and left >= 1 and top > 1 and left + width < w-1 and top + height < h-1):
            letters.append((index, left, top, width, height, cx, cy))
    if not 9 <= len(letters) <= 460:
        return None
    rows = []
    for letter in sorted(letters, key=lambda a: a[6]):
        _, left, top, width, height, cx, cy = letter
        if rows and abs(rows[-1][0] - cy) <= max(1.7, min(height, rows[-1][1]) * .29):
            row = rows[-1]
            row[2].append(letter)
            row[0] = float(np.median([item[6] for item in row[2]]))
        else:
            rows.append([cy, height, [letter]])
    lines = []
    for cy, _, row in rows:
        height = float(np.median([item[4] for item in row]))
        comparable = [item for item in row if .75 * height <= item[4] <= 1.33 * height]
        runs = []
        for glyph in sorted(comparable, key=lambda item: item[1]):
            if runs and glyph[1] <= runs[-1][-1][1] + runs[-1][-1][3] + 1.25 * height:
                runs[-1].append(glyph)
            else:
                runs.append([glyph])
        for run in runs:
            if len(run) >= 3:
                lines.append((cy, height, run[0][1], max(g[1] + g[3] for g in run), run))

    # Require regular mutually aligned lines of one size; a model box by itself
    # is not enough to paint pixels on the page.
    chains = []
    for line in lines:
        cy, height, left, right, run = line
        best = None
        for chain in chains:
            py, ph, pl, pr, _ = chain[-1]
            overlap = min(pr, right) - max(pl, left)
            if (.78 * ph <= height <= 1.28 * ph and .90 * ph <= cy-py <= 1.96 * ph
                    and overlap >= .48 * min(right-left, pr-pl)):
                if best is None or sum(len(row[-1]) for row in chain) > sum(len(row[-1]) for row in best):
                    best = chain
        chains.append((best or []) + [line])
    chain = max(chains, key=lambda rows: sum(len(row[-1]) for row in rows), default=[])
    glyph_count = sum(len(row[-1]) for row in chain)
    if len(chain) < 2:
        return None
    size = int(round(np.median([row[1] for row in chain])))
    compact = (len(chain) == 2 and h <= 4.5 * size and glyph_count >= 12
               and min(len(row[-1]) for row in chain) >= 3
               and max(len(row[-1]) for row in chain) >= 7
               and np.mean(gray >= 224) >= .73
               and all(abs(h / 2 - row[0]) <= 1.65 * size for row in chain))
    if not compact and (len(chain) < 3 or glyph_count < 14):
        return None
    chosen = [glyph for row in chain for glyph in row[-1]]
    picked = {row[0] for row in chosen}

    # Keep punctuation adjacent to the text, but not long thin marks or art.
    for index, (left, top, width, height, area) in enumerate(stats[1:], 1):
        if not (1 <= width <= size * .65 and 1 <= height <= size and 1 <= area <= size * 2):
            continue
        cx, cy = centers[index]
        for _, _, lo, hi, glyphs in chain:
            baseline = float(np.median([glyph[2] + glyph[4] for glyph in glyphs]))
            small = height <= size * .75 and area >= 2
            if small and lo <= cx <= hi + .7 * size and -.45 * size <= cy - baseline <= .32 * size:
                picked.add(index)
                break
            # The ellipsis and exclamation stems in compact comic dialogue
            # can be spaced apart from the last word. A crop-edge mark is art.
            interior = left > 1 and top > 1 and left + width < w - 1 and top + height < h - 1
            if (compact and interior and hi - .65 * size <= cx <= hi + 2.5 * size
                    and -.8 * size <= cy - baseline <= .35 * size):
                picked.add(index)
                break
    ink = np.isin(labels, list(picked))
    other = (labels != 0) & ~ink
    antialias = np.ones((3, 3), dtype=np.uint8) if compact else _kernel(1)
    fringe = (cv2.dilate(ink.astype(np.uint8), antialias) > 0) & (gray < 235) & ~other
    fringe[0] = fringe[-1] = fringe[:, 0] = fringe[:, -1] = False
    erase = ink | fringe
    # An unlabeled soft antialias pixel can be included next to a selected
    # letter, but an independent mark is never erased.
    if np.mean(erase) > .30 or not ink.any():
        return None
    safe = cv2.dilate(other.astype(np.uint8), _kernel(1)) == 0
    safe[:2] = safe[-2:] = safe[:, :2] = safe[:, -2:] = False
    ocr = Image.fromarray(np.where(ink, 0, 255).astype(np.uint8)).convert("RGB")
    return Candidate((x, y, w, h), ocr, erase, safe.astype(np.uint8) * 255, size)


def _screen_period(values, known, *, minimum=.72):
    """Look for repeated high frequencies, ignoring the underlying gradient."""
    best, period = minimum, None
    for step in range(2, min(len(values)//3, 13)+1):
        pairs = known[step:] & known[:-step]
        if pairs.sum() < 100:
            continue
        a, b = values[step:][pairs], values[:-step][pairs]
        score = 2*np.sum(a*b)/max(1., np.sum(a*a+b*b))
        if score > best:
            best, period = score, step
    return period


def screened_caption(rgb, box):
    """Locate mixed-case text with a white stroke over a regular halftone."""
    x, y, w, h = box
    if not (45 <= w <= 350 and 36 <= h <= 180):
        return None
    source = rgb[y:y+h, x:x+w]
    if source.shape[:2] != (h, w) or np.any(np.ptp(source, axis=2) > 24):
        return None
    gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
    if not .12 < np.mean(gray > 235) < .68 or np.mean(gray < 50) > .21:
        return None
    _, tags, stats, _ = cv2.connectedComponentsWithStats((gray < 125).astype(np.uint8))
    ids = []
    for i, (a, b, cw, ch, area) in enumerate(stats[1:], 1):
        if (min(a, b, w-a-cw, h-b-ch) < 2 or area < 2 or ch > 32 or cw > 3*ch):
            continue
        part = np.s_[b-2:b+ch+2, a-2:a+cw+2]
        core = tags[part] == i
        ring = (cv2.dilate(core.astype(np.uint8), _kernel(2)) > 0) & ~core
        if np.mean(gray[part][ring] > 215) >= .60:
            ids.append(i)
    bodies = [i for i in ids if stats[i, 3] >= 7]
    if not 9 <= len(bodies) <= 100:
        return None
    size = int(np.median(stats[bodies, 3]))
    body = np.isin(tags, bodies)
    rows = np.flatnonzero(body.any(axis=1))
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > 2)+1)
    if not 2 <= len(bands) <= 5 or any(
            not .8*size <= len(band) <= 1.8*size
            or len(np.unique(tags[band][body[band]])) < 3 for band in bands):
        return None
    reach = cv2.dilate(body.astype(np.uint8), _kernel(max(3, size//2))) > 0
    ink = np.isin(tags, np.intersect1d(ids, np.unique(tags[reach])))
    if not .055 <= ink.mean() <= .27:
        return None
    erase = cv2.dilate(ink.astype(np.uint8), _kernel(max(5, round(.32*size)))) > 0
    known = ~erase
    if known.mean() < .20 or np.std(gray[known]) < 22:
        return None
    residual = gray.astype(np.float32) - cv2.GaussianBlur(gray, (5, 5), 0)
    dy, dx = _screen_period(residual, known), _screen_period(residual.T, known.T)
    if not dy or not dx:
        return None
    # A crossing rule or a neighboring drawing cannot be regenerated as dots.
    near = cv2.dilate(ink.astype(np.uint8), _kernel(1)) > 0
    _, marks, shapes, _ = cv2.connectedComponentsWithStats(((gray < 80) & ~near).astype(np.uint8))
    safe = np.zeros_like(gray)
    cv2.fillConvexPoly(safe, cv2.convexHull(cv2.findNonZero(ink.astype(np.uint8))), 255)
    safe = cv2.dilate(safe, _kernel(2))
    safe[:3] = safe[-3:] = safe[:, :3] = safe[:, -3:] = 0
    if np.any((marks > 0) & (shapes[marks, 4] >= size) & (erase | (safe > 0))):
        return None
    image = Image.fromarray(np.where(near, gray, 255).astype(np.uint8)).convert("RGB")
    return Candidate(box, image, erase, safe, size, outlined=True, floating=True,
                     screen_ink=ink, screen_periods=(dy, dx))


def _phase_fill(source, erase, periods):
    """Interpolate matching screen phases along both axes, including gradients."""
    dy, dx = periods
    gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
    known = ~erase
    paper = cv2.GaussianBlur(gray, (7, 7), 0)
    texture = gray.astype(np.float32) - paper
    _restore_screen(source, erase, min(dx, dy))
    # Use the restored low frequencies for tone, but sample fine detail
    # from the original screen only. Avoid copying the knockout fringe.
    tone = cv2.GaussianBlur(cv2.cvtColor(source, cv2.COLOR_RGB2GRAY), (7, 7), 0)
    known &= cv2.dilate(erase.astype(np.uint8), _kernel(1)) == 0
    for _ in range(1+max(len(gray)//dy, gray.shape[1]//dx)):
        if known[erase].all():
            break
        values = np.zeros_like(texture)
        weights = np.zeros_like(texture)
        for offset, axis in ((dy, 0), (-dy, 0), (dx, 1), (-dx, 1)):
            valid = np.roll(known, offset, axis=axis)
            valid.swapaxes(0, axis)[slice(0, offset) if offset > 0 else slice(offset, None)] = False
            values += valid * np.roll(texture, offset, axis=axis)
            weights += valid
        fill = ~known & (weights > 0)
        if not fill.any():
            break
        texture[fill] = values[fill]/weights[fill]
        known |= fill
    use = erase & known
    source[use] = np.clip(tone[use]+texture[use], 0, 255).astype(np.uint8)[:, None]


def positioned_candidate(rgb, region, reading):
    """Match a compact caption mask to stored word positions after edge rejection."""
    x, y, w, h = region.box
    if not (24 <= w <= 150 and 18 <= h <= 55 and reading.words and not reading.vertical):
        return None
    if len(render.line_bounds(reading.words)) != 2:
        return None
    expected = render._word_areas(region, reading) > 0
    gray = cv2.cvtColor(rgb[y:y+h, x:x+w], cv2.COLOR_RGB2GRAY)
    positioned_ink = (gray < 155) & expected

    # A model rectangle may include a sliver of exterior rays at the top
    # or bottom. Try moving by a couple of pixels, never enlarging the crop.
    variants = [(0, 0), (1, 0), (2, 0), (0, 1), (0, 2), (1, 1), (2, 1), (1, 2), (2, 2)]
    for top, bottom in variants:
        stop = h - bottom
        found = candidate_from_box(rgb, (x, y + top, w, stop - top))
        if found is None or found.light_halo:
            continue
        selected = np.asarray(found.ocr_image.convert("L")) < 120
        count = np.count_nonzero(selected)
        if not count or np.count_nonzero(selected & expected[top:stop]) < .92 * count:
            continue
        # The old coordinates can include some touching rays, but a mask
        # that skips a whole recognized word or line must never be accepted.
        if np.count_nonzero(found.erase & positioned_ink[top:stop]) < .85 * np.count_nonzero(positioned_ink):
            continue
        if all(np.any(selected[max(0, wy-top):max(0, wy+wh-top), max(0, wx):wx+ww])
               for wx, wy, ww, wh in reading.words):
            return found
    return None


def _dot_texture(gray, erase, paper):
    """Carry the phase of a repeating halftone into the interpolated tone."""
    residual = gray.astype(np.float32) - cv2.GaussianBlur(gray, (5, 5), 0)
    known = cv2.dilate(erase.astype(np.uint8), _kernel(2)) == 0
    textured = known & (gray < 230)
    adjacent = known[1:] & known[:-1]
    if (textured.sum() < .18*gray.size or adjacent.sum() < 100
            or np.mean((residual[1:]*residual[:-1])[adjacent]) > -200):
        return paper
    best, period = .55, None
    for step in range(2, min(len(gray)//3, 13)):
        pairs = known[step:] & known[:-step]
        a, b = residual[step:][pairs], residual[:-step][pairs]
        score = 2*np.sum(a*b)/max(1., np.sum(a*a+b*b))
        if score > best and len(a) >= 100:
            best, period = score, step
    if period is None:
        return paper
    # Copy only the fine variations. Dark edges and highlights are bounded
    # by the underlying tone, and no known pixels are written back.
    texture = np.zeros_like(residual)
    for shift in range(period, len(gray), period):
        for offset in (shift, -shift):
            valid = np.roll(known, offset, axis=0)
            if offset > 0:
                valid[:offset] = False
            else:
                valid[offset:] = False
            use = valid & erase & (texture == 0)
            texture[use] = np.roll(residual, offset, axis=0)[use]
    limit = np.minimum(paper, 255-paper).astype(np.float32)
    return (paper + np.clip(texture, -limit, limit)).astype(np.uint8)


def _repeating_tile(source, gray, known):
    """Recover a repeating screen only if both axes and every tile cell agree."""
    if known.sum() < 150 or gray[known].std() < 12:
        return None

    def period(values, mask):
        for step in range(2, min(len(mask)//3, 12) + 1):
            pairs = mask[step:] & mask[:-step]
            diff = cv2.absdiff(values[step:], values[:-step])
            if pairs.sum() >= 100 and np.mean(diff[pairs] <= 6) >= .98:
                return step
        return None

    height = period(gray, known)
    if height is None:
        return None
    width = period(gray.T, known.T)
    if width is None:
        return None
    y, x = np.where(known)
    cells = (y % height) * width + x % width
    counts = np.bincount(cells, minlength=height*width)
    if counts.min() < 4:
        return None
    groups = np.split(source[known][np.argsort(cells)], counts.cumsum()[:-1])
    tile = np.array([np.median(group, axis=0) for group in groups])
    if np.mean(np.max(abs(tile[cells]-source[known]), axis=1) > 10) > .02:
        return None
    return tile.reshape(height, width, 3).astype(np.uint8)


def _fill_dark_outline(source, erase):
    """Include antialias pixels only on otherwise uniform dark paper."""
    if not (~erase).any():
        return False
    paper = np.median(source[~erase], axis=0)
    if paper.max() > 35:
        return False
    stroke = erase & (source.min(axis=2) > 180)
    if not stroke.any():
        return False
    fringe = cv2.dilate(stroke.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    outside = ~(erase | fringe)
    if not outside.any() or np.any(np.abs(source[outside]-paper) > 10):
        return False
    # Separate bright ink alongside the lettering may be a drawing.
    if np.any(source[fringe & ~erase] > 160):
        return False
    source[erase | fringe] = paper
    return True


def _restore_screen(source, erase, size):
    """Interpolate the local paper tone without sampling individual screen dots."""
    gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
    if np.median(gray) < 45 and _fill_dark_outline(source, erase):
        return
    tile = _repeating_tile(source, gray, ~erase)
    if tile is not None:
        y, x = np.where(erase)
        source[erase] = tile[y % tile.shape[0], x % tile.shape[1]]
        return
    known = gray[~erase]
    # On white paper a nearby outline must not bleed into the fill. Keep
    # actual dots and gray shading on the texture reconstruction path.
    if (known.size and np.mean(known > 225) > .84 and np.mean((known > 40) & (known <= 225)) < .08):
        source[erase] = 255
        return
    # Long strokes on white paper are not a gray screen. Do not spread
    # their tone into the erased letters or overwrite the strokes.
    if known.size and np.mean(known >= 245) > .72 and np.any(known <= 225):
        stats = cv2.connectedComponentsWithStats(((gray <= 225) & ~erase).astype(np.uint8))[2][1:]
        long = stats[:, 2:4].max(axis=1) > size
        if stats[long, 4].sum() > .85 * stats[:, 4].sum():
            source[erase] = 255
            return
    # Keep a repeated vertical screen sharp where the same rules are
    # visible above and below the text. Do not copy isolated artwork.
    top, bottom = np.median(gray[:5], axis=0), np.median(gray[-5:], axis=0)
    rules = (top < 110) & (bottom < 110)
    if (np.count_nonzero(np.diff(rules)) >= 8 and np.mean(top > 220) > .4
            and np.mean(bottom > 220) > .4 and np.mean(abs(top-bottom) < 45) > .80):
        stripes = np.where(rules, (top+bottom)/2, 255)
        source[erase] = stripes[np.where(erase)[1], None]
        return
    scale = max(2, round(size / 5))
    h, w = gray.shape
    thumb = (max(2, w//scale), max(2, h//scale))
    known = (~erase).astype(np.float32)
    weight = cv2.resize(known, thumb, interpolation=cv2.INTER_AREA)
    values = cv2.resize(gray*known, thumb, interpolation=cv2.INTER_AREA)
    small = np.clip(values / np.maximum(weight, .01), 0, 255).astype(np.uint8)
    restored = cv2.inpaint(small, (weight < .55).astype(np.uint8), 3, cv2.INPAINT_NS)
    paper = cv2.resize(restored, (w, h), interpolation=cv2.INTER_CUBIC)
    paper = _dot_texture(gray, erase, paper)
    source[erase] = paper[erase, None]


def replace(rgb, candidate, text, fonts, *, custom_fonts=None, dry_run=False, compact=False):
    """Draw only inside the available light area, protecting line art."""
    x, y, w, h = candidate.box
    source = rgb[y:y+h, x:x+w]
    font = custom_fonts / "BoldItalic.ttf" if custom_fonts else fonts / "ComicNeue-BoldItalic.ttf"
    maximum = max(11, min(38, round(candidate.glyph_height * 1.65)))
    minimum = max(8, round(candidate.glyph_height * .68))
    words = render._words(text)
    anchor = None
    if candidate.outlined:
        rows = np.flatnonzero(candidate.safe.any(axis=1))
        anchor = (int(rows[0])+int(rows[-1]))/2
    style, paths = "BoldItalic", (font, font)
    printed = None
    if candidate.screen_ink is not None:
        style, paths = render.dialogue_fonts(candidate.screen_ink, words, fonts, custom_fonts)
        printed = render.source_lines(candidate.screen_ink, words)
    layout = render._layout(words, candidate.safe, paths, maximum, min_size=minimum,
                            anchor_y=anchor, source=printed)
    if layout is None:
        # Borrow only nearby light pixels inside this independently verified
        # lettering crop. Leave dark artwork and original-glyph cleanup alone.
        gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
        clean = (gray >= 225) | candidate.erase
        protected = (gray < 190) & ~candidate.erase
        borrowed = (cv2.dilate(candidate.safe, _kernel(2)) > 0) & clean
        borrowed &= cv2.dilate(protected.astype(np.uint8), _kernel(1)) == 0
        borrowed[:2] = borrowed[-2:] = borrowed[:, :2] = borrowed[:, -2:] = False
        allowed = np.where((candidate.safe > 0) | borrowed, 255, 0).astype(np.uint8)
        layout = render._layout(words, allowed, paths, maximum, min_size=min(minimum, 9))
    if layout is None and compact:
        layout = render.compact_layout(words, candidate.safe, paths, min(14, maximum), anchor)
    if layout is None:
        return "text_passt_nicht", style, None
    if not dry_run:
        if candidate.screen_tile is not None:
            tile = candidate.screen_tile
            y, x = np.where(candidate.erase)
            source[candidate.erase] = tile[y % tile.shape[0], x % tile.shape[1]]
        elif candidate.screen_periods:
            _phase_fill(source, candidate.erase, candidate.screen_periods)
        elif candidate.floating:
            _restore_screen(source, candidate.erase, candidate.glyph_height)
        elif candidate.outlined:
            restored = cv2.inpaint(source.copy(), candidate.erase.astype(np.uint8), 3, cv2.INPAINT_NS)
            if np.median(source) < 30:
                # Suppress bright fringes left by JPEG around the white stroke.
                restored[np.max(restored, axis=2) < 90] = np.median(source, axis=(0, 1))
            source[candidate.erase] = restored[candidate.erase]
        elif candidate.light_halo:
            # The original letter is already printed on a deliberate white
            # knockout. Restore that underlying white, not the artwork behind it.
            source[candidate.erase] = 248
        else:
            restored = cv2.inpaint(source.copy(), candidate.erase.astype(np.uint8), 2, cv2.INPAINT_NS)
            source[candidate.erase] = restored[candidate.erase]
        glyphs = Image.new("L", (w, h))
        render._draw_lines(ImageDraw.Draw(glyphs), layout, 255)
        alpha = np.asarray(glyphs).astype(np.float32) / 255
        if candidate.outlined:
            radius = max(1, round(min(32, candidate.glyph_height)*.12))
            if candidate.screen_periods:
                radius = max(2, round(.21*candidate.glyph_height))
            stroke = cv2.dilate(alpha, _kernel(radius))
            if candidate.floating:
                stroke[(candidate.safe == 0) & ~candidate.erase & (alpha == 0)] = 0
            source[:] = np.round(source*(1-stroke[..., None]) + 255*stroke[..., None]).astype(np.uint8)
        visible = alpha > 0
        blend = np.round(source * (1 - alpha[..., None]) + 27 * alpha[..., None]).astype(np.uint8)
        source[visible] = blend[visible]
    return "übersetzt", style, "schwarze_glyphenmaske"
