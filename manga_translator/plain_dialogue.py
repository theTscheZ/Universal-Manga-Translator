"""Independent visual cross-check of complete English lines on flat white paper."""
import os
import re
import subprocess
import unicodedata
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import baberu, bubble_lettering


@dataclass
class Paragraph:
    mask: bubble_lettering.Candidate
    patch: np.ndarray
    lines: list


def detect(rgb, *, paired=False, leading=False):
    h, w = rgb.shape[:2]
    if not (95 <= w <= 550 and 48 <= h <= 360):
        return None
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if np.mean(gray >= 245) < .68:
        return None
    # Keep art connected to the outside of the detector box out of both
    # recognition and rendering. Reject ambiguous strokes at the boundary.
    kernel = np.ones((3, 3), np.uint8)
    _, labels = cv2.connectedComponents((gray < 232).astype(np.uint8))
    edge = np.unique(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    border = np.isin(labels, edge[edge != 0])
    protected = cv2.dilate(border.astype(np.uint8), kernel, iterations=2) > 0
    letters = (gray < 155) & ~border
    if np.any(letters & protected) or not .025 <= letters.mean() <= .31:
        return None
    if np.max(np.ptp(rgb[letters], axis=1)) > 40:
        return None
    yy = np.flatnonzero(letters.any(axis=1))
    bands = np.split(yy, np.flatnonzero(np.diff(yy) > 2)+1)
    if not (2 if paired else 3) <= len(bands) <= 10:
        return None
    heights = [int(y[-1]-y[0]+1) for y in bands]
    size = int(np.median(heights))
    pitch = np.diff([int(y[0]) for y in bands])
    if (size < 10 or min(heights) < .6*size or max(heights) > 1.5*size
            or np.ptp(pitch) > .5*size or max(pitch) > 2.2*size):
        return None
    lines = []
    for band in bands:
        top, bottom = int(band[0]), int(band[-1])+1
        cols = np.flatnonzero(letters[top:bottom].any(axis=0))
        left, right = int(cols[0]), int(cols[-1])+1
        if (min(top, h-bottom, left, w-right) < 2 or right-left < (1.1 if leading else 1.5)*size
                or np.diff(cols).max(initial=0) > size or abs(left+right-w) > 2*size
                or (not leading and protected[top:bottom, left:right].any())):
            return None
        lines.append((left, top, right, bottom))
    near = cv2.dilate(letters.astype(np.uint8), kernel, iterations=2) > 0
    erase = near & ~protected & (gray < 254)
    # Isolated JPEG specks on verified white paper must not push whole
    # translated lines sideways. Never include the protected rim.
    safe = ~protected & ((gray >= 232) | erase)
    safe[:2] = safe[-2:] = safe[:, :2] = safe[:, -2:] = False
    paper = gray[~near & ~protected]
    if np.any(letters & ~erase) or not paper.size or np.percentile(paper, 10) < 251:
        return None
    return Paragraph(bubble_lettering.Candidate(letters, erase, safe.astype(np.uint8), size),
                     np.where(erase, gray, 255), lines)


def _words(text):
    return re.findall(r"[a-z]+(?:'[a-z]+)*", unicodedata.normalize("NFKC", text).casefold().replace("’", "'"))


def _witness(found, tesseract, assets):
    """Use a separate Tesseract pass as evidence, never as the transcript."""
    y, x = np.where(found.mask.letters)
    patch = Image.fromarray(found.patch[y.min():y.max()+1, x.min():x.max()+1])
    enlarged = patch.resize((patch.width*3, patch.height*3), Image.Resampling.BICUBIC)
    image = ImageOps.expand(enlarged, border=15, fill=255)
    try:
        result = subprocess.run(
            [tesseract, "stdin", "stdout", "--tessdata-dir", str(assets / "tessdata"), "-l", "eng", "--psm", "6"],
            input=cv2.imencode(".png", np.asarray(image))[1].tobytes(), capture_output=True, timeout=10,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode:
        return []
    return [s.strip() for s in result.stdout.decode("utf8", "replace").splitlines() if s.strip()]


def _vote(first, second, witness):
    """Every selected word must occur at that position in both engines."""
    expected = _words(witness)
    if not expected or any(c.isdigit() for c in witness + first + second):
        return None
    for line in (first, second):
        if _words(line) == expected:
            return line
    a, b = first.split(), second.split()
    if len(a) != len(b) or len(a) != len(expected):
        return None
    result = []
    for left, right, word in zip(a, b, expected):
        if _words(left) == [word]:
            result.append(left)
        elif _words(right) == [word]:
            result.append(right)
        else:
            return None
    return " ".join(result)


def _word_retry(image, first, second, witness, assets):
    """Resolve isolated disagreements only with independently segmented ink."""
    expected = _words(witness)
    parts = first.split()
    if not (2 <= len(expected) <= 16 and len(parts) == len(expected) == len(second.split())
            and all(len(_words(word)) == 1 for word in parts)
            and not any(c.isdigit() for c in first+second+witness)):
        return None
    cols = np.flatnonzero((np.asarray(image) < 155).any(axis=0))
    gaps = sorted(((b-a-1, a+1, b) for a, b in zip(cols, cols[1:]) if b-a > 1), reverse=True)
    count = len(expected)-1
    if len(gaps) < count or gaps[count-1][0] < max(3, image.height*.16):
        return None
    if len(gaps) > count and gaps[count][0] >= gaps[count-1][0]:
        return None
    cuts = sorted(gaps[:count], key=lambda g: g[1])
    starts = [0]+[int(g[2]) for g in cuts]
    ends = [int(g[1]) for g in cuts]+[image.width]
    missing = [i for i, word in enumerate(expected) if _words(parts[i]) != [word]]
    if not 1 <= len(missing) <= 2:
        return None
    for i in missing:
        crop = image.crop((starts[i], 0, ends[i], image.height))
        read = baberu.read(ImageOps.expand(crop, border=4, fill=255), assets).strip()
        if _words(read) != [expected[i]] or not re.fullmatch(r"[a-zA-Z'’]+", read):
            return None
        parts[i] = re.sub(r"[a-zA-Z'’]+", lambda _: read, parts[i], count=1)
    return _vote(" ".join(parts), second, witness)


def joined_block(pixels, records, index):
    """A detector paragraph plus a separately detected, centered final line."""
    if index < 1:
        return None
    head, tail = records[index-1:index+1]
    if (head.get("detector") != "koharu" or head.get("glyph_mask")
            or tail.get("glyph_mask") != "floating" or head.get("panel") != tail.get("panel")
            or any(r["status"] != "offen" or not r.get("text_confirmed")
                   or any(r.get(k) for k in ("vertical", "sound_effect", "region_slice", "position_warning",
                                              "contact_dialogue"))
                   or r.get("baberu_recheck_status") == "kein_konsens" for r in (head, tail))):
        return None
    x, y, w, h = head["box"]
    a, b, u, v = tail["box"]
    if not (x <= a and a+u <= x+w and y < b <= y+h < b+v/2):
        return None
    bottom = b+v
    for other in records:
        if other is head or other is tail or other["status"] != "offen":
            continue
        l, t, width, height = other["box"]
        if l < x+w and l+width > x and t < bottom and t+height > y:
            return None
    block = detect(pixels[y:bottom, x:x+w])
    if not block:
        return None
    l, t, r, end = block.lines[-1]
    if (not a <= x+l < x+r <= a+u or y+t < b or y+end <= y+h
            or block.lines[-2][3] > h or y+block.lines[-2][3] > b+v*.25):
        return None
    return [x, y, w, bottom-y], block


def _join_fragments(pixels, records, assets, tesseract):
    for i in range(len(records)-1, 0, -1):
        joined = joined_block(pixels, records, i)
        if not joined:
            continue
        box, block = joined
        head, tail = records[i-1:i+1]
        if head.get("corrected") or tail.get("corrected"):
            continue
        previous = head["original"]+" "+tail["original"]
        if any(c.isdigit() for c in previous):
            continue
        text = confirm(block, previous, assets, tesseract, verified=False)
        if not text or SequenceMatcher(None, " ".join(_words(previous)), " ".join(_words(text))).ratio() < .8:
            continue
        records[i-1:i+1] = [dict(box=box, panel=head.get("panel"), original=text, status="offen",
                                  reader="baberu", detector="koharu", glyph_mask="plain_paragraph",
                                  text_confirmed=True, baberu_first_pass=previous, baberu_recheck_status="bestätigt",
                                  reason="Zusammengehörige Zeilen mit Baberu und Tesseract geprüft")]



def _halves(image, expected, assets):
    """Retry long, crowded lines at a central word gap."""
    words = _words(expected)
    if len(words) < 5 or image.width < 10*image.height:
        return None
    cols = np.flatnonzero((np.asarray(image) < 155).any(axis=0))
    gaps = [(b-a, a, b) for a, b in zip(cols, cols[1:])
            if image.width*.28 < a < image.width*.72 and b-a >= image.height*.22]
    for _, a, b in sorted(gaps, reverse=True)[:2]:
        parts = []
        for left, right in ((0, int(a+1)), (int(b), image.width)):
            part = image.crop((left, 0, right, image.height))
            value = baberu.read(ImageOps.expand(part, border=5, fill=255), assets).strip()
            if not _words(value) or any(c.isdigit() for c in value):
                break
            parts.append(value)
        if len(parts) == 2 and _words(" ".join(parts)) == words:
            return " ".join(parts)


def _paragraph_boxes(rgb):
    """Locate aligned blocks of complete lines inside one disputed region."""
    h, w = rgb.shape[:2]
    if not (120 <= w <= 850 and 70 <= h <= 480):
        return []
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    _, labels = cv2.connectedComponents((gray < 232).astype(np.uint8))
    edge = np.unique(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    ink = (gray < 155) & ~np.isin(labels, edge)
    ys = np.flatnonzero(ink.any(axis=1))
    groups = [[]]
    for band in np.split(ys, np.flatnonzero(np.diff(ys) > 2)+1):
        if not len(band):
            continue
        xs = np.flatnonzero(ink[band].any(axis=0))
        left, right = int(xs[0]), int(xs[-1])+1
        top, bottom = int(band[0]), int(band[-1])+1
        size = bottom-top
        if size < 6 and right-left < 8:
            continue
        if size < 10 or right-left < 1.5*size:
            return []
        if groups[-1]:
            a, _, b, last = groups[-1][-1]
            if abs(a+b-left-right) > 3*size:
                groups.append([])
            elif top-last > 1.2*size:
                return []
        groups[-1].append((left, top, right, bottom))
    if len(groups) > 2 or any(len(group) < 3 for group in groups):
        return []
    boxes = []
    for group in groups:
        size = int(np.median([b-t for l, t, r, b in group]))
        dx, dy = round(size*.45), round(size*.27)
        x, y = max(0, min(line[0] for line in group)-dx), max(0, group[0][1]-dy)
        r, b = min(w, max(line[2] for line in group)+dx), min(h, group[-1][3]+dy)
        if boxes and boxes[-1][3] > y:
            return []
        block = detect(rgb[y:b, x:r])
        if not block or len(block.lines) != len(group):
            return []
        boxes.append((x, y, r, b, block))
    return boxes


def _side_blocks(rgb):
    """Split staggered columns only at a completely clear gutter."""
    h, w = rgb.shape[:2]
    if not (160 <= w <= 850 and 70 <= h <= 480):
        return []
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    _, labels = cv2.connectedComponents((gray < 232).astype(np.uint8))
    edge = np.unique(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    ink = (gray < 155) & ~np.isin(labels, edge)
    cols = np.flatnonzero(ink.any(axis=0))
    gaps = [(b-a, a, b) for a, b in zip(cols, cols[1:]) if b-a >= 10 and a > .22*w and b < .78*w]
    if not gaps:
        return []
    _, a, b = max(gaps)
    split = int((a+b)//2)
    result = []
    for left, right in ((0, split), (split, w)):
        ys, xs = np.where(ink[:, left:right])
        x, y = max(left, left+int(xs.min())-9), max(0, int(ys.min())-7)
        r, bottom = min(right, left+int(xs.max())+10), min(h, int(ys.max())+8)
        block = detect(rgb[y:bottom, x:r], paired=True)
        if not block:
            return []
        result.append((x, y, r, bottom, block))
    first, second = result
    if abs(first[1]-second[1]) < min(first[4].mask.height, second[4].mask.height):
        return []
    return sorted(result, key=lambda item: item[1])


def _dense_fragment(gray, box):
    """Small isolated proposal surrounded by a much larger field of print."""
    x, y, w, h = box
    if w > 3*h or h > 90:
        return False
    crop = gray[max(0, y-130):y+h+130, max(0, x-200):x+w+200]
    if np.mean(crop > 190) < .6:
        return False
    stats = cv2.connectedComponentsWithStats((crop < 145).astype(np.uint8))[2][1:]
    glyphs = stats[(stats[:, 3] >= 5) & (stats[:, 3] <= 24) & (stats[:, 2] <= 32)]
    if len(glyphs) < 150:
        return False
    # Require small letter components across many rows on both axes.
    bins = np.histogram2d(glyphs[:, 1], glyphs[:, 0], bins=(6, 4), range=((0, crop.shape[0]), (0, crop.shape[1])))[0]
    return np.count_nonzero(bins >= 4) >= 16 or np.all((bins >= 10).sum(axis=1) >= 2)


def _protect_fragments(pixels, records):
    small = [r for r in records if r["status"] == "offen" and r.get("glyph_mask") in ("floating", "outline")]
    if not small:
        return
    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    for row in small:
        x, y, w, h = row["box"]
        reason = None
        if _dense_fragment(gray, row["box"]):
            reason = "Einzelfragment in dichtem Kleindruck"
        elif row["glyph_mask"] == "outline" and any(
                other is not row and other["glyph_mask"] == "outline" and abs(y-b) < .3*h
                and min(abs(x+w-a), abs(a+u-x)) < .3*h for other in small for a,b,u,v in [other["box"]]):
            # Only block if the same baseline visibly continues outside the recognized group.
            group = [r["box"] for r in small if r["glyph_mask"] == "outline" and abs(r["box"][1]-y) < .3*h]
            l, r = min(a for a,b,u,v in group), max(a+u for a,b,u,v in group)
            for strip in (gray[y:y+h, max(0,l-2*h):l], gray[y:y+h, r:r+2*h]):
                if strip.size and np.mean(strip>230) > .62 and np.sum((strip<130).any(axis=0)) > .65*h:
                    reason = "Unvollständige Schriftzeile neben weiteren Buchstaben"
        if reason:
            row.update(status="ocr_unsicher", reason=reason)
            row.pop("text_confirmed", None)



def _recover_blocks(pixels, records, assets, tesseract):
    for i in range(len(records)-1, -1, -1):
        row = records[i]
        if (row["status"] != "ocr_unsicher" or row.get("baberu_recheck_status") != "kein_konsens"
                or row.get("detector") not in (None, "koharu") or len(_words(row.get("original", ""))) < 5
                or any(c.isdigit() for c in row.get("original", ""))
                or any(row.get(k) for k in ("vertical", "sound_effect", "glyph_mask", "position_warning",
                                            "region_slice", "contact_dialogue", "corrected"))):
            continue
        x, y, w, h = row["box"]
        crop = pixels[y:y+h, x:x+w]
        if row.get("detector") and detect(crop):
            continue
        blocks = _paragraph_boxes(crop)
        side_by_side = not blocks
        if side_by_side:
            blocks = _side_blocks(crop)
        if not blocks:
            continue
        recovered = []
        for l, t, r, b, block in blocks:
            # Detector rectangles can overlap in the blank space between balloons.
            # Require a full horizontal separator before accepting an overlap.
            overlaps = [(c+v-y, max(l,a-x), min(r,a+u-x)) for other in records if other["status"] == "offen"
                        for a, c, u, v in [other["box"]] if min(x+r, a+u) > max(x+l, a)
                        and min(y+b, c+v) > max(y+t, c)]
            if overlaps:
                top = t + block.lines[0][1]
                if max(overlaps)[0] > top + block.mask.height//2 or t < 2:
                    break
                if any(np.any(crop[t-2:t+2, left:right].min(axis=2) < 155) for _, left, right in overlaps):
                    break
            text = confirm(block, "", assets, tesseract, verified=False)
            if not text and len(blocks) == 2:
                # Straighten italic strokes for the independent reader only.
                height, width = block.patch.shape
                straight = cv2.warpAffine(block.patch, np.float32([[1, .2, -.1*height], [0, 1, 0]]),
                                           (width, height), borderValue=255)
                witness = _witness(replace(block, patch=straight), tesseract, assets)
                text = confirm(block, "", assets, tesseract, verified=False, witness=witness)
            if not text:
                break
            recovered.append(dict(box=[x+l, y+t, r-l, b-t], status="offen", reader="baberu",
                                  original=text, panel=row.get("panel"), glyph_mask="plain_paragraph",
                                  text_confirmed=True, baberu_recheck_status="bestätigt",
                                  reason="Vollständige Zeilen nach Ausrichtung getrennt und gegengeprüft"))
        else:
            if side_by_side:
                if _words(" ".join(r["original"] for r in recovered)) != _words(row["original"]):
                    continue
                for item in recovered:
                    item["paired_paragraph"] = True
            records[i:i+1] = recovered



def confirm(found, original, assets, tesseract, *, verified, witness=None):
    if witness is None:
        witness = _witness(found, tesseract, assets)
    if len(witness) != len(found.lines) or any(c.isdigit() for c in " ".join(witness)):
        return None
    if verified and _words(original) == _words(" ".join(witness)):
        return original
    lines = []
    for (l, t, r, b), expected in zip(found.lines, witness):
        image = Image.fromarray(found.patch[t:b, l:r])

        def read(pad):
            return " ".join(baberu.read(ImageOps.expand(image, border=pad, fill=255), assets).split())

        first = read(4)
        second = read(8) if _words(first) != _words(expected) else ""
        line = _vote(first, second, expected) or _word_retry(image, first, second, expected, assets)
        if not line and not any(c.isdigit() for c in first+second):
            line = _halves(image, expected, assets)
        if not line or not re.fullmatch(r"[a-zA-Z ,.!?*'’…:“”;/\"-]+", line):
            return None
        lines.append(line)
    return " ".join(lines)


def _fill_line_gaps(pixels, records, assets, tesseract):
    """Check isolated short line boxes between vertically adjacent balloons."""
    for i in range(len(records)-2, 0, -1):
        row = records[i]
        if (row["status"] != "offen" or row.get("detector") != "koharu"
                or row.get("glyph_mask") or not row.get("reading") or row.get("panel") is None):
            continue
        x, y, w, h = row["box"]
        if not (20 <= h <= 55 and 4*h <= w <= 500):
            continue
        start = i
        prior = records[i-1]
        a, b, u, v = prior["box"]
        if (i >= 2 and prior.get("glyph_mask") == "floating" and x <= a and a+u <= x+w
                and b < y <= b+v and abs(2*a+u-2*x-w) < h):
            start -= 1
        if start == 0:
            continue
        group = records[start:i+1]
        if any(not r.get("text_confirmed") or r["status"] != "offen" or r.get("panel") != row["panel"]
               or any(r.get(k) for k in ("vertical", "sound_effect", "corrected", "position_warning",
                                            "region_slice", "contact_dialogue")) for r in group):
            continue
        upper, lower = records[start-1], records[i+1]
        if any(r["status"] != "offen" or r.get("panel") != row["panel"]
               or r["box"][0] >= x+w or sum(r["box"][::2]) <= x for r in (upper, lower)):
            continue
        top = sum(upper["box"][1::2])
        bottom = lower["box"][1]
        if not (0 <= group[0]["box"][1]-top <= 1.6*h and 0 <= bottom-y-h <= 1.6*h
                and 2.4*h <= bottom-top <= 4*h):
            continue
        if any(j < start or j > i for j, other in enumerate(records)
               for l, t, width, height in [other["box"]]
               if other["status"] == "offen" and l < x+w and l+width > x and t < bottom and t+height > top):
            continue
        block = detect(pixels[top:bottom, x:x+w])
        if not block or len(block.lines) <= len(group):
            continue
        # A newly read block must include the known lines at their actual positions.
        witness = _witness(block, tesseract, assets)
        if len(witness) != len(block.lines):
            continue
        aligned = True
        for part in group:
            _, t, _, height = part["box"]
            matching = [line for line, (_, a, _, b) in zip(witness, block.lines)
                        if t <= top+(a+b)/2 < t+height]
            if len(matching) != 1 or SequenceMatcher(None, _words(part["original"]),
                                                    _words(matching[0])).ratio() < .6:
                aligned = False
                break
        if not aligned:
            continue
        text = confirm(block, "", assets, tesseract, verified=False, witness=witness)
        if text:
            records[start:i+1] = [dict(box=[x, top, w, bottom-top], original=text, status="offen",
                                      panel=row["panel"], reader="baberu", glyph_mask="plain_paragraph",
                                      text_confirmed=True, baberu_recheck_status="bestätigt",
                                      reason="Fehlende Zeilen zwischen benachbarten Blasen ergänzt")]



def _leading_shout(pixels, records, row, assets, tesseract):
    """Recover a short first line missed by a single-line text detector."""
    if (row.get("detector") != "koharu" or row["status"] != "offen" or not row.get("text_confirmed")
            or any(row.get(k) for k in ("vertical", "sound_effect", "glyph_mask", "position_warning",
                                         "contact_dialogue", "region_slice", "corrected"))
            or not 1 <= len(_words(row["original"])) <= 5):
        return
    x, y, w, h = row["box"]
    if not (24 <= h <= 90 and 2.5*h <= w <= 500 and y >= h):
        return
    if any(other is not row and other["status"] == "offen" and x < a+u and a < x+w
           and y-h < b+v and b < y+h for other in records for a,b,u,v in [other["box"]]):
        return
    # The upper row must be outside the old box, with clear paper between
    # both lines. Corner artwork is excluded by the connected rim mask.
    block = detect(pixels[y-h:y+h, x:x+w], paired=True, leading=True)
    if not block or len(block.lines) != 2:
        return
    (l,t,r,b), (left,top,right,bottom) = block.lines
    if not (b <= h < top and r-l < .8*(right-left)
            and block.mask.safe[b:top, l:r].all()):
        return
    witness = _witness(block, tesseract, assets)
    if len(witness) != 2 or _words(witness[1]) != _words(row["original"]):
        return
    patch = Image.fromarray(block.patch[t:b, l:r])
    first = baberu.read(ImageOps.expand(patch, border=4, fill=255), assets).strip()
    if (not re.fullmatch(r"[a-zA-Z]{1,8}(?:[!?]+|\.{2,}|…)", first)
            or unicodedata.normalize("NFKC", first).casefold() != unicodedata.normalize("NFKC", witness[0]).casefold()):
        return
    row.pop("reading", None)
    row.update(original=first+" "+row["original"], box=[x, y-h, w, 2*h], leading_shout=True,
               glyph_mask="plain_paragraph", paired_paragraph=True,
               reason="Kurze erste Zeile im selben Blaseninneren zweimal bestätigt")



def rim_paragraph(rgb):
    """Estimate the inner wall between white line gaps of a compact grayscale paragraph."""
    h, w = rgb.shape[:2]
    if not (60 <= w <= 270 and 60 <= h <= 320 and .45*w <= h <= 2*w):
        return None
    if np.max(np.ptp(rgb, axis=2)) > 24:
        return None
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if np.mean(gray >= 245) < .55:
        return None
    # Dark cores give the line rhythm even if antialiased letters touch the wall.
    _, labels = cv2.connectedComponents((gray < 110).astype(np.uint8))
    edge = np.unique(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    core = (gray < 110) & ~np.isin(labels, edge)
    yy = np.flatnonzero(core[:, w//4:-w//4].any(1))
    bands = np.split(yy, np.flatnonzero(np.diff(yy) > 2)+1)
    if not 4 <= len(bands) <= 10:
        return None
    heights = [int(y[-1]-y[0]+1) for y in bands]
    size = int(np.median(heights))
    pitch = np.diff([int(y[0]) for y in bands])
    if (size < 8 or min(heights) < .65*size or max(heights) > 1.4*size
            or np.ptp(pitch) > .5*size or max(pitch) > 2.2*size):
        return None
    def wall(half, rows):
        return min(np.flatnonzero(half[j, :w//2] < 190).max(initial=-1)+1 for j in rows)

    inside = np.zeros_like(core)
    lines = []
    for band in bands:
        t, b = int(band[0]), int(band[-1])+1
        if t < 4 or b+4 > h:
            return None
        for half, view in ((gray, inside), (gray[:, ::-1], inside[:, ::-1])):
            a, z = wall(half, range(t-3, t-1)), wall(half, range(b+1, b+3))
            if max(a, z) > w*.34 or abs(a-z) > 2*size:
                return None
            bound = np.rint(np.linspace(a, z, b-t+4)).astype(int)
            view[t-2:b+2, :w//2] = np.arange(w//2) >= bound[:, None]
        if w % 2:
            inside[t-2:b+2, w//2] = True
        centers = np.flatnonzero(core[t:b].any(0))
        centers = max(np.split(centers, np.flatnonzero(np.diff(centers) > size)+1), key=len)
        inside[t-2:b+2, :max(0, centers[0]-size)] = False
        inside[t-2:b+2, centers[-1]+size:] = False
        strip = inside[t-2:b+2]
        _, parts = cv2.connectedComponents(((gray[t-2:b+2] < 225) & strip).astype(np.uint8))
        seeds = core[t-2:b+2] & strip
        # Only clusters anchored in the detached text cores may reach the wall.
        selected = np.isin(parts, np.unique(parts[seeds]))
        strip &= cv2.dilate(selected.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        ink = (gray < 155) & inside
        cols = np.flatnonzero(ink[t-1:b+1].any(0))
        if (len(cols) < size or abs(int(cols[0]+cols[-1])-w) > 2*size
                or np.diff(cols).max(initial=0) > size):
            return None
        lines.append((int(cols[0]), t-1, int(cols[-1])+1, b+1))
    letters = inside & (gray < 155)
    if np.count_nonzero(core & ~inside) > 3*size:
        return None
    near = cv2.dilate(letters.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    erase = near & inside & (gray < 254)
    # A single light JPEG speck must not shift a whole line sideways.
    safe = ((gray >= 232) | erase).astype(np.uint8)
    specks = cv2.filter2D(1-safe, -1, np.ones((3, 3), np.uint8))
    safe[(gray >= 200) & (specks == 1)] = 1
    safe = cv2.erode(safe, np.ones((3, 3), np.uint8))
    safe[:2] = safe[-2:] = safe[:, :2] = safe[:, -2:] = 0
    _, areas = cv2.connectedComponents(safe)
    center = areas[h//2, w//2]
    if not center:
        return None
    safe[areas != center] = 0
    return Paragraph(bubble_lettering.Candidate(letters, erase, safe, size), np.where(erase, gray, 255), lines)


def incomplete_positions(pixels, row):
    """Catch missing clusters before a partial erasure, including on old checkpoints."""
    reading = row.get("reading")
    if (not reading or not row.get("text_confirmed") or reading.get("language") != "en"
            or any(row.get(k) for k in ("vertical", "glyph_mask", "corrected", "region_slice",
                                        "contact_dialogue", "sound_effect", "rim_verified"))):
        return False
    x, y, w, h = row["box"]
    block = rim_paragraph(pixels[y:y+h, x:x+w])
    if not block:
        return False
    covered = np.zeros_like(block.mask.letters)
    for l, t, width, height in reading.get("words") or ():
        covered[max(0, t-2):max(0, t+height+2), max(0, l-2):max(0, l+width+2)] = True
    for l, t, r, b in block.lines:
        ink = block.mask.letters[t:b, l:r]
        missing = np.count_nonzero(ink & ~covered[t:b, l:r])
        if missing >= max(.25*ink.sum(), .65*block.mask.height**2):
            return True
    return False


def _missing_initial(block, witness, row, assets):
    """Recover one omitted line-initial letter, anchored by the rest of the paragraph."""
    original = row["original"]
    tokens = list(re.finditer(r"[A-Za-z]+(?:['’][A-Za-z]+)*", original))
    lines = [_words(line) for line in witness]
    expected = [word for line in lines for word in line]
    actual = _words(original)
    if len(tokens) != len(actual) or len(actual) != len(expected) or not all(lines):
        return False
    differences = [i for i, pair in enumerate(zip(actual, expected)) if pair[0] != pair[1]]
    if len(differences) != 1:
        return False
    index = differences[0]
    if len(actual[index]) < 3 or expected[index][1:] != actual[index]:
        return False
    offset = 0
    for words, (l, t, r, b) in zip(lines, block.lines):
        if offset == index:
            starts = [x for x, y, w, h in row["reading"].get("words", ()) if t <= y+h/2 < b]
            if not starts or not .42*block.mask.height <= min(starts)-l <= 1.6*block.mask.height:
                return False
            image = Image.fromarray(block.patch[t:b, l:r])
            read = baberu.read(ImageOps.expand(image, border=4, fill=255), assets).strip()
            if _words(read) != words or not read[:1].isalpha():
                row.update(status="ocr_unsicher", text_confirmed=False,
                           reason="Zusätzliche Tinte am Zeilenanfang nicht eindeutig lesbar")
                return True
            pos = tokens[index].start()
            row.pop("reading", None)
            row.update(original=original[:pos]+read[0]+original[pos:], glyph_mask="rim_paragraph",
                       baberu_first_pass=original, baberu_retry="Zeilenanfang",
                       reason="Fehlender Anfangsbuchstabe in der vollständigen Bildzeile bestätigt")
            return True
        offset += len(words)
    return False


def _review_rim(crop, row, assets, tesseract):
    block = rim_paragraph(crop)
    if not block:
        return
    witness = _witness(block, tesseract, assets)
    if len(witness) != len(block.lines):
        return
    original = row["original"]
    if _words(original) == _words(" ".join(witness)) and not any(c.isdigit() for line in witness for c in line):
        row["rim_verified"] = True
        return
    if _missing_initial(block, witness, row, assets):
        return
    # A hyphen followed by a missing line start can pass two identical paragraph reads.
    # Require the known prefix and suffix, and independent agreement on the entire new line.
    matches = list(re.finditer(r"(?<=[a-zA-Z])-\s+", original))
    if len(matches) != 1 or not row["reading"].get("words"):
        return
    match = matches[0]

    def read(bounds):
        x0, y0, x1, y1 = bounds
        image = Image.fromarray(block.patch[y0:y1, x0:x1])
        return baberu.read(ImageOps.expand(image, border=4, fill=255), assets).strip()

    for index in range(1, len(witness)):
        if not witness[index-1].endswith("-") or len(_words(witness[index])) < 2:
            continue
        after = _words(" ".join(witness[index:]))
        if _words(original[match.end():]) != after[1:]:
            continue
        l, t, r, b = block.lines[index]
        words = row["reading"]["words"]
        if any(x < l+block.mask.height and y < b and y+h > t for x, y, w, h in words):
            continue
        line = read(block.lines[index])
        prefix = " ".join(read(bounds) for bounds in block.lines[:index])
        if (_words(line) != _words(witness[index]) or not line.split()[0].isascii()
                or not line.split()[0].isalpha() or _words(prefix) != _words(original[:match.start()])):
            row.update(status="ocr_unsicher", text_confirmed=False,
                       reason="Unbestätigter Zeilenanfang nach Trennstrich")
            return
        row.pop("reading", None)
        row.pop("emphasis", None)
        row.update(original=original[:match.start()]+line.split()[0]+" "+original[match.end():],
                   glyph_mask="rim_paragraph", baberu_first_pass=original,
                   baberu_retry="Zeilenanfang", reason="Fehlender Wortteil durch zwei Bildlesungen bestätigt")
        return


def review(pixels, records, assets, tesseract):
    _recover_blocks(pixels, records, assets, tesseract)
    _protect_fragments(pixels, records)
    for row in records:
        if (row.get("detector") == "koharu" and row["status"] == "offen" and row.get("text_confirmed")
                and row.get("reading") and not any(row.get(k) for k in (
                    "position_warning", "sound_effect", "glyph_mask", "contact_dialogue", "region_slice", "vertical"))
                and len(_words(row.get("original", ""))) >= 5):
            x, y, w, h = row["box"]
            if 48 <= h <= 110 and w >= 2*h:
                block = detect(pixels[y:y+h, x:x+w], paired=True)
                if block and len(block.lines) == 2:
                    witness = _witness(block, tesseract, assets)
                    if len(witness) == 2 and _words(" ".join(witness)) == _words(row["original"]):
                        row["plain_pair_verified"] = True
    _join_fragments(pixels, records, assets, tesseract)
    _fill_line_gaps(pixels, records, assets, tesseract)
    for row in records:
        _leading_shout(pixels, records, row, assets, tesseract)
        original = row.get("original") or ""
        verified = row["status"] == "offen" and row.get("text_confirmed") and bool(row.get("reading"))
        disputed = row["status"] == "ocr_unsicher" and row.get("baberu_recheck_status") == "kein_konsens"
        if (not (verified or disputed) or row.get("vertical") or row.get("corrected")
                or row.get("glyph_mask") or row.get("sound_effect") or row.get("region_slice")
                or row.get("position_warning") or row.get("contact_dialogue")
                or len(_words(original)) < 5 or any(c.isdigit() for c in original)):
            continue
        x, y, w, h = row["box"]
        crop = pixels[y:y+h, x:x+w]
        if verified and not np.any(np.ptp(crop, axis=2) > 24):
            if (row.get("detector") == "koharu" or row.get("baberu_retry")
                    or not row.get("detector")) and not any(
                    other is not row and other["status"] == "offen"
                    and max(0, min(x+w, l+u)-max(x, l)) * max(0, min(y+h, t+v)-max(y, t)) > .2*w*h
                    for other in records for l, t, u, v in [other["box"]]):
                _review_rim(crop, row, assets, tesseract)
            continue
        if row.get("detector") != "koharu":
            continue
        # A second detector may already own part of the paragraph. Do not
        # replace across another released balloon, even with matching words.
        if any(other is not row and other["status"] == "offen"
               and max(0, min(x+w, l+u)-max(x, l)) * max(0, min(y+h, t+v)-max(y, t)) > .2*min(w*h, u*v)
               for other in records for l, t, u, v in [other["box"]]):
            continue
        found = detect(crop)
        if not found:
            continue
        text = confirm(found, original, assets, tesseract, verified=verified)
        if not text or SequenceMatcher(None, " ".join(_words(original)), " ".join(_words(text))).ratio() < .72:
            continue
        if verified and text == original:
            row["plain_verified"] = True
            continue
        row.pop("reading", None)
        row.pop("emphasis", None)
        row.update(original=text, baberu_first_pass=original, status="offen", glyph_mask="plain_paragraph",
                   text_confirmed=True, baberu_recheck_status="bestätigt", baberu_retry="Zeilen und Tesseract",
                   reason="Baberu-Zeilen mit unabhängiger Tesseract-Lesung abgeglichen")
