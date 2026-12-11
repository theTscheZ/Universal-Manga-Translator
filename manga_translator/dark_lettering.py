"""Protect separated background marks around dark open lettering."""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import halo_lettering, render
from .outlined_text import _kernel, read


@dataclass
class Candidate:
    box: tuple[int, int, int, int]
    ocr_image: Image.Image
    erase: np.ndarray
    safe: np.ndarray
    glyph_height: int
    light_halo: bool = False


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


def replace(rgb, candidate, text, fonts, *, custom_fonts=None, dry_run=False):
    """Draw only inside the available light area, protecting line art."""
    x, y, w, h = candidate.box
    source = rgb[y:y+h, x:x+w]
    font = custom_fonts / "BoldItalic.ttf" if custom_fonts else fonts / "ComicNeue-BoldItalic.ttf"
    maximum = max(11, min(38, round(candidate.glyph_height * 1.65)))
    minimum = max(8, round(candidate.glyph_height * .68))
    words = render._words(text)
    layout = render._layout(words, candidate.safe, (font, font), maximum, min_size=minimum)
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
        layout = render._layout(words, allowed, (font, font), maximum, min_size=min(minimum, 9))
    if layout is None:
        return "text_passt_nicht", "BoldItalic", None
    if not dry_run:
        if candidate.light_halo:
            # The original letter is already printed on a deliberate white
            # knockout. Restore that underlying white, not the artwork behind it.
            source[candidate.erase] = 248
        else:
            restored = cv2.inpaint(source.copy(), candidate.erase.astype(np.uint8), 2, cv2.INPAINT_NS)
            source[candidate.erase] = restored[candidate.erase]
        glyphs = Image.new("L", (w, h))
        render._draw_lines(ImageDraw.Draw(glyphs), layout, 255)
        alpha = np.asarray(glyphs).astype(np.float32) / 255
        visible = alpha > 0
        blend = np.round(source * (1 - alpha[..., None]) + 27 * alpha[..., None]).astype(np.uint8)
        source[visible] = blend[visible]
    return "übersetzt", "BoldItalic", "schwarze_glyphenmaske"
