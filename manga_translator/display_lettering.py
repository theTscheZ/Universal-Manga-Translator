"""Large isolated capitals on white knockouts or dark screened paper."""

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import render
from .outlined_text import _kernel


def _bands(ink):
    rows = np.flatnonzero(ink.any(axis=1))
    return np.split(rows, np.flatnonzero(np.diff(rows) > 1)+1)


def background(gray, ink):
    """Validate the white outline independently of the recognition result."""
    if ink is None or ink.shape != gray.shape or not ink.any():
        return None
    bands = _bands(ink)
    if len(bands) > 2 or min(map(len, bands)) < .8*max(map(len, bands)):
        return None
    mask = ink.astype(np.uint8)
    rim = cv2.dilate(mask, _kernel(2)) > cv2.dilate(mask, _kernel(1))
    outside = gray[cv2.dilate(mask, _kernel(5)) == 0]
    if not rim.any() or np.mean(gray[rim] > 190) < .96 or len(outside) < gray.size*.12:
        return None
    if np.mean(outside > 220) > .86:
        return "white"
    # Look for repeated high-contrast rules entering the lettering.
    edges = [np.count_nonzero(np.diff(row < 90)) for row in (gray[3], gray[-4])]
    if (max(edges) >= 12 and np.mean(outside > 190) > .35 and np.mean(outside < 60) > .10
            and np.mean((outside > 190) | (outside < 60)) > .79):
        return "rays"
    # Fine dots alternate frequently on both sides. A photograph or a
    # single piece of continuous line art is not a suitable paper sample.
    if (min(edges) > .16*gray.shape[1] and np.mean(outside > 180) < .02
            and .42 < np.mean(outside >= 35) < .95):
        return "screen"
    return None


def _screen(gray):
    # Extrapolate local tone along each column, retaining the actual dot
    # pattern of the two narrow strips bordering the original lettering.
    h, w = gray.shape
    top, bottom = gray[:5].astype(float), gray[-5:].astype(float)
    # A highlight entering one strip (e.g. the tip of a horn) must not
    # repeat down the entire column like part of the screen.
    for strip, other in ((top, bottom), (bottom, top)):
        bright = strip.max(0) > 180
        strip[:, bright] = other[:, bright]
        np.minimum(strip, 165, out=strip)
    tones = cv2.GaussianBlur(np.stack([top.mean(0), bottom.mean(0)]), (29, 1), 0)
    tone = cv2.resize(tones, (w, h), interpolation=cv2.INTER_LINEAR)
    sample = np.vstack((top-tones[0], bottom-tones[1]))
    return np.clip(tone+sample[np.arange(h) % len(sample)], 0, 255).astype(np.uint8)


def _lines(text, count):
    if count == 1:
        return [text]
    options = [(text[:i], text[i+1:]) for i, char in enumerate(text) if char == " "]
    if not options:
        options = [(text[:i]+suffix, text[i:]) for i, suffix in render._word_breaks(text.capitalize())]
    return min(options, key=lambda pair: abs(len(pair[0])-len(pair[1])), default=[])


def replace(rgb, candidate, text, fonts, *, custom_fonts=None, dry_run=False, compact=False):
    x, y, w, h = candidate.box
    target = rgb[y:y+h, x:x+w]
    gray = cv2.cvtColor(target, cv2.COLOR_RGB2GRAY)
    ink = candidate.display_ink
    paper = background(gray, ink)
    if not paper or np.mean(np.ptp(target, axis=2) > 24) > .02:
        return "bildbereich_unsicher", None, None
    bands = _bands(ink)
    lines = _lines(render.plain_text(text).upper(), len(bands))
    if not lines:
        return "text_passt_nicht", "Bold", None
    path = custom_fonts / "Bold.ttf" if custom_fonts else fonts / "ComicNeue-Bold.ttf"
    font = ImageFont.truetype(str(path), 128)
    glyphs = np.zeros_like(gray)
    for band, line in zip(bands, lines, strict=True):
        columns = np.flatnonzero(ink[band].any(axis=0))
        width, height = int(columns[-1]-columns[0]+1), len(band)
        if width < height*(.24 if compact else .31)*len(line) or len(line) > 48:
            return "text_passt_nicht", "Bold", None
        bbox = font.getbbox(line, stroke_width=3)
        tile = Image.new("L", (bbox[2]-bbox[0], bbox[3]-bbox[1]))
        ImageDraw.Draw(tile).text((-bbox[0], -bbox[1]), line, font=font, fill=255, stroke_width=3)
        glyphs[band, columns[0]:columns[-1]+1] = tile.resize((width, height), Image.Resampling.LANCZOS)
    if not dry_run:
        if paper == "screen":
            # Here the white rim itself sits on the screen. On rays it is
            # the underlying white paper and must not absorb a nearby rule.
            erase = cv2.dilate(ink.astype(np.uint8), _kernel(4)) > 0
            target[erase] = _screen(gray)[erase, None]
        else:
            erase = cv2.dilate(ink.astype(np.uint8), _kernel(1)) > 0
            target[erase] = 255
        stroke = cv2.dilate(glyphs, _kernel(3)).astype(np.float32)/255
        white = target*(1-stroke[..., None])+255*stroke[..., None]
        target[:] = np.rint(white*(1-glyphs[..., None]/255)).astype(np.uint8)
    return "übersetzt", "Bold", "großschrift_" + paper
