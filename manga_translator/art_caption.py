"""Dark paragraph lettering separated from artwork by a narrow white stroke."""
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import baberu, dark_lettering, render
from .outlined_text import _kernel


@dataclass
class Paragraph:
    box: tuple
    ink: np.ndarray
    erase: np.ndarray
    rows: list
    size: int
    protected: np.ndarray


def _islands(crop):
    h, w = crop.shape
    _, tags, stats, _ = cv2.connectedComponentsWithStats((crop < 195).astype(np.uint8))
    dark = np.zeros(len(stats), bool)
    dark[tags[crop < 90]] = True
    a, b, cw, ch, area = stats.T
    ids = np.flatnonzero(dark & (a >= 2) & (b >= 2) & (a+cw <= w-2) & (b+ch <= h-2)
                         & (area >= 2) & (ch <= 32) & (cw <= 50))
    return tags, ids, ch


def around(gray, anchor):
    """Find the extent of an outlined paragraph around a single detected row."""
    x, y, w, h = anchor
    left, top = max(0, x-3*h), max(0, y-4*h)
    crop = gray[top:y+5*h, left:x+w+3*h]
    if np.mean(crop < 80) < .15:
        return None
    tags, ids, heights = _islands(crop)
    body = np.isin(tags, ids[(heights[ids] >= .27*h) & (heights[ids] <= .85*h)])
    if not body.any():
        return None
    spread = cv2.dilate(body.astype(np.uint8), np.ones((h, h), np.uint8))
    _, groups = cv2.connectedComponents(spread)
    labels = np.unique(groups[y-top:y-top+h, x-left:x-left+w])
    labels = labels[labels > 0]
    if len(labels) != 1:
        return None
    a, b, width, height = cv2.boundingRect((body & (groups == labels[0])).astype(np.uint8))
    pad = max(6, h//3)
    if min(a, b, crop.shape[1]-a-width, crop.shape[0]-b-height) < pad:
        return None
    return detect(gray, (left+a-pad, top+b-pad, width+2*pad, height+2*pad))


def detect(gray, box):
    x, y, w, h = box
    if not (65 <= w <= 360 and 50 <= h <= 240):
        return None
    crop = gray[y:y+h, x:x+w]
    if crop.shape != (h, w) or np.mean(crop < 80) < .17 or np.mean(crop > 232) < .09:
        return None
    # At a high threshold shaded artwork joins the outside, whereas the
    # light stroke still encloses the cores, including punctuation.
    tags, ids, ch = _islands(crop)
    if not 15 <= len(ids) <= 120:
        return None
    ink = np.isin(tags, ids)
    ys = np.flatnonzero(ink.any(axis=1))
    bands = np.split(ys, np.flatnonzero(np.diff(ys) > 1)+1)
    if not 3 <= len(bands) <= 6 or min(map(len, bands)) < 8:
        return None
    size = int(np.percentile(ch[ids], 80))
    pitch = np.diff([band[0] for band in bands])
    if (size < 8 or min(pitch) < size or max(pitch) > 2.6*size or np.ptp(pitch) > .6*size
            or not .035 < ink.mean() < .22):
        return None
    rows = []
    for band in bands:
        cols = np.flatnonzero(ink[band].any(axis=0))
        if (len(band) > 1.6*size or len(cols) < 2*size or np.diff(cols).max() > 1.3*size
                or len(np.unique(tags[band][ink[band]])) < 4):
            return None
        rows.append(tuple(map(int, (cols[0], band[0], cols[-1]+1, band[-1]+1))))
    if np.ptp([(l+r)/2 for l, _, r, _ in rows]) > size:
        return None
    near = cv2.dilate(ink.astype(np.uint8), _kernel(1)) > 0
    if np.mean(crop[near & ~ink] >= 215) < .77:
        return None
    erase = (cv2.dilate(ink.astype(np.uint8), _kernel(max(4, round(.27*size)))) > 0)
    erase &= near | (crop >= 110)
    # A rule through a printed row invalidates the entire paragraph.
    for l, t, r, end in rows:
        mid = (t+end)//2
        band = np.s_[mid-size//4:mid+size//4+1, l:r]
        other = (crop[band] < 95) & ~near[band]
        length = max(size, round(.4*(r-l)))
        if cv2.erode(other.astype(np.uint8), np.ones((1, length), np.uint8),
                     borderType=cv2.BORDER_CONSTANT, borderValue=0).any():
            return None
    # Protect surviving black strokes in the gaps between the old words.
    # Detached screen dots should not displace a whole line of lettering.
    _, line_tags, lines, _ = cv2.connectedComponentsWithStats(((crop < 26) & ~erase).astype(np.uint8))
    protected = (line_tags > 0) & (lines[line_tags, 4] >= size)
    return Paragraph(box, ink, erase, rows, size, protected)


def reads(gray, found, assets):
    x, y, w, h = found.box
    near = cv2.dilate(found.ink.astype(np.uint8), _kernel(1)) > 0
    image = Image.fromarray(np.where(near, gray[y:y+h, x:x+w], 255).astype(np.uint8)).convert("RGB")
    for pad in (0, 3):
        yield " ".join(baberu.read(ImageOps.expand(image, border=pad, fill="white"), assets).split())


def _position(found, row, runs, left, baseline):
    """Prefer positions where the old lettering already obscured the artwork."""
    w, h = found.box[2:]
    layer = Image.new("L", (w, h))
    render._draw_lines(ImageDraw.Draw(layer), [(runs, left, baseline)], 255)
    if not (bounds := layer.getbbox()):
        return None
    a, b, r, end = bounds
    ink = np.asarray(layer)[b:end, a:r]
    mass = ink.sum()
    best = None
    shift = found.size if found.protected[row[1]:row[3], row[0]:row[2]].any() else 4
    for dx in range(-shift, shift+1):
        for dy in range(-2, 3):
            if (a+dx < row[0]-1 or r+dx > row[2]+1
                    or b+dy < row[1]-1 or end+dy > row[3]+1):
                continue
            outside = ~found.erase[b+dy:end+dy, a+dx:r+dx]
            if np.any(found.protected[b+dy:end+dy, a+dx:r+dx] & (ink > 0)):
                continue
            fraction = ink[outside].sum()/mass
            if fraction > .06:
                continue
            cost = fraction + .002*(abs(dx)+abs(dy))
            if best is None or cost < best[0]:
                best = cost, (runs, left+dx, baseline+dy)
    return best


def _layout(found, words, paths):
    """Keep the original row centers, sharing one size across the paragraph."""
    rows = found.rows
    if not len(rows) <= len(words) <= 24:
        return None
    _, top, _, bottom = render._font(paths[0], 100).getbbox("H")
    target = round(100*found.size/max(1, bottom-top))
    for size in range(target, max(8, round(.65*target))-1, -1):
        fonts = tuple(render._font(path, size) for path in paths)

        @lru_cache(None)
        def place(i, start):
            if i == len(rows):
                return (0, ()) if start == len(words) else None
            l, t, r, b = rows[i]
            best = None
            for end in range(start+1, len(words)-(len(rows)-i)+2):
                (left, top, right, bottom), runs = render._line(words[start:end], fonts)
                spare = r-l-(right-left)
                if spare < -2:
                    break
                if bottom-top > b-t+2:
                    continue
                tail = place(i+1, end)
                if tail is None:
                    continue
                slot = _position(found, rows[i], runs, round((l+r-left-right)/2), round((t+b-top-bottom)/2))
                if slot is None:
                    continue
                penalty, line = slot
                score = spare**2 + tail[0] + penalty*(r-l)**2
                if end < len(words) and len(words[end-1][0]) <= 4 and words[end-1][0].endswith("."):
                    score += (r-l)**2
                if best is None or score < best[0]:
                    best = score, (line, *tail[1])
            return best

        result = place(0, 0)
        if result:
            return result[1]
    return None


def _restore(source, erase, size):
    """Sample fine texture only from nearby, similarly shaded background."""
    gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
    known = cv2.dilate(erase.astype(np.uint8), _kernel(1)) == 0
    detail = gray.astype(np.float32) - cv2.GaussianBlur(gray, (5, 5), 0)
    dark_lettering._restore_screen(source, erase, size)
    tone = source[:, :, 0].astype(np.float32)
    missing = erase.copy()
    for axis in (0, 1):
        values = np.moveaxis(detail, axis, 0)
        mask = np.moveaxis(known, axis, 0)
        # Local detail can be weaker than the global pattern on a uniform
        # screen. Only copy nearby samples of similar tone, never a full tile.
        period = dark_lettering._screen_period(values, mask, minimum=.38)
        if not period:
            continue
        shade = np.moveaxis(tone, axis, 0)
        target = np.moveaxis(missing, axis, 0)
        for shift in range(period, min(3*size, len(values)), period):
            for dest, src in ((slice(shift, None), slice(-shift)), (slice(-shift), slice(shift, None))):
                use = target[dest] & mask[src] & (np.abs(shade[dest]-shade[src]) < 55)
                shade[dest][use] += np.clip(values[src][use], -36, 36)
                target[dest][use] = False
    source[erase] = np.clip(tone[erase], 0, 255).astype(np.uint8)[:, None]


def replace(rgb, found, text, fonts, *, custom_fonts=None, dry_run=False, compact=False):
    x, y, w, h = found.box
    source = rgb[y:y+h, x:x+w]
    if np.any(np.ptp(source, axis=2) > 24):
        return "kein_sicherer_hintergrund", None, None
    words = render._words(text)
    style, paths = render.dialogue_fonts(found.ink, words, fonts, custom_fonts)
    layout = _layout(found, words, paths)
    if not layout:
        return "text_passt_nicht", style, None
    glyphs = Image.new("L", (w, h))
    render._draw_lines(ImageDraw.Draw(glyphs), layout, 255)
    alpha = np.asarray(glyphs).astype(np.float32)/255
    erase = found.erase
    if not dry_run:
        _restore(source, erase, found.size)
        stroke = cv2.dilate(alpha, _kernel(max(2, round(found.size*.17))))
        stroke[found.protected] = 0
        paper = np.maximum(source, 255*stroke[..., None])
        source[:] = np.rint(paper*(1-alpha[..., None])+27*alpha[..., None]).astype(np.uint8)
    return "übersetzt", style, "konturabsatz"
