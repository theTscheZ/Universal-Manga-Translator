"""Separate dark, white-edged dialogue groups inside one textured balloon."""

import re

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import art_caption, render
from .outlined_text import _kernel


def groups(gray, box):
    x, y, w, h = box
    if not (85 <= w <= 500 and 1.3*w <= h <= 800):
        return []
    crop = gray[y:y+h, x:x+w]
    if crop.shape != (h, w) or np.mean(crop > 230) < .45:
        return []
    # On a light screen the original print and the balloon lettering share
    # midtones. Only the latter should have dense black cores at a common size.
    _, tags, stats, _ = cv2.connectedComponentsWithStats((crop < 195).astype(np.uint8))
    left, top, width, height, area = stats.T
    dark = np.bincount(tags[crop < 50], minlength=len(area))
    base = ((height >= 8) & (height <= 26) & (width <= 7*height) & (dark >= .40*area)
            & (left >= 2) & (left+width <= w-2) & (area > .23*height*width) & (area < .8*height*width))
    if not 8 <= base.sum() <= 120:
        return []
    size = int(np.median(height[base]))
    body = np.isin(tags, np.flatnonzero(base & (height >= .75*size) & (height <= 1.25*size)))
    ys = np.flatnonzero(body.any(axis=1))
    bands = np.split(ys, np.flatnonzero(np.diff(ys) > 1)+1)
    if not 4 <= len(bands) <= 12 or any(not .75*size <= len(b) <= 1.35*size for b in bands):
        return []
    pitch = np.diff([b[0] for b in bands])
    split = np.flatnonzero(pitch > size*2.6)
    if len(split) != 1 or np.any(pitch < size*1.1) or np.ptp(np.delete(pitch, split)) > .45*size:
        return []
    result = []
    for lines in (bands[:split[0]+1], bands[split[0]+1:]):
        start, end = int(lines[0][0]), int(lines[-1][-1])+1
        core = body.copy()
        core[:start] = core[end:] = False
        close = cv2.dilate(core.astype(np.uint8), _kernel(size//2)) > 0
        small = ((height >= 2) & (height <= .5*size) & (width <= .5*size) & (dark >= .3*area)
                 & (top >= start) & (top < end))
        punctuation = np.intersect1d(np.unique(tags[close]), np.flatnonzero(small))
        ink = core | np.isin(tags, punctuation)
        a, b, u, v = cv2.boundingRect(ink.astype(np.uint8))
        pad = size//2
        if min(a, b, w-a-u, h-b-v) < pad or u < 3*size:
            return []
        a, b, u, v = a-pad, b-pad, u+2*pad, v+2*pad
        ink = ink[b:b+v, a:a+u]
        rows = []
        for line in lines:
            t, e = int(line[0])-b, int(line[-1])+1-b
            xs = np.flatnonzero(ink[t:e].any(axis=0))
            if len(xs) < size or np.diff(xs).max(initial=0) > size:
                return []
            rows.append((int(xs[0])-2, t-1, int(xs[-1])+3, e+1))
        if np.ptp([(l+r)/2 for l, _, r, _ in rows]) > size:
            return []
        local = crop[b:b+v, a:a+u]
        near = cv2.dilate(ink.astype(np.uint8), _kernel(2)) > 0
        if np.any(near & ~ink & (local < 195)) or np.median(local[~ink]) < 248:
            return []
        erase = near & (local < 253)
        protected = ~near & (local < 195)
        result.append(art_caption.Paragraph((x+a, y+b, u, v), ink, erase, rows, size, protected))
    return result


def recover(gray, pixels, records, assets):
    for index in reversed(range(len(records))):
        record = records[index]
        if (record.get("status") != "ocr_unsicher" or record.get("detector") or record.get("sound_effect")
                or record.get("reader") != "baberu" or record.get("baberu_recheck_status")
                or any(c.isalnum() for c in (record.get("original") or ""))):
            continue
        parent = record["box"]
        pair = groups(gray, parent)
        if not pair:
            continue
        proposals = []
        for block in pair:
            x, y, w, h = block.box
            if (np.max(np.ptp(pixels[y:y+h, x:x+w], axis=2)) > 16 or
                    any(l < x+w and l+u > x and t < y+h and t+v > y
                        for r in records if r["status"] == "offen" for l, t, u, v in [r["box"]])):
                break
            first, second = art_caption.reads(gray, block, assets)
            if (first != second or not re.fullmatch(r"[a-zA-Z ,.!?'’…-]+", first)
                    or len(first.split()) < max(2, len(block.rows))):
                break
            proposals.append(dict(box=list(block.box), original=first, reader="baberu",
                                  text_confirmed=True, status="offen", glyph_mask="screen_dialogue",
                                  screen_parent=parent, baberu_recheck_status="bestätigt",
                                  reason="Getrennte Schriftgruppen auf hellem Raster bestätigt"))
        if len(proposals) == 2 and max(len(p["original"].split()) for p in proposals) >= 5:
            records[index:index+1] = proposals


def _leans_right(found):
    """Compare upper and lower strokes within rows, even for fused glyphs."""
    step = max(3, round(found.size / 2))
    dx = max(1, round(step * .2))
    scores = np.zeros(3)
    for l, t, r, b in found.rows:
        line = found.ink[t:b, l:r]
        for gap in (step-1, step, step+1):
            upper = line[:-gap, dx:-dx]
            for i in range(3):
                lower = line[gap:, i*dx:i*dx+upper.shape[1]]
                scores[i] += np.count_nonzero(upper & lower)
    right, upright, left = scores
    return right > 1.05 * upright and right > 1.1 * left


def _lettering(fit, layout):
    """Recover cap height when long words forced a small point size."""
    lines = []
    for line in layout:
        layer = Image.new("L", fit.box[2:])
        render._draw_lines(ImageDraw.Draw(layer), [line], 255)
        bounds = layer.getbbox()
        lines.append((bounds, layer.crop(bounds)))
    for scale in (1.3, 1.2, 1.1):
        output = Image.new("L", fit.box[2:])
        previous_end = 0
        for (_, top, _, bottom), ((x, y, _, end), glyphs) in zip(fit.rows, lines):
            height = round(glyphs.height * scale)
            start = (y + end - height) // 2
            if height > fit.size + 1 or start < max(previous_end, top-1) or start+height > bottom+1:
                break
            glyphs = glyphs.resize((glyphs.width, height), Image.Resampling.BICUBIC)
            roi = np.s_[start:start+height, x:x+glyphs.width]
            ink = np.asarray(glyphs)
            if (start+height > output.height or np.any(fit.protected[roi] & (ink > 0))
                    or ink[~fit.erase[roi]].sum() > .06 * ink.sum()):
                break
            previous_end = start + height + 1
            output.paste(glyphs, (x, start), None)
        else:
            return output
    output = Image.new("L", fit.box[2:])
    render._draw_lines(ImageDraw.Draw(output), layout, 255)
    return output


def replace(rgb, found, text, fonts, *, custom_fonts=None, dry_run=False, compact=False):
    x, y, w, h = found.box
    source = rgb[y:y+h, x:x+w]
    if np.max(np.ptp(source, axis=2)) > 16:
        return "kein_sicherer_hintergrund", None, None
    words = render._words(text)
    style, paths = render.dialogue_fonts(found.ink, words, fonts, custom_fonts)
    # Fused strokes may leave no individual glyphs to estimate weight from.
    area = sum((r-l-4)*(b-t-2) for l, t, r, b in found.rows)
    if style == "Regular" and found.ink.sum() > .4*area and not any(b for _, b in words):
        style, paths = "Bold", (paths[1], paths[1])
    # The white border permits fitting around ink without erasing any of
    # the underlying screen. The final glyphs may not touch protected pixels.
    fit = art_caption.Paragraph(found.box, found.ink,
                                cv2.dilate(found.ink.astype(np.uint8), _kernel(3)) > 0,
                                found.rows, found.size, found.protected)
    layout = art_caption._layout(fit, words, paths)
    if not style.endswith("Italic") and _leans_right(found):
        italic = style.removesuffix("Regular") + "Italic"
        italic_layout = art_caption._layout(fit, words, render._style_paths(italic, fonts, custom_fonts))
        if italic_layout:
            style, layout = italic, italic_layout
    if not layout:
        return "text_passt_nicht", style, None
    if not dry_run:
        erase = found.erase
        layer = _lettering(fit, layout)
        alpha = np.asarray(layer, dtype=np.float32)[..., None]/255
        source[erase] = 255
        source[:] = np.rint(source*(1-alpha)+25*alpha).astype(np.uint8)
    return "übersetzt", style, "raster_dialogzeilen"
