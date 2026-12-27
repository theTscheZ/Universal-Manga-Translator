"""Recover small print on white paper from overlapping word groups."""

import re
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import baberu, render
from .footer_lettering import Candidate


def detect(rgb, box, *, paragraph_row=False):
    x, y, w, h = box
    crop = rgb[y:y+h, x:x+w]
    if min(x, y) < 0 or crop.shape[:2] != (h, w) or w < 220 or not 19 <= h <= 48:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    ink = gray < 155
    left, top, width, size = cv2.boundingRect(ink.astype(np.uint8))
    if (not 10 <= size <= 24 or width < max((.52 if paragraph_row else .78)*w, 18*size)
            or min(left, w-left-width) < 4 or min(top, h-top-size) < (2 if paragraph_row else 4)
            or not .13 <= ink.sum()/(width*size) <= .45):
        return None
    # A grey screen or a faint stroke in the white margin is not blank paper.
    near = cv2.dilate(ink.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    if np.min(crop[~near]) < 227 or np.median(gray[~near]) < 250 or np.ptp(crop, axis=2).max() > 12:
        return None
    cols = np.flatnonzero(ink.any(axis=0))
    groups = np.split(cols, np.flatnonzero(np.diff(cols) > .53*size)+1)
    if not 7 <= len(groups) <= 18:
        return None
    words = [(int(g[0]), int(g[-1])+1) for g in groups]
    if any(b-a > 8*size or ink[:, a:b].any(axis=1).sum() < .5*size for a, b in words):
        return None
    if any(c-b > 1.35*size for (_, b), (c, _) in zip(words, words[1:])):
        return None
    return Candidate(tuple(box), gray, ink, words, (top, top+size))


def paragraph(rgb, box):
    x, y, w, h = box
    crop = rgb[y:y+h, x:x+w]
    if min(x, y) < 0 or crop.shape[:2] != (h, w) or not (36 <= h <= 125 and w >= 6*h):
        return None
    ink = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) < 155
    rows = np.flatnonzero(ink.any(axis=1))
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > 1)+1)
    if not 2 <= len(bands) <= 5 or min(rows[0], h-1-rows[-1]) < 4:
        return None
    sizes = [len(b) for b in bands]
    gaps = [b[0]-a[-1]-1 for a, b in zip(bands, bands[1:])]
    if min(gaps) < 4 or max(gaps) > min(sizes) or max(sizes) > min(sizes)*1.3:
        return None
    cuts = [0, *(int(a[-1]+1+gap//2) for a, gap in zip(bands, gaps)), h]
    lines = []
    for top, end in zip(cuts, cuts[1:]):
        line = detect(rgb, (x, y+top, w, end-top), paragraph_row=True)
        if not line or (lines and abs(line.words[0][0]-lines[0].words[0][0]) > min(sizes)*.5):
            return None
        lines.append(line)
    return lines


def _terminal_quote(found, index):
    start, end = found.words[index]
    top, bottom = found.rows
    word = found.ink[top:bottom, start:end]
    _, tags, stats, _ = cv2.connectedComponentsWithStats(word.astype(np.uint8))
    label = tags[:, -1].max()
    x, y, w, h, area = stats[label]
    return y+h <= .45*len(word) and w <= .35*len(word) and area >= 3


def read(found, assets, *, short_groups=False):
    def agree(i, j):
        a, b = found.words[i][0], found.words[j-1][1]
        rows = np.flatnonzero(found.ink[:, a:b].any(axis=1))
        crop = Image.fromarray(found.image[rows[0]:rows[-1]+1, a:b]).convert("RGB")
        first = None
        for pad in (6, 9):
            raw = baberu.read(ImageOps.expand(crop, border=pad, fill="white"), assets)
            tokens = unicodedata.normalize("NFKC", raw).split()
            if len(tokens) != j-i or (first and tokens != first):
                return None
            first = tokens
        return first

    count = len(found.words)
    # Keep both ends in context, with at least one shared word across every seam.
    result = []
    if short_groups:
        while len(result) < count:
            i = max(0, len(result)-1)
            # A narrow initial may split into its own token. Shift the context
            # left before trying a shorter pair. Never skip an unverified seam.
            for start, end in ((i, i+3), (i-1, i+2), (i, i+2)):
                if start < 0 or end > count:
                    continue
                group = agree(start, end)
                if not group or group[:len(result)-start] != result[start:]:
                    continue
                if any(_terminal_quote(found, j) != token.endswith(("'", "’"))
                       for j, token in enumerate(group, start)):
                    continue
                result[start:] = group
                break
            else:
                return None
    else:
        windows = [(i, i+4) for i in range(0, count-4, 3)]
        # Keep the last group short so punctuation on a trailing value stays legible.
        if windows[-1][1] == count-3:
            windows.append((count-5, count-2))
        windows.append((count-3, count))
        for start, end in windows:
            group = agree(start, end)
            overlap = len(result)-start
            if not group or group[:overlap] != result[start:]:
                return None
            result.extend(group[overlap:])
    for i, word in enumerate(result):
        if (re.fullmatch(r"[A-Za-z]+(?:['’][A-Za-z]+)?[.,!?]?", word)
                or (short_groups and re.fullmatch(r"[A-Za-z]+['’]", word))):
            continue
        if not re.fullmatch(r"[0-9]+(?:[~–-][0-9]+)?[.,]?", word) or agree(i, i+1) != [word]:
            return None
    return " ".join(result) if sum(w[0].isalpha() for w in result) >= 5 else None


def recover(rgb, records, assets):
    for parent in list(records):
        x, y, w, h = parent["box"]
        if not (parent.get("baberu_recheck_status") == "kein_konsens" and 36 <= h <= 125 and w >= 6*h):
            continue
        if (parent.get("status") == "ocr_unsicher" and not parent.get("sound_effect")
                and not parent.get("vertical") and (lines := paragraph(rgb, parent["box"]))):
            parts = []
            for line in lines:
                text = read(line, assets, short_groups=True)
                if not text:
                    break
                parts.append(text)
            else:
                parent.setdefault("baberu_first_pass", parent.get("original", ""))
                parent.update(original=" ".join(parts), text_confirmed=True, status="offen",
                              glyph_mask="small_paragraph", baberu_recheck_status="bestätigt",
                              reason="Alle Kleindruckzeilen in überlappenden Gruppen bestätigt")
        start = y+h
        strip = rgb[start:start+h, x:x+w]
        rows = np.flatnonzero((strip < 155).any(axis=(1, 2)))
        if not len(rows) or not 5 <= rows[0] <= .65*h:
            continue
        band = np.split(rows, np.flatnonzero(np.diff(rows) > 1)+1)[0]
        box = (x, start+int(band[0])-5, w, len(band)+10)
        if any(a < x+w and a+u > x and b < box[1]+box[3] and b+v > box[1]
               for a, b, u, v in (r["box"] for r in records)):
            continue
        found = detect(rgb, box)
        if found is None:
            continue
        text = read(found, assets)
        record = dict(box=list(box), reader="baberu", status="ocr_unsicher",
                      reason="Kleindruck oder Zahlen nicht übereinstimmend gelesen")
        if text:
            record.update(original=text, text_confirmed=True, status="offen", glyph_mask="small_print",
                          reason="Überlappende Wortgruppen und enthaltene Zahlen bestätigt")
        records.insert(records.index(parent)+1, record)


def replace(rgb, found, text, fonts, *, custom_fonts=None, dry_run=False, compact=False):
    lines = found if isinstance(found, list) else [found]
    x, y, w, _ = lines[0].box
    h = sum(line.box[3] for line in lines)
    if len(lines) > 1:
        found = Candidate((x, y, w, h), None, np.vstack([line.ink for line in lines]), (), ())
    font = custom_fonts / "Bold.ttf" if custom_fonts else fonts / "ComicNeue-Bold.ttf"
    size = int(np.median([line.rows[1]-line.rows[0] for line in lines]))
    safe = np.zeros((h, w), np.uint8)
    left = lines[0].words[0][0]
    safe[2:-2, left-2:-3] = 1
    layout = render._layout(render._words(text), safe, (font, font), round(1.3*size),
                            min_size=max(10, round(.9*size)), min_lines=len(lines))
    if not layout or len(layout) != len(lines):
        return "text_passt_nicht", "Bold", None
    lettering = np.zeros((h, w), np.uint8)
    for line, placement in zip(lines, layout):
        glyphs = Image.new("L", (w, h))
        render._draw_lines(ImageDraw.Draw(glyphs), [placement], 255)
        bounds = glyphs.getbbox()
        if not bounds or left+bounds[2]-bounds[0] > w-2:
            return "text_passt_nicht", "Bold", None
        row = np.asarray(glyphs.crop(bounds))
        offset = line.box[1]-y
        room = line.box[3]-row.shape[0]
        if room < 2:
            return "text_passt_nicht", "Bold", None
        top = offset+min(room-1, max(1, (sum(line.rows)-row.shape[0])//2))
        lettering[top:top+row.shape[0], left:left+row.shape[1]] = row
    if not dry_run:
        target = rgb[y:y+h, x:x+w]
        erase = cv2.dilate(found.ink.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        target[erase] = 255
        target[lettering > 0] = 255-lettering[lettering > 0, None]
    return "übersetzt", "Bold", "kleindruck_glyphenmaske"
