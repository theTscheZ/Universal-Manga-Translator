"""Conservative detector for colored, outlined lettering outside balloons."""

from dataclasses import dataclass
import re
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import baberu, render
from .ocr import covered, dark_balloons


@dataclass
class Candidate:
    box: tuple[int, int, int, int]
    ocr_image: Image.Image
    erase: np.ndarray
    outline: tuple[int, int, int]
    glyph_height: int
    banner_words: tuple[tuple[Image.Image, Image.Image], ...] = ()
    paper: int | None = None
    list_item: bool = False
    short_row: bool = False
    angle: float = 0.
    light_glyphs: tuple[int, int] | None = None


def _hue_gap(a, b):
    delta = abs(a - b)
    return np.minimum(delta, 180 - delta)


def _kernel(radius):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))


def _letter_blocks(foreground, unit):
    # A border close to one line can absorb the whole paragraph during
    # dilation. Group glyph-sized components first, including across lines.
    mask = foreground.astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    _, _, widths, heights, areas = stats.T
    keep = (heights <= 4 * unit) & (widths <= 5 * unit) & (areas >= 3)
    keep[0] = False
    glyphs = keep[labels].astype(np.uint8)
    kernel = np.ones((2 * unit + 1, 2 * unit + 1), np.uint8)
    joined = cv2.dilate(glyphs, kernel)
    for contour in cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if h < 5 * unit or w < 5 * unit:
            continue
        left, top, width, height = cv2.boundingRect(glyphs[y:y+h, x:x+w])
        yield x + left, y + top, width, height, 3

    joined = cv2.dilate(mask, np.ones((unit, unit + 4), np.uint8))
    for contour in cv2.findContours(joined, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        yield (*cv2.boundingRect(contour), max(3, unit // 2))


def _white_list(gray, unit):
    """Short labels need evidence from adjacent rows, e.g. a game menu."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats((gray > 124).astype(np.uint8))
    _, _, widths, heights, areas = stats.T
    keep = (heights <= 2.7*unit) & (widths <= 2.7*unit) & (areas >= 4)
    keep[0] = False
    strokes = keep[labels].astype(np.uint8)
    joined = cv2.dilate(strokes, np.ones((5, max(5, round(unit*.9))), np.uint8))
    rows = []
    for contour in cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if not (3*unit <= w <= 19*unit and unit <= h <= 3*unit):
            continue
        dx, dy, w, h = cv2.boundingRect(strokes[y:y+h, x:x+w])
        x, y = x+dx, y+dy
        if min(x, y, gray.shape[1]-x-w, gray.shape[0]-y-h) < 4:
            continue
        crop = gray[y-4:y+h+4, x-4:x+w+4]
        ink = crop > 124
        if ink[:3].any() or ink[-3:].any() or ink[:, :3].any() or ink[:, -3:].any():
            continue
        parts = cv2.connectedComponentsWithStats(ink.astype(np.uint8))[2][1:]
        if sum(.55*h <= gh <= h and 2 <= gw <= h for _, _, gw, gh, _ in parts) < 3:
            continue
        erase = cv2.dilate(ink.astype(np.uint8), _kernel(1)) > 0
        if not .08 < ink.mean() < .46 or np.mean(crop[~erase] > 40) > .005:
            continue
        image = ImageOps.invert(Image.fromarray(crop)).convert("RGB")
        rows.append(Candidate((x-4, y-4, w+8, h+8), image, erase, (0,)*3, h, paper=0, list_item=True))
    for row in rows:
        x, y, _, h = row.box
        if sum(abs(xx-x) <= .45*unit and abs(yy-y) <= 5*h and abs(hh-h) <= .35*h
               for xx, yy, _, hh in (item.box for item in rows)) >= 3:
            yield row


def _light_row(box, crop, ink, unit):
    """Distinguish a single line of solid white letters from outlines and decoration."""
    mask = ink.astype(np.uint8)
    stats = cv2.connectedComponentsWithStats(mask)[2][1:]
    if not 3 <= len(stats) <= 10:
        return None
    _, _, widths, heights, areas = stats.T
    size = int(np.median(heights))
    if (size < max(7, unit * .55) or size > 4 * unit or np.any(areas < heights)
            or np.any(widths > 1.8 * size) or np.any(abs(heights - size) > .35 * size)):
        return None
    _, (long, short), angle = cv2.minAreaRect(cv2.findNonZero(mask))
    if short > long:
        long, short = short, long
        angle += 90
    angle = (angle + 90) % 180 - 90
    if abs(angle) > 28 or not .7 * size <= short <= 1.25 * size or long < 2 * short:
        return None
    erase = cv2.dilate(mask, _kernel(1)) > 0
    if erase.mean() > .70 or np.mean(crop[~erase] > 28) > .005:
        return None
    image = ImageOps.invert(Image.fromarray(crop)).convert("RGB")
    # One wide component can contain a joined pair.
    count = len(stats)
    maximum = count + int(max(widths) >= 1.35 * size)
    return Candidate(box, image, erase, (0,)*3, size, paper=0, short_row=True,
                     angle=angle if abs(angle) >= 5 else 0, light_glyphs=(count, maximum))


def _light_dialogue(gray, region):
    """Keep the text rectangle strictly inside a dark balloon, even beside its tail."""
    crop = region.crop(gray)
    inside = region.mask > 0
    if np.mean(crop[inside] < 35) < .75:
        return None
    ink = ((crop > 124) & inside).astype(np.uint8)
    stats = cv2.connectedComponentsWithStats(ink)[2][1:]
    letters = stats[(stats[:, 3] >= 6) & (stats[:, 4] >= 6)]
    if len(letters) < 4:
        return None
    size = int(np.median(letters[:, 3]))
    if np.any(letters[:, 3] > 2 * size) or np.any(letters[:, 2] > 4 * size):
        return None
    x, y, w, h = cv2.boundingRect(ink)
    if w < 2 * size or h < 1.5 * size or not .07 < ink.sum() / (w*h) < .5:
        return None
    for pad in range(max(4, size // 2), 2, -1):
        if min(x, y, crop.shape[1]-x-w, crop.shape[0]-y-h) < pad:
            continue
        part = np.s_[y-pad:y+h+pad, x-pad:x+w+pad]
        if not inside[part].all():
            continue
        erase = cv2.dilate(ink[part], _kernel(1)) > 0
        if np.mean(crop[part][~erase] > 35) > .01:
            return None
        box = region.box[0]+x-pad, region.box[1]+y-pad, w+2*pad, h+2*pad
        image = Image.fromarray(255 - crop[part]).convert("RGB")
        return Candidate(box, image, erase, (0,)*3, size, paper=0)
    return None


def _inclined_word(letters, stats):
    """Measure a short line along its own baseline instead of its page box."""
    parts = stats[1:]
    if not 4 <= len(parts) <= 10 or min(parts[:, 4]) < 5:
        return None
    _, (long, short), angle = cv2.minAreaRect(cv2.findNonZero(letters))
    if short > long:
        short, long = long, short
        angle += 90
    angle = (angle+90) % 180-90
    if (8 <= abs(angle) <= 28 and 6 <= short and 3.2*short <= long <= 8*short
            and np.all((parts[:, 3] >= .45*short) & (parts[:, 3] <= 1.55*short))):
        return angle, short
    return None


def _isolated_text(gray, existing):
    """Find compact lettering with an uninterrupted, flat margin on all sides."""
    height, width = gray.shape
    unit = max(7, round(min(gray.shape) / 75))
    found = []
    light_rows = []
    for paper, foreground in ((0, gray > 124), (255, gray < 145)):
        for x, y, w, h, pad in _letter_blocks(foreground, unit):
            if w < 4 * unit or h < unit * 1.6 or w > width * .52 or h > height * .32:
                continue
            x, y, w, h = x-pad, y-pad, w+2*pad, h+2*pad
            if min(x, y, width-x-w, height-y-h) < 0:
                continue
            box = (x, y, w, h)
            if covered(box, existing, .4) or covered(box, found, .4):
                continue
            crop = gray[y:y+h, x:x+w]
            ink = foreground[y:y+h, x:x+w]
            if not .035 < ink.mean() < .48:
                continue
            rim = np.concatenate((crop[:pad].ravel(), crop[-pad:].ravel(),
                                  crop[:, :pad].ravel(), crop[:, -pad:].ravel()))
            # A few JPEG fringe pixels can exceed 40 even in a clear gap.
            deviation = cv2.absdiff(rim, paper)
            if deviation.max() > (115 if paper == 255 else 95) or np.mean(deviation > 40) > .005:
                continue
            # White outlines enclose dark letter shapes. Extract their cores
            # for Baberu, retaining the complete original strokes for removal.
            letters = ink.astype(np.uint8)
            if paper == 0:
                # The holes in solid letters can look like outlined text.
                # Keep the original grayscale row as a fallback after menus.
                if row := _light_row(box, crop, ink, unit):
                    light_rows.append(row)
                contours = cv2.findContours(letters, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
                inside = np.zeros_like(letters)
                cv2.drawContours(inside, contours, -1, 1, cv2.FILLED)
                inside[ink] = 0
                if inside.sum() > .22 * ink.sum():
                    letters = inside
            _, _, stats, _ = cv2.connectedComponentsWithStats(letters)
            glyphs = [gh for _, _, gw, gh, area in stats[1:]
                      if unit * .6 <= gh <= unit * 4 and 2 <= gw <= gh * 2 and area >= gh]
            short_row = len(glyphs) < 5
            inclined = _inclined_word(letters, stats) if paper == 255 else None
            if short_row and (paper != 255 or len(glyphs) < 2 or w < 5*unit or (w < 1.8*h and not inclined)
                              or (len(glyphs) < 3 and sum(areas >= 4 for areas in stats[1:, 4]) < 5)):
                continue
            size = int(np.median(glyphs))
            if (max(stats[1:, 3]) > 1.7 * size or max(stats[1:, 2]) > 4 * size
                    or sum(.65*size <= gh <= 1.4*size for gh in glyphs) < .8 * len(glyphs)):
                continue
            erase = cv2.dilate(ink.astype(np.uint8), _kernel(1)) > 0
            if erase.mean() > .70 or np.mean(cv2.absdiff(crop, paper)[~erase] > 28) > .015:
                continue
            image = Image.fromarray(255 - letters * 255).convert("RGB")
            angle, size = inclined or (0., size)
            found.append(Candidate(box, image, erase, (paper,)*3, round(size), paper=paper,
                                   short_row=short_row, angle=angle))
            if len(found) == 16:
                return found
    for item in _white_list(gray, unit):
        if covered(item.box, existing, .4):
            continue
        # A long row can also have been detected as standalone lettering.
        # Keep its original OCR mask but align it like the shorter neighbors.
        overlap = next((c for c in found if covered(item.box, [c], .4)), None)
        if overlap:
            if overlap.paper == 0 and abs(item.box[1]-overlap.box[1]) <= unit:
                overlap.list_item = True
        elif len(found) < 16:
            found.append(item)
    for row in light_rows:
        if len(found) < 16 and not covered(row.box, found, .4):
            found.append(row)
    return found


def printed_labels(rgb, gray, existing, assets):
    """Read inclined print on colored surfaces without assuming a flat fill."""
    if not np.any(np.ptp(rgb[::4, ::4], axis=2) > 25):
        return
    ink = (gray < 130).astype(np.uint8)
    stats = cv2.connectedComponentsWithStats(cv2.dilate(ink, np.ones((3, 3), np.uint8)))[2]
    x, y, w, h, area = stats.T
    valid = ((w >= 36) & (w < gray.shape[1]*.25) & (h >= 12) & (h <= 95)
             & (w > 1.8*h) & (area > .19*w*h) & (area < .69*w*h))
    for i in np.flatnonzero(valid):
        x0, y0, width, height = map(int, stats[i, :4])
        box = x0-2, y0-2, width+4, height+4
        if (min(x0, y0, gray.shape[1]-x0-width, gray.shape[0]-y0-height) < 3
                or covered(box, existing, .3)):
            continue
        patch = np.s_[y0-2:y0+height+2, x0-2:x0+width+2]
        mask = ink[patch]
        if not .05 < mask.mean() < .26 or cv2.boundingRect(mask) != (3, 3, width-2, height-2):
            continue
        paper = rgb[patch][mask == 0]
        if np.median(np.ptp(paper, axis=1)) < 24 or np.median(gray[patch][mask == 0]) < 160:
            continue
        _, (long, short), angle = cv2.minAreaRect(cv2.findNonZero(mask))
        if short > long:
            short, long = long, short
            angle += 90
        angle = (angle+90) % 180-90
        if not (7 <= abs(angle) <= 35 and 7 <= short <= 42 and 3.2*short <= long <= 12*short):
            continue
        components = cv2.connectedComponentsWithStats(mask)[2][1:]
        letters = components[components[:, 4] > 6]
        if not (5 <= len(letters) <= 22 and np.all(letters[:, 3] >= .35*short)
                and np.all(letters[:, 3] <= 1.5*short)):
            continue
        first = baberu.read(Image.fromarray(rgb[patch]), assets).strip()
        if not re.fullmatch(r"[a-zA-Z]{5,22}", first) or len(set(first.lower())) < 4:
            continue
        straight = Image.fromarray(255-mask*255).convert("RGB").rotate(
            angle, Image.Resampling.BICUBIC, expand=True, fillcolor="white")
        if first.casefold() == baberu.read(straight, assets).strip().casefold():
            yield box, first


def _small_slanted(gray, existing):
    """Find tiny inclined asides that a larger joining kernel attaches to art."""
    mask = (gray < 115).astype(np.uint8)
    stats = cv2.connectedComponentsWithStats(cv2.dilate(mask, np.ones((3, 3), np.uint8)))[2]
    limit = max(10, min(gray.shape)/55)
    x, y, w, h, area = stats.T
    valid = ((w >= 28) & (w < 7*limit) & (h >= 12) & (h <= 2.4*limit)
             & (w > 1.8*h) & (area > .21*w*h) & (area < .76*w*h))
    for i in np.flatnonzero(valid):
        a, b, width, height = (int(value) for value in stats[i, :4])
        a, b, width, height = a-2, b-2, width+4, height+4
        box = a, b, width, height
        if (min(a, b, gray.shape[1]-a-width, gray.shape[0]-b-height) < 0
                or covered(box, existing, .3)):
            continue
        crop = gray[b:b+height, a:a+width]
        ink = mask[b:b+height, a:a+width]
        if not .055 < ink.mean() < .28 or cv2.boundingRect(ink) != (3, 3, width-6, height-6):
            continue
        inclined = _inclined_word(ink, cv2.connectedComponentsWithStats(ink)[2])
        if not inclined or inclined[1] > limit:
            continue
        angle, short = inclined
        erase = cv2.dilate(ink, _kernel(1)) > 0
        if np.mean(crop[~erase] < 210) > .015:
            continue
        yield Candidate(box, Image.fromarray(crop).convert("RGB"), erase, (255,)*3, round(short),
                        paper=255, short_row=True, angle=angle)


def detect(rgb, existing=()):
    """Group adjacent, similarly styled outlined glyphs outside known balloons."""
    existing = tuple(existing)
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    flat = _isolated_text(gray, existing)
    for region in dark_balloons(gray):
        if len(flat) >= 16:
            break
        item = _light_dialogue(gray, region)
        if item and not covered(item.box, existing, .4) and not covered(item.box, flat, .4):
            flat.append(item)
    for item in _small_slanted(gray, [*existing, *flat]):
        if len(flat) >= 16:
            break
        flat.append(item)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hue, saturation, light = cv2.split(hsv)
    if np.count_nonzero(saturation > 65) < .02 * h * w:
        return flat + list(_warm_on_cyan(rgb, hue, saturation, light, existing))
    bright = ((light >= 196) & (saturation < 59)).astype(np.uint8)
    _, labels, stats, centers = cv2.connectedComponentsWithStats(bright, connectivity=8)
    dark_color = (saturation >= 53) & (light <= 165)
    groups = []
    for index, (x, y, width, height, area) in enumerate(stats[1:], 1):
        if not (area >= 4 and 2 <= width <= min(90, w * .12) and 2 <= height <= min(90, h * .09)):
            continue
        if not .13 <= area / (width * height) <= 1:
            continue
        left, top = max(0, x - 2), max(0, y - 2)
        right, bottom = min(w, x + width + 2), min(h, y + height + 2)
        part = np.s_[top:bottom, left:right]
        fill = labels[part] == index
        rim = (cv2.dilate(fill.astype(np.uint8), _kernel(2)) > 0) & ~fill
        colored = rim & dark_color[part]
        if np.count_nonzero(colored) <= .51 * np.count_nonzero(rim):
            continue
        samples = hue[part][colored].astype(int)
        center_hue = int(np.argmax(np.bincount(samples // 12, minlength=15))) * 12 + 6
        if np.count_nonzero(_hue_gap(samples, center_hue) <= 16) < .72 * len(samples):
            continue
        groups.append((index, x, y, width, height, center_hue))

    # Link letters using both height-scaled distance and shared outline color.
    # Big logos, eyes or isolated shapes cannot qualify individually.
    if len(groups) > 1600:
        return []
    pending = set(range(len(groups)))
    output = []
    while pending:
        cluster = [pending.pop()]
        for current in cluster:
            i, x, y, width, height, color = groups[current]
            joins = []
            for other in pending:
                j, xx, yy, ww, hh, cc = groups[other]
                size = max(height, hh)
                if _hue_gap(color, cc) > 24 or min(height, hh) * 3 < size:
                    continue
                dx, dy = np.abs(centers[i] - centers[j])
                if dx <= size * 2.15 and dy <= size * 1.65:
                    joins.append(other)
            pending.difference_update(joins)
            cluster.extend(joins)
        if len(cluster) < 5:
            continue
        items = [groups[i] for i in cluster]
        tall = [height for _, _, _, _, height, _ in items if height >= 6]
        if len(tall) < 5:
            continue
        size = int(np.median(tall))
        if sum(.60 * size <= height <= 1.65 * size for height in tall) < .78 * len(tall):
            continue
        left, top = min(item[1] for item in items), min(item[2] for item in items)
        right = max(x + width for _, x, _, width, _, _ in items)
        bottom = max(y + height for _, _, y, _, height, _ in items)
        # Reattach small punctuation after building the equal-height main cluster.
        color = sorted(item[-1] for item in items)[len(items) // 2]
        ids = {item[0] for item in items}
        for item, x, y, width, height, cc in groups:
            if height <= size * .5 and left <= x + width and x <= right + size and top <= y and y + height <= bottom:
                if _hue_gap(color, cc) <= 24:
                    ids.add(item)
                    right = max(right, x + width)
        if (right - left < 2 * size or bottom - top > 9 * size or right - left > 27 * size
                or (right - left) * (bottom - top) > .085 * w * h):
            continue
        pad_x, pad_y = max(6, round(.7 * size)), max(6, round(.6 * size))
        x, y = max(0, left - pad_x), max(0, top - pad_y)
        r, b = min(w, right + pad_x), min(h, bottom + pad_y)
        box = tuple(map(int, (x, y, r - x, b - y)))
        if covered(box, existing, .54):
            continue
        part = np.s_[y:b, x:r]
        ink = np.isin(labels[part], list(ids))
        near = cv2.dilate(ink.astype(np.uint8), _kernel(2)) > 0
        shared_hue = _hue_gap(hue[part].astype(int), color) <= 19
        border_samples = near & ~ink & dark_color[part] & shared_hue
        if not border_samples.any():
            continue
        value_limit = min(204, int(np.median(light[part][border_samples])) + 55)
        inner = cv2.dilate(ink.astype(np.uint8), _kernel(max(2, round(size * .42)))) > 0
        chroma = (saturation[part] > 28) & (light[part] < value_limit) & shared_hue
        stroke = inner & chroma & ~ink
        if np.count_nonzero(stroke) < .25 * np.count_nonzero(ink):
            continue
        erase = cv2.dilate((ink | stroke).astype(np.uint8), _kernel(1)) > 0
        if np.mean(erase) > .60 or erase[0].any() or erase[-1].any() or erase[:, 0].any() or erase[:, -1].any():
            continue
        outline = tuple(map(int, np.median(rgb[part][stroke], axis=0)))
        ocr_crop = Image.fromarray(np.where(ink, 0, 255).astype(np.uint8)).convert("RGB")
        output.append(Candidate(box, ocr_crop, erase, outline, size))
    output.extend(_warm_on_cyan(rgb, hue, saturation, light, [*existing, *output]))
    output.extend(item for item in flat if not covered(item.box, output, .4))
    return sorted(output, key=lambda item: (item.box[1], item.box[0]))


def _warm_on_cyan(rgb, hue, saturation, value, existing):
    """Find a narrow, single line of warm ink with a pale rim on a cyan field."""
    h, w = hue.shape
    cyan = (hue >= 80) & (hue <= 106) & (saturation >= 64) & (value >= 100)
    if np.count_nonzero(cyan) < 70:
        return
    warm = ((hue <= 15) | (hue >= 164)) & (saturation >= 70) & (value >= 105)
    pale = (saturation < 64) & (value >= 189)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(warm.astype(np.uint8))
    # Raster artwork can have warm details; insist on a consistently pale rim
    # directly around the red ink and a cyan surround farther out.
    qualified = []
    kernel, nearby_kernel = _kernel(1), _kernel(4)
    for index, (x, y, width, height, area) in enumerate(stats[1:], 1):
        if not (3 <= height <= 28 and 1 <= width <= 8 * height and 4 <= area <= 5 * height * height):
            continue
        part = np.s_[max(0, y-4):y+height+4, max(0, x-4):x+width+4]
        core = labels[part] == index
        core_image = core.astype(np.uint8)
        rim = (cv2.dilate(core_image, kernel) > 0) & ~core
        near = (cv2.dilate(core_image, nearby_kernel) > 0) & ~core
        if ((pale[part] & rim).sum() >= .35 * rim.sum() and
                (cyan[part] & near).sum() >= .10 * near.sum()):
            qualified.append((index, x, y, width, height))
    if len(qualified) > 450:
        return
    # Join only neighbors on one baseline. Short letters can share the same
    # line, but do not bridge neighboring colored lines or panels.
    pending = set(range(len(qualified)))
    while pending:
        group = [pending.pop()]
        for current in group:
            _, x, y, width, height = qualified[current]
            joins = []
            for other in pending:
                _, xx, yy, ww, hh = qualified[other]
                size = max(height, hh)
                gap = max(x - xx - ww, xx - x - width, 0)
                if (min(height, hh) >= .35 * size and abs(y + height - yy - hh) <= max(2, .26 * size)
                        and gap <= 1.65 * size):
                    joins.append(other)
            pending.difference_update(joins)
            group.extend(joins)
        if len(group) < 5:
            continue
        items = [qualified[i] for i in group]
        size = int(np.median([item[4] for item in items]))
        left, top = min(item[1] for item in items), min(item[2] for item in items)
        right = max(x+width for _, x, _, width, _ in items)
        bottom = max(y+height for _, _, y, _, height in items)
        if size < 5 or not 8 * size <= right - left <= 36 * size or bottom - top > 1.45 * size:
            continue
        # Include small punctuation and the fringe of the same outlined letters.
        pad = max(5, round(size * .65))
        x, y = max(0, left-pad), max(0, top-pad)
        r, b = min(w, right+pad), min(h, bottom+pad)
        part = np.s_[y:b, x:r]
        box = (int(x), int(y), int(r-x), int(b-y))
        if min(top-y, b-bottom, left-x, r-right) < 2 or covered(box, existing, .54):
            continue
        neighbors = cv2.dilate(np.isin(labels[part], [item[0] for item in items]).astype(np.uint8),
                              _kernel(3)) > 0
        # Recover an outlined punctuation dot beside the qualified lettering.
        other_ink = warm[part] & ~neighbors
        if np.count_nonzero(other_ink) > .15 * np.count_nonzero(warm[part]):
            continue
        ink = warm[part]
        surrounds = cv2.dilate(ink.astype(np.uint8), _kernel(max(3, round(.34 * size)))) > 0
        if (cyan[part] & surrounds).sum() < .15 * surrounds.sum():
            continue
        if (span := _banner_chunks(rgb[part], ink, size)) is None:
            continue
        pale_or_blended = (saturation[part] < 100) & (value[part] > 170) & ~cyan[part]
        mask = ink | (surrounds & pale_or_blended)
        erase = (cv2.dilate(mask.astype(np.uint8), _kernel(1)) > 0) & ~cyan[part]
        if (erase.mean() > .53 or erase[0].any() or erase[-1].any() or
                erase[:, 0].any() or erase[:, -1].any()):
            continue
        color = tuple(map(int, np.median(rgb[part][ink], axis=0)))
        original = Image.fromarray(rgb[part])
        yield Candidate(box, original, erase, color, size, span)


def _banner_chunks(rgb, ink, glyph_height):
    # A full ultra-wide line is compressed into Baberu's square vision input.
    # Split at actual word gaps and confirm every pair or trio of words twice.
    spans = np.flatnonzero(np.diff(np.r_[False, ink.any(axis=0), False])).reshape(-1, 2)
    if len(spans) < 4:
        return None
    gap = max(2, round(glyph_height * .29))
    words = np.split(spans, np.flatnonzero(spans[1:, 0] - spans[:-1, 1] >= gap) + 1)
    if not 4 <= len(words) <= 10:
        return None
    rows = np.flatnonzero(ink.any(axis=1))
    top, bottom = int(rows[0]), int(rows[-1] + 1)
    pad_x = max(2, round(glyph_height * .18))
    y0, y1 = max(0, top - pad_x), min(ink.shape[0], bottom + pad_x)
    chunks = []
    start = 0
    while start < len(words):
        count = 3 if len(words) - start == 3 else 2
        left = int(words[start][0, 0])
        right = int(words[start + count - 1][-1, 1])
        x0, x1 = max(0, left-pad_x), min(ink.shape[1], right+pad_x)
        crop = rgb[y0:y1, x0:x1]
        channels = crop.astype(np.int16)
        response = np.clip((channels[..., 0] - np.minimum(channels[..., 1], channels[..., 2]) + 5) * 2,
                           0, 255)
        contrast = Image.fromarray((255 - response).astype(np.uint8)).convert("RGB")
        chunks.append((Image.fromarray(crop), contrast))
        start += count
    return tuple(chunks)


def _read_banner(candidate, assets):
    reads = []
    for color, contrast in candidate.banner_words:
        first = " ".join(baberu.read(color, assets).split())
        second = " ".join(baberu.read(contrast, assets).split())
        key = _normalized(first)
        if len(key) < 4 or key != _normalized(second) or not re.fullmatch(r"[A-Za-z0-9 ,.!?:'–—-]+", first):
            return ""
        reads.append(first)
    return " ".join(reads)


def _normalized(text):
    return "".join(char for char in unicodedata.normalize("NFKC", text).casefold() if char.isalnum())


def read(candidate, assets):
    """Use only the two Baberu reads; the geometric mask cannot validate wording."""
    # The dark/halo glyph paths share this reader but have their own candidate type.
    if getattr(candidate, "banner_words", ()):
        return _read_banner(candidate, assets)
    crop = candidate.ocr_image
    first = " ".join(baberu.read(crop, assets).split())
    if not first:
        return ""
    if bounds := getattr(candidate, "light_glyphs", None):
        key = _normalized(first)
        if (not re.fullmatch(r"[a-zA-Z]+(?: [a-zA-Z]+)*", first) or len(set(key)) < 3
                or not re.search("[aeiouy]", key) or not bounds[0] <= len(key) <= bounds[1]):
            return ""
        check = (crop.rotate(candidate.angle, Image.Resampling.BICUBIC, expand=True, fillcolor="white")
                 if candidate.angle else ImageOps.expand(crop, border=5, fill="white"))
        second = " ".join(baberu.read(check, assets).split())
        return first if first.casefold() == second.casefold() else ""
    if angle := getattr(candidate, "angle", 0):
        if not re.fullmatch(r"[a-zA-Z]{4,10}", first) or len(set(first.lower())) < 3:
            return ""
        straight = crop.rotate(angle, Image.Resampling.BICUBIC, expand=True, fillcolor="white")
        return first if baberu.read(straight, assets).strip().lower() == first.lower() else ""
    second = " ".join(baberu.read(ImageOps.expand(crop, border=5, fill="white"), assets).split())

    key = _normalized(first)
    short = getattr(candidate, "list_item", False) or getattr(candidate, "short_row", False)
    minimum = 3 if short else 5 if getattr(candidate, "paper", None) is not None else 7
    if key != _normalized(second) and getattr(candidate, "paper", None) == 255 and crop.height > 1.6*crop.width:
        # A tall crop gets squeezed to a square. Compare two wider views.
        first = second
        key = _normalized(first)
        second = baberu.read(ImageOps.expand(crop, border=12, fill="white"), assets)
    if len(key) < minimum or key != _normalized(second) or len(set(key)) < (3 if short else 4):
        return ""
    if getattr(candidate, "short_row", False) and (
            not re.fullmatch("[a-z]+", key) or not re.search("[aeiouy]", key)):
        return ""
    if not re.search(r"[^\W\d_]", first):
        return ""
    return first


def replace(rgb, candidate, text, fonts, *, custom_fonts=None, dry_run=False, compact=False):
    """Replace only the inferred glyphs; render upright German with a contrast stroke."""
    x, y, w, h = candidate.box
    erase = candidate.erase
    if candidate.list_item:
        # Use the empty remainder of this row up to the next border. Keep
        # both the pointer on the left and the original OCR box untouched.
        end = min(rgb.shape[1], x + max(w, 8*candidate.glyph_height))
        extra = rgb[y:y+h, x+w:end]
        obstacles = np.flatnonzero((extra > 45).any(axis=(0, 2)))
        grow = int(obstacles[0]) if len(obstacles) else extra.shape[1]
        erase = np.pad(erase, ((0, 0), (0, grow)))
        w += grow
    source = rgb[y:y+h, x:x+w]
    allowed = np.full((h, w), 255, dtype=np.uint8)
    allowed[:3] = allowed[-3:] = allowed[:, :3] = allowed[:, -3:] = 0
    font = custom_fonts / "Bold.ttf" if custom_fonts else fonts / "ComicNeue-Bold.ttf"
    maximum = max(12, min(64, round(candidate.glyph_height * 1.38)))
    minimum = max(9, round(candidate.glyph_height * .64))
    words = render._words(text)
    layout = render._layout(words, allowed, (font, font), maximum, min_size=minimum)
    if layout is None:
        allowed[:] = 255
        allowed[:2] = allowed[-2:] = allowed[:, :2] = allowed[:, -2:] = 0
        layout = render._layout(words, allowed, (font, font), maximum, min_size=min(minimum, 9))
    if layout is None and compact:
        layout = render.compact_layout(words, allowed, (font, font), min(14, maximum))
    if layout is None:
        return "text_passt_nicht", "Bold", None
    if dry_run:
        return "übersetzt", "Bold", "kontur_maske"

    if candidate.paper is not None:
        # Keep the original paper tone and draw only in this isolated block.
        clean = source.copy()
        clean[erase] = np.median(source[~erase], axis=0)
        if candidate.list_item:
            left = int(np.flatnonzero(erase.any(axis=0))[0])
            layout = [(runs, min(dx, left), baseline) for runs, dx, baseline in layout]
        rendered = Image.fromarray(clean)
        color = (255 - candidate.paper,) * 3
        if candidate.angle:
            glyphs = Image.new("L", (w, h))
            render._draw_lines(ImageDraw.Draw(glyphs), layout, 255)
            rotated = glyphs.rotate(-candidate.angle, Image.Resampling.BICUBIC, expand=True)
            mark = rotated.crop(rotated.getbbox())
            if mark.width <= w-2 and mark.height <= h-2:
                rendered.paste(color, ((w-mark.width)//2, (h-mark.height)//2), mark)
            else:
                rendered.paste(color, (0, 0), glyphs)
        else:
            render._draw_lines(ImageDraw.Draw(rendered), layout, color)
        source[:] = np.asarray(rendered)
        return "übersetzt", "Bold", "isolierte_schrift"

    # Inpainting changes only the identified original glyph/outline pixels.
    restored = cv2.inpaint(source.copy(), candidate.erase.astype(np.uint8), 3, cv2.INPAINT_NS)
    source[candidate.erase] = restored[candidate.erase]
    glyphs = Image.new("L", (w, h))
    render._draw_lines(ImageDraw.Draw(glyphs), layout, 255)
    white = np.asarray(glyphs).astype(np.float32) / 255
    edge = cv2.dilate(white, _kernel(max(1, round(candidate.glyph_height * .12))))
    visible = (edge > 0) & (allowed > 0)
    colors = np.array(candidate.outline)
    stroke, fill = (255, colors) if candidate.banner_words else (colors if colors.mean() <= 115
                                                                else np.array([25, 28, 38]), 255)
    composite = source * (1 - edge[..., None]) + stroke * edge[..., None]
    composite = composite * (1 - white[..., None]) + fill * white[..., None]
    source[visible] = np.round(composite[visible]).astype(np.uint8)
    return "übersetzt", "Bold", "kontur_maske"
