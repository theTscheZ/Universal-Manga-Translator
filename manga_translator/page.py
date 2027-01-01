"""Recognize and typeset an individual page with serializable OCR checkpoints."""

import re
import unicodedata
from dataclasses import asdict
from difflib import SequenceMatcher
from html import unescape
from time import perf_counter

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import (art_caption, baberu, baberu_retry, bubble_lettering, contact_dialogue, dark_lettering, detector, display_lettering,
               dialogue_blocks, footer_lettering, free_rows, koharu, measurement_label, ocr, outlined_text, panels, render,
               plain_dialogue, screen_dialogue, small_print, stacked_text)


def _german_text(text):
    if re.fullmatch(r"\s*\[\s*(?:unleserlich|illegible|unreadable)\s*\]\s*", text, flags=re.IGNORECASE):
        return "", False
    text = re.sub(r"&(?:#[xX][0-9a-fA-F]+|#\d+|[A-Za-z][A-Za-z0-9]+);", lambda match: unescape(match[0]), text)
    text = unicodedata.normalize("NFKC", text).replace("−", "-").replace("⁄", "/")
    cleaned = []
    foreign_letters = False
    for character in text:
        if character.isspace():
            cleaned.append(" ")
        elif " " <= character <= "~" or character in "„“”‚‘’«»‹›–—…·€£¥°§©®":
            cleaned.append(character)
        elif character.isalpha():
            if "LATIN" in unicodedata.name(character, ""):
                cleaned.append(character)
            else:
                foreign_letters = True
        elif unicodedata.category(character).startswith("M") and cleaned and cleaned[-1].isalpha():
            cleaned.append(character)
    return " ".join("".join(cleaned).split()), foreign_letters


def seconds(start):
    return round(perf_counter() - start, 4)


def _pixels(image):
    cv2.setNumThreads(2)
    result = np.array(image)
    return result, cv2.cvtColor(result, cv2.COLOR_RGB2GRAY)


def _ocr_key(text):
    return "".join(character for character in unicodedata.normalize("NFKC", text).casefold()
                   if character.isalnum())


def _text_agrees(first, second, ratio):
    return bool(first and second) and SequenceMatcher(None, first, second, autojunk=False).ratio() >= ratio


def _reader_crop(image, region, *, detected_padding=True):
    x, y, w, h = region.box
    crop = image.crop((x, y, x + w, y + h))
    if not region.detected_text:
        paper = Image.new("RGB", crop.size, "white")
        paper.paste(crop, mask=Image.fromarray(region.mask))
        return paper
    if not detected_padding:
        return crop
    # Open-text detectors can hug the first and last glyph. Give the
    # recognizer a small horizontal margin without pulling in nearby art.
    margin = max(3, round(min(w, h) * .075))
    pixels = np.asarray(crop)
    edges = np.concatenate((pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]))
    background = tuple(np.median(edges, axis=0).astype(int))
    return ImageOps.expand(crop, border=(margin, 0, margin, 0), fill=background)


def _verify_letter(natural, initial, assets, *, dark=False):
    """Recheck a masked or padded read against the original pixels."""
    text = " ".join(initial.split())
    suspect = re.search(r"(?<=[a-zA-Z])[@|#$]|[@|#$](?=[a-zA-Z])", text)
    if suspect and re.search(r"\S+@\S+\.\w+", text):
        return initial
    if not suspect and len(_ocr_key(text)) < 8:
        return initial
    fallback = "" if suspect else initial
    direct = baberu.read(natural, assets)
    clean = " ".join(direct.split())
    if (len(clean) != len(text) or not re.fullmatch(r"""[a-zA-Z ,.!?"'’+\-]+""", clean)
            or sum(a != b for a, b in zip(text, clean)) != 1):
        return fallback
    old, new = next((a, b) for a, b in zip(text, clean) if a != b)
    if suspect and (old not in "@|#$" or not new.isalpha()):
        return fallback
    if not suspect and not (old.isalpha() and (new.isalpha() or new == "+")):
        return fallback
    threshold = max(1., getattr(initial, "margin", 0))
    if not dark and not suspect and getattr(direct, "margin", 0) <= threshold:
        return fallback
    check = ImageOps.invert(natural) if dark else ImageOps.expand(natural, border=5, fill="white")
    repeat = baberu.read(check, assets)
    if clean != " ".join(repeat.split()):
        return fallback
    if not dark and not suspect and getattr(repeat, "margin", 0) <= threshold:
        return fallback
    return clean


def _baberu_stable(crop, original, assets):
    border = max(3, round(min(crop.size) * .045))
    repeat = baberu.read(ImageOps.expand(crop, border=border, fill="white"), assets)
    return _text_agrees(_ocr_key(original), _ocr_key(repeat), .87)


def _clear_first_read(raw, original, language, region, boxes, vertical, coverage):
    """Only skip the second pass when decoder evidence and independent layout agree."""
    margin = getattr(raw, "margin", 0.0)
    if (language != "en" or region.detected_text or region.extra_outline or vertical or coverage < .92
            or not np.isfinite(margin) or margin < 2.0):
        return False
    # Tesseract contributes only word positions. Count ordinary words without treating
    # standalone punctuation, stretched shouts, mixed scripts or digits as easy cases.
    words = original.split()
    if not words or len(words) != len(boxes):
        return False
    for word in words:
        if (not re.fullmatch(r"""["'(]*[A-Za-z]+(?:['’][A-Za-z]+)*[.,!?…:;"')]*""", word)
                or re.search(r"([a-z])\1{3,}", word.casefold())):
            return False
    return not baberu_retry.suspicious_english(original)


def _slice_region(region, box):
    x, y, width, height = box
    parent_x, parent_y, parent_w, parent_h = region.box
    left, top = x - parent_x, y - parent_y
    if not (0 <= left < left + width <= parent_w and 0 <= top < top + height <= parent_h):
        raise ValueError("Der gespeicherte Teilausschnitt liegt nicht in seiner Originalregion.")
    return ocr.Region(tuple(box), region.mask[top:top + height, left:left + width].copy(),
                      extra_outline=True)


def _recover_minor_rim_dialogue(image, gray, region, reading, assets):
    """Keep all the text rows when only a tiny part of the word geometry hits the rim."""
    crop = region.crop(gray)
    raw = (crop < ocr.ink_threshold(crop, region.mask, True)) & (region.mask > 0)
    interior = cv2.erode(region.mask, np.ones((5, 5), np.uint8), borderType=cv2.BORDER_CONSTANT,
                         borderValue=0) > 0
    if not render._small_rim_overlap(raw, interior, reading.words):
        return None
    h, w = crop.shape
    margin = max(6, round(np.median([word[3] for word in reading.words]) * .72))
    left = max(0, min(word[0] for word in reading.words) - margin)
    top = max(0, min(word[1] for word in reading.words) - margin)
    right = min(w, max(x + width for x, _, width, _ in reading.words) + margin)
    bottom = min(h, max(y + height for _, y, _, height in reading.words) + margin)
    if not (left < right and top < bottom):
        return None
    # Crop vertically for layout without skipping any of the original lines.
    # OCR gets a tighter crop in both directions so the actual text is larger.
    x, y, _, _ = region.box
    clipped = _slice_region(region, (x, y + top, w, bottom - top))
    label = _reader_crop(image, region).crop((left, top, right, bottom))
    first = " ".join(baberu.read(label, assets).split())
    second = baberu.read(ImageOps.expand(label, border=5, fill="white"), assets)
    key, old = _ocr_key(first), _ocr_key(reading.text)
    if (len(key) < 6 or key != _ocr_key(second) or
            not _text_agrees(key, old, .82) or len(key) < len(old)):
        return None
    words = [(xx, yy - top, width, height) for xx, yy, width, height in reading.words]
    text = re.sub(r"(?<=[!?.,])(?=[A-Za-z])", " ", first)
    refined = ocr.Reading("en", text, 0., words, False, text.split() if len(text.split()) == len(words) else None)
    return clipped, refined


def _recover_clipped_dialogue(image, gray, region, boxes, assets):
    """Retry isolated rows when other glyphs touch the artwork or bubble edge."""
    crop = region.crop(gray)
    raw = (crop < ocr.ink_threshold(crop, region.mask, True)) & (region.mask > 0)
    interior = cv2.erode(region.mask, np.ones((5, 5), np.uint8), borderType=cv2.BORDER_CONSTANT,
                         borderValue=0) > 0
    boundary_ink = raw & ~interior
    if not boundary_ink.any():
        return None
    # Match the renderer's failure condition: incidental contour ink in the
    # same line is not enough. An actual OCR word box must touch edge ink.
    word_area = np.zeros_like(region.mask)
    for left, top, width, height in boxes:
        cv2.rectangle(word_area, (left, top), (left + width - 1, top + height - 1), 255, cv2.FILLED)
    if not np.any(boundary_ink & (word_area > 0)):
        return None
    h, w = crop.shape
    rows = []
    for left, top, width, height in sorted(boxes, key=lambda box: box[1] + box[3] / 2):
        center = top + height / 2
        if rows and abs(rows[-1][0] - center) < min(rows[-1][1], height) * .55:
            rows[-1][2].append((left, top, width, height))
        else:
            rows.append((center, height, [(left, top, width, height)]))
    if len(rows) < 3 or len(rows) > 12:
        return None
    bounds = [(max(0, min(b[1] for b in group)), min(h, max(b[1] + b[3] for b in group)))
              for _, _, group in rows]
    if not any(boundary_ink[y1:y2].any() for y1, y2 in bounds):
        return None
    clean = [not boundary_ink[y1:y2].any() for y1, y2 in bounds]
    segments = [list(group) for group in np.split(np.arange(len(rows)), np.flatnonzero(np.diff(clean)) + 1)
                if len(group) >= 2 and clean[group[0]]]
    for group in sorted(segments, key=len, reverse=True):
        first, last = group[0], group[-1]
        nominal = int(np.median([rows[index][1] for index in group]))
        margin = max(3, round(nominal * .6))
        top = max(0, bounds[first][0] - margin, bounds[first - 1][1] + 1 if first else 0)
        bottom = min(h, bounds[last][1] + margin, bounds[last + 1][0] - 1 if last + 1 < len(rows) else h)
        if bottom <= top or boundary_ink[top:bottom].any():
            continue
        x, y, _, _ = region.box
        clipped = _slice_region(region, (x, y + top, w, bottom - top))
        words = [(left, yy - top, width, height) for index in group for left, yy, width, height in rows[index][2]]
        candidate_ink = ocr.positioning_ink(gray, clipped, True)
        if not candidate_ink.any():
            continue
        reading = ocr.Reading("en", "", 0., words, False)
        coverage = np.count_nonzero(candidate_ink & (render._word_areas(clipped, reading) > 0))
        if coverage < .90 * np.count_nonzero(candidate_ink):
            continue
        visible = _reader_crop(image, clipped)
        candidate = " ".join(baberu.read(visible, assets).split())
        if len(_ocr_key(candidate)) < 6 or not ocr.SCRIPT["en"].search(candidate):
            continue
        repeated = baberu.read(ImageOps.expand(visible, border=4, fill="white"), assets)
        if _ocr_key(candidate) != _ocr_key(repeated):
            continue
        candidate = re.sub(r"(?<=[!?.,])(?=[A-Za-z])", " ", candidate)
        reading.text = candidate
        if len(candidate.split()) == len(words):
            reading.word_texts = candidate.split()
        return clipped, reading
    return None


def _unplaced_strokes(letters, stray, boxes):
    """Multiple OCR boxes on rejected ink alone cannot anchor a replacement."""
    rejected = 0
    for x, y, w, h in boxes:
        area = np.s_[max(0, y):max(0, y+h), max(0, x):max(0, x+w)]
        if not letters[area].any() and stray[area].sum() >= max(5, h):
            rejected += 1
    return rejected >= 2


def _leading_row(gray, region, reading, regions, assets):
    """Recover a centered single glyph just above a tight detector crop."""
    x, y, w, h = region.box
    if not 2 <= len(reading.words) <= 6 or not 30 <= w <= 240 or not 25 <= h <= 240:
        return None
    rows = render.line_bounds(reading.words)
    if not 2 <= len(rows) <= 4:
        return None
    size = int(np.median([b-t for _, t, _, b in rows]))
    if not 9 <= size <= 36 or y < 2*size or any(abs(l+r-w) > size for l, _, r, _ in rows):
        return None
    top = min(t for _, t, _, _ in rows)
    if not 2 <= top <= size:
        return None
    strip = gray[y-2*size:y+top-1, x:x+w]
    count, _, stats, _ = cv2.connectedComponentsWithStats((strip < 155).astype(np.uint8))
    if count != 2:
        return None
    a, b, u, v, area = map(int, stats[1])
    if not (b >= 2 and b < 2*size and .65*size <= v <= 1.3*size and .3*v <= u <= 1.3*v
            and abs(2*a+u-w) <= .55*size and .2*size <= 2*size+top-b-v <= size
            and area >= .2*u*v and np.mean(strip > 225) > .85):
        return None
    first = (x+a, y-2*size+b, u, v)
    if ocr.covered(first, [other for other in regions if other.box != region.box], .25):
        return None
    start = first[1] - min(b, size//2)
    part = detector.rectangle((x, start, w, y+h-start))
    found = bubble_lettering.row_candidate(gray, part)
    if found is None or np.any((part.crop(gray) < 155) & ~found.letters):
        return None
    text = bubble_lettering.confirm(found, None, assets, grayscale=part.crop(gray))
    if text and re.match(r"^[A-Za-z] ", text) and _ocr_key(text[2:]) == _ocr_key(reading.text):
        return part.box, text
    return False


def _numeric_caption(gray, region, original, assets):
    if region.detected_text or region.extra_outline or ocr.panel_sized(region.box, gray.shape):
        return None
    x, y, w, h = region.box
    empty = not _ocr_key(original)
    if not empty and len(re.findall(r"\d+", original)) < 2:
        return None
    ink = (region.crop(gray) < 155) & (region.mask > 0)
    a, b, u, v = cv2.boundingRect(ink.astype(np.uint8))
    if not (u > v and u <= 280 and min(a, b, w-a-u, h-b-v) >= 6):
        return None
    pad = min(20, a, b, w-a-u, h-b-v)
    part = _slice_region(region, (x+a-pad, y+b-pad, u+2*pad, v+2*pad))
    found = bubble_lettering.row_candidate(gray, part, split=True)
    if found is None or found.letters.sum() != ink.sum() or np.mean(part.crop(gray) > 225) < .75:
        return None
    if empty:
        # A very large margin can collapse a whole label to an ellipsis.
        # Establish a new baseline from the complete ink before splitting it.
        if u*v > .25*w*h or not 2 <= len(baberu_retry._line_bands(found.letters)) <= 3:
            return None
        tight = Image.fromarray(region.crop(gray)[b:b+v, a:a+u]).convert("RGB")
        original = baberu_retry._agree(ImageOps.expand(tight, border=6, fill="white"), assets, 3)
        if not original or len(re.findall(r"\d+", original)) < 2:
            return None
    if text := baberu_retry.numeric_rows(part.crop(gray), found.letters, original, assets):
        if empty and _ocr_key(text) != _ocr_key(original):
            return None
        return dict(original=text, box=list(part.box), region_slice=list(region.box), glyph_mask="rows",
                    reader="baberu", text_confirmed=True, status="offen", baberu_recheck_status="bestätigt",
                    reason="Zahlen einzeln und zeilenweise bestätigt")


def _confirmed_interior(gray, region, original, assets, tesseract):
    """Distinguish a kink in the frame from ink actually joined to the wall."""
    if not tesseract or len(plain_dialogue._words(original)) < 3 or ocr.panel_sized(region.box, gray.shape):
        return False
    found = bubble_lettering.row_candidate(gray, region)
    if not found or found.textured or np.any(found.erase & (region.mask == 0)):
        return False
    crop = region.crop(gray)
    remaining = (crop < 160) & ~found.erase
    if np.any(remaining & (region.mask > 0)):
        return False
    edge = cv2.dilate(remaining.astype(np.uint8), np.ones((3, 3), np.uint8))
    if np.any(found.letters & (edge > 0)):
        return False
    block = plain_dialogue.Paragraph(found, np.where(found.erase, crop, 255), [])
    witness = plain_dialogue._witness(block, tesseract, assets)
    if len(witness) < 2 or _ocr_key(" ".join(witness)) != _ocr_key(original):
        return False
    return bool(bubble_lettering.confirm(found, original, assets, grayscale=crop))


def _retry_plain_rows(gray, region, original, assets):
    """Recheck empty and truncated English readings on complete, isolated rows."""
    if region.detected_text or ocr.panel_sized(region.box, gray.shape):
        return None
    found = bubble_lettering.row_candidate(gray, region)
    if found is None or np.ptp(np.where(found.letters)[0]) < 2 * found.height:
        return None
    text = bubble_lettering.confirm(found, original, assets, grayscale=region.crop(gray), allow_completion=True)
    if text and not (ocr.vocalization(text) or ocr.is_sound_effect(text) or baberu_retry.broken_latin_quote(text)):
        return text


def _column_rows(gray, region, ink, run):
    rows = np.flatnonzero(ink[:, run].any(axis=1))
    x, y, w, h = region.box
    width, height = int(np.ptp(run)) + 1, int(np.ptp(rows)) + 1
    if width < .20 * w:
        return None
    pad = max(4, height) if height < .15 * h else 4
    left, top = int(run[0]) - pad, int(rows[0]) - pad
    if min(left, top, w-run[-1]-1-pad, h-rows[-1]-1-pad) < 0:
        return None
    part = _slice_region(region, (x+left, y+top, width+2*pad, height+2*pad))
    found = bubble_lettering.row_candidate(gray, part)
    if found is None or np.any((part.crop(gray) < 155) & (part.mask > 0) & ~found.letters):
        return None
    return part, found


def _separate_dialogue(gray, region, assets, right_to_left):
    """Return two confirmed readings, [] for no split, or None for an unsafe diagonal pair."""
    unresolved = []
    proposals = list(dialogue_blocks.candidates(gray, region))
    lobes = None if proposals else dialogue_blocks.lobe_pair(gray, region)
    if lobes:
        proposals.append((True, lobes))
        unresolved = None
    for columns, parts in proposals:
        if not columns and parts[0][0][1] + parts[0][0][3] > parts[1][0][1]:
            unresolved = None
        if columns:
            bands = [np.flatnonzero(ink.any(axis=1)) + box[1] for box, ink in parts]
            if bands[0][-1] < bands[1][0] or bands[1][-1] < bands[0][0]:
                unresolved = None
        checked = []
        for box, ink in parts:
            part = detector.rectangle(box) if region.detected_text else _slice_region(region, box)
            found = bubble_lettering.row_candidate(gray, part, split=not region.detected_text)
            if found is None or np.any(found.letters & ~ink):
                break
            if np.any(missing := ink & ~found.letters):
                # The clipped balloon wall can contribute isolated pixels
                # to the proposed mask. Leave those pixels untouched.
                interior = cv2.erode(part.mask, np.ones((3, 3), np.uint8))
                if (region.detected_text or np.any(missing & (interior > 0))
                        or np.any(cv2.boxFilter(ink.astype(np.uint8), -1, (3, 3), normalize=False)[missing] > 1)):
                    break
            checked.append((part, found))
        if len(checked) != 2:
            continue
        # Without two distinct balloon interiors, a short reply needs
        # separate horizontal and vertical footprints.
        bounds = [cv2.boundingRect(found.letters.astype(np.uint8)) for _, found in checked]
        diagonal = not region.detected_text and all(
            max(part.box[axis]+box[axis] for (part, _), box in zip(checked, bounds)) >
            min(part.box[axis]+box[axis]+box[axis+2] for (part, _), box in zip(checked, bounds))
            for axis in (0, 1))
        if diagonal:
            unresolved = None
        result = []
        for (part, found), bounds_part in zip(checked, bounds):
            short = (diagonal or lobes is not None) and bounds_part[3] <= 1.6*found.height
            text = bubble_lettering.confirm(found, None, assets, grayscale=part.crop(gray), tiebreak=True,
                                            short_reply=short, paragraph=True)
            if (not text or ocr.vocalization(text) or ocr.is_sound_effect(text)
                    or baberu_retry.suspicious_english(text)):
                return unresolved
            result.append((part.box, text))
        return result[::-1] if columns and right_to_left else result
    return unresolved


def _paired_rows(gray, region, assets, right_to_left, original=""):
    """Separate staggered paragraphs or a complete reading beside a long contour."""
    if region.detected_text or ocr.panel_sized(region.box, gray.shape):
        return []
    ink = (region.crop(gray) < 155) & (region.mask > 0)
    columns = np.flatnonzero(ink.any(axis=0))
    runs = np.split(columns, np.flatnonzero(np.diff(columns) >= max(9, ink.shape[1] * .05)) + 1)
    if len(runs) != 2:
        return []
    parts = [_column_rows(gray, region, ink, run) for run in runs]
    result = [item for item in parts if item is not None]
    if not result:
        return []
    if len(result) == 1:
        # A leaked balloon edge can include a neighboring rule or screen.
        # Never discard a second paragraph just because its OCR failed.
        other = runs[parts.index(None)]
        side = ink[:, other[0]:other[-1]+1].astype(np.uint8)
        stats = cv2.connectedComponentsWithStats(side)[2][1:]
        if not original or max(stats[:, 3]) < 4 * result[0][1].height:
            return []
    else:
        # A regular space in a single paragraph can line up across rows.
        spans = []
        for part, found in result:
            lines = np.flatnonzero(found.letters.any(axis=1)) + part.box[1]
            if np.ptp(lines)+1 < 2.5 * found.height:
                return []
            spans.append((lines[0], lines[-1], found.height))
        if abs(spans[0][0]-spans[1][0]) + abs(spans[0][1]-spans[1][1]) < max(s[2] for s in spans):
            return []
    confirmed = []
    for part, found in result:
        text = bubble_lettering.confirm(found, None, assets, grayscale=part.crop(gray))
        if (not text or ocr.vocalization(text) or ocr.is_sound_effect(text)
                or baberu_retry.broken_latin_quote(text)):
            return []
        if len(result) == 1:
            key = _ocr_key(text)
            if not _text_agrees(_ocr_key(original), key, .82 if len(key) >= 25 else 1):
                return []
        confirmed.append((part.box, text))
    return confirmed[::-1] if right_to_left else confirmed


def _recover_bubble_lettering(image, gray, region, original, assets):
    """Look for full visual lettering when a known bubble lacks position boxes."""
    if original and not ocr.panel_sized(region.box, gray.shape):
        if found := bubble_lettering.row_candidate(gray, region):
            if confirmed := bubble_lettering.confirm(found, original, assets, grayscale=region.crop(gray)):
                return confirmed, "rows"
    if region.detected_text:
        return None
    if original and (found := bubble_lettering.candidate(gray, region)):
        if confirmed := bubble_lettering.confirm(found, original, assets):
            return confirmed, "bubble"
    if found := bubble_lettering.candidate(gray, region, open_rim=True):
        x, y, w, h = region.box
        # The unmasked source (not just both ink-only views) must read the
        # entire same sentence, including anything the contour filtered out.
        rectangular = " ".join(baberu.read(image.crop((x, y, x + w, y + h)), assets).split())
        if original and _ocr_key(rectangular) != _ocr_key(original):
            return None
        if rectangular and (confirmed := bubble_lettering.confirm(found, rectangular, assets)):
            return confirmed, "bubble_rim"
    return None


def _protect_slanted_calls(gray, records):
    """With SFX disabled, flag isolated diagonal lettering even inside a balloon."""
    for row in records:
        if (row["status"] != "offen" or row.get("detector") or row.get("vertical")
                or row.get("corrected") or row.get("glyph_mask")
                or not re.fullmatch(r"[A-Z]{4,12}[!.]*", row.get("original", ""))):
            continue
        x, y, w, h = row["box"]
        words = (row.get("reading") or {}).get("words", ())
        if h <= w or len(words) != 1:
            continue
        l, t, u, v = words[0]
        if u < 12 or v < .35*u or v > .5*h:
            continue
        yy, xx = np.where(gray[y+t:y+t+v, x+l:x+l+u] < 145)
        if len(xx) < 20 or np.ptp(xx) < .75*u or np.ptp(yy) < .7*v:
            continue
        correlation = np.corrcoef(xx, yy)[0, 1]
        slope = correlation * np.std(yy) / np.std(xx)
        if abs(correlation) >= .8 and abs(slope) >= .25:
            row.update(status="ocr_unsicher", reason="Schräger Einzelruf, möglicher Soundeffekt")
            row.pop("text_confirmed", None)


def _diagonal_fragments(text, boxes):
    """A single short token split along a steep diagonal may be an effect."""
    if not (len(boxes) >= 3 and len(text) <= 2*len(boxes) and re.fullmatch("[a-zA-Z]+", text)):
        return False
    centers = sorted((y+h/2, x+w/2) for x, y, w, h in boxes)
    ys, xs = np.asarray(centers).T
    drift = np.diff(xs)
    return bool((np.all(drift > 0) or np.all(drift < 0))
                and np.ptp(xs) >= .5*np.median([w for _, _, w, _ in boxes])
                and np.ptp(ys) >= 2*np.ptp(xs))


def _restore_tall_read(crop, reading, initial, region, assets):
    """Reread tall multi-line dialogue when the full crop dropped whole lines."""
    _, _, width, height = region.box
    lines = render.line_bounds(reading.words)
    key = _ocr_key(initial)
    if region.detected_text or reading.vertical or height < width * 1.65 or not 3 <= len(lines) <= 10:
        return None
    left = min(box[0] for box in lines)
    top = min(box[1] for box in lines)
    right = max(box[2] for box in lines)
    bottom = max(box[3] for box in lines)
    sparse = bottom - top < height * .40 and 10 <= len(key) < 18
    if not sparse and len(key) >= 2 * len(lines):
        return None
    padding = max(3, round(np.median([box[3]-box[1] for box in lines]) * .28))
    localized = crop.crop((max(0, left-padding), max(0, top-padding),
                           min(width, right+padding), min(height, bottom+padding)))
    first = " ".join(baberu.read(localized, assets).split())
    second = baberu.read(ImageOps.expand(localized, border=max(4, padding), fill="white"), assets)
    longer = _ocr_key(first)
    if sparse:
        # A few letters can be lost when a tall balloon is squashed into
        # the model input. Only restore one insertion confirmed twice.
        if (len(longer) == len(key)+1 and longer == _ocr_key(second)
                and re.fullmatch("[a-z]+", longer)
                and any(longer[:i]+longer[i+1:] == key for i in range(len(longer)))):
            return first
        return None
    if (len(longer) < max(7, len(key) + 4) or longer != _ocr_key(second)
            or not longer.startswith(key) or not re.fullmatch(r"[A-Za-z0-9 ,.!?~～〜–—:'-]+", first)):
        return None
    # Waves between two letter fragments convey a held syllable, not an
    # extra word. Restore the readable word without guessing missing letters.
    first = re.sub(r"(?<=[A-Za-z])[~～〜]{2,}(?=[A-Za-z])", "", first)
    return re.sub(r"(?<=[A-Za-z])([-–—])(?=[A-Za-z])", r"\1 ", first)


def _complete_rim_word(image, region, original, assets, bounds):
    if not re.fullmatch(r"[A-Za-z]{3,12}", original):
        return None
    x, y, w, h = region.box
    left, top, right, bottom = bounds
    variants = []
    for pad in (3, 5):
        row = image.crop((x+left, y+max(0, top-pad), x+right, y+min(h,bottom+pad)))
        read = " ".join(baberu.read(ImageOps.expand(row, border=5, fill="white"), assets).split())
        if not re.fullmatch(r"[A-Za-z]{4,14}", read):
            return None
        variants.append(read)
    initial, recovered = original.casefold(), variants[0].casefold()
    if variants[1].casefold() == recovered and 1 <= len(recovered)-len(initial) <= 2 and (
            recovered.startswith(initial) or recovered.endswith(initial)):
        return variants[0]
    return None


def _plain_dialogue(region, gray):
    """Judge the white interior, not the artwork outside a curved balloon."""
    valid = cv2.erode(region.mask, np.ones((5, 5), np.uint8), borderType=cv2.BORDER_CONSTANT,
                      borderValue=0) > 0
    crop = region.crop(gray)
    if not valid.any() or np.mean(crop[valid] > 225) < .78:
        return False
    ink = valid & (crop < 155)
    if not .02 < ink.mean() < .20:
        return False
    bands = baberu_retry._line_bands(ink)
    return (2 <= len(bands) <= 10 and all(5 <= b-a <= 44 for a, b in bands)
            and all(np.count_nonzero(ink[a:b]) > 4*(b-a) for a, b in bands)
            and all(b-a <= 1.8*max(a-x, y-b) for (x, a), (b, y) in zip(bands, bands[1:])))


def _tight_lettering(region, gray):
    """A pale outline hugging dark glyphs can look like a speech balloon."""
    x, y, w, h = region.box
    if not region.extra_outline or w < 1.6*h:
        return None
    ink = (region.crop(gray) < 115) & (region.mask > 0)
    if not .12 <= ink.mean() <= .55:
        return None
    a, b, width, height = cv2.boundingRect(ink.astype(np.uint8))
    if width >= .8*w and height >= .65*h:
        return x+a, y+b, width, height


def _joined_captions(pixels, gray, samples, assets):
    """Reconcile small light contours with a complete, independently read caption."""
    pending = {}
    for panel, region, _, _, _, text in samples:
        if not region.known_sound_effect and (core := _tight_lettering(region, gray)):
            pending[region.box] = (panel, core, unicodedata.normalize("NFKC", text))
    joined = {}
    while pending:
        seed, (panel, core, text) = pending.popitem()
        group = [(seed, core, text)]
        for _, (x, y, w, h), _ in group:
            for box, (number, other, word) in list(pending.items()):
                a, b, u, v = other
                if number != panel or not .8*h <= v <= 1.25*h:
                    continue
                gap = max(a-x-w, x-a-u)
                same_line = abs(y+h-b-v) <= .3*h and 0 <= gap <= 1.2*h
                next_line = .95*h <= abs(y-b) <= 2.1*h and gap <= -.4*min(w, u)
                if same_line or next_line:
                    group.append((box, other, word))
                    del pending[box]
        if not 2 <= len(group) <= 12:
            continue
        rows = render.line_bounds([core for _, core, _ in group])
        if not 2 <= len(rows) <= 4 or any(ocr.is_sound_effect(t) or ocr.vocalization(t)
                                         for _, _, t in group):
            continue
        size = int(np.median([core[3] for _, core, _ in group]))
        if np.ptp([(l+r)/2 for l, _, r, _ in rows]) > size:
            continue
        pad = max(6, size//2)
        left, right = min(r[0] for r in rows)-pad, max(r[2] for r in rows)+pad
        top, bottom = rows[0][1]-pad, rows[-1][3]+pad
        box = left, top, right-left, bottom-top
        members = {part for part, _, _ in group}
        if any(r.box not in members and ocr.covered(box, [r], .05) for _, r, *_ in samples):
            continue
        candidate = dark_lettering.caption_candidate(pixels, box)
        if candidate is None:
            continue
        accounted = np.zeros_like(candidate.screen_ink)
        for _, (a, b, w, h), _ in group:
            accounted[b-top:b-top+h, a-left:a-left+w] = True
        if np.any(candidate.screen_ink & ~accounted):
            continue
        # A failed group read must not leave just one of its words open.
        ordered = sorted(group, key=lambda item: (
            min(range(len(rows)), key=lambda i: abs(rows[i][1]-item[1][1])), item[1][0]))
        pieces = " ".join(t for _, _, t in ordered)
        full = dark_lettering.read(candidate, assets)
        valid = (all(_ocr_key(t) for _, _, t in ordered) and full.casefold() == pieces.casefold()
                 and not baberu_retry.suspicious_english(full))
        record = dict(box=list(box), detector="caption", reader="baberu", original=full or pieces,
                      status="ocr_unsicher", reason="Konturwörter und Gesamtlesung nicht bestätigt")
        if valid:
            record.update(status="offen", text_confirmed=True, glyph_mask="caption",
                          reason="Konturwörter und vollständige Beschriftung stimmen überein")
        joined.update(dict.fromkeys(members))
        joined[next(r.box for _, r, *_ in samples if r.box in members)] = record
    return joined


def _rim_consensus(source, original, assets):
    """Recheck low-confidence dialog without colored corners in the reader crop."""
    rim = _colored_rim(source)
    if rim is None:
        return None
    clean = source.copy()
    clean[np.ptp(clean, axis=2) > 12] = 255
    ink = clean.max(axis=2) < 155
    bands = baberu_retry._line_bands(ink)
    if not 4 <= len(bands) <= 8:
        return None
    pad = max(3, round(float(np.median([b-a for a, b in bands]))*.27))

    def check(top, bottom, margin):
        bounds = baberu_retry._ink_box(ink, top, bottom, 0)
        patch = Image.fromarray(clean).crop(bounds)
        return baberu_retry._agree(ImageOps.expand(patch, border=margin, fill="white"), assets, 3)

    full = check(0, len(ink), pad)
    if not full or not _text_agrees(_ocr_key(full), _ocr_key(original), .85):
        return ""
    seam = bands[len(bands)//2][0]
    parts = [check(a, b, max(2, pad//2)) for a, b in ((0, seam), (seam, len(ink)))]
    if not all(parts) or not baberu_retry._confirmed_groups(original, full, parts):
        return ""
    return full


def _nearby_print(label, gray):
    """A short last line on white can conceal a larger model proposal."""
    x, y, w, h = label.box
    size = int(label.glyph_height)
    if label.paper != 255 or label.angle or size < 8 or h > 4*size:
        return False
    for band in (gray[max(0, y-2*size):y, x:x+w], gray[y+h:y+h+2*size, x:x+w]):
        if len(band) < size or np.mean(band > 230) < .6:
            continue
        _, _, stats, _ = cv2.connectedComponentsWithStats((band < 155).astype(np.uint8))
        if sum(.6*size <= v <= 2*size and 2 <= u <= 2*size and area >= v
               for _, _, u, v, area in stats[1:]) >= 4:
            return True
    return False


def _secondary_outline(region, gray):
    """Keep weak panel interiors and single dark fragments behind model boxes."""
    if not region.extra_outline:
        return False
    _, _, w, h = region.box
    crop = region.crop(gray)
    return ((w * h >= 32000 and np.mean(crop < 155) > .12)
            or (h < 44 and np.median(crop) < 70))


def _prefer_balloon(region, proposal, gray, pixels):
    """Keep a tight model crop unless its rectangle includes substantial outside ink."""
    if not _plain_dialogue(region, gray) or not np.any(np.ptp(proposal.crop(pixels), axis=2) > 24):
        return False
    x, y, w, h = region.box
    a, b, width, height = proposal.box
    left, top = max(x, a), max(y, b)
    right, bottom = min(x+w, a+width), min(y+h, b+height)
    if left >= right or top >= bottom:
        return False
    inside = region.mask[top-y:bottom-y, left-x:right-x] > 0
    if inside.sum() < .65*width*height:
        return False
    dark = proposal.crop(gray) < 155
    outside = dark.sum() - (dark[top-b:bottom-b, left-a:right-a] & inside).sum()
    return outside > .05*dark.size


def _separate_labels(proposal, gray, labels):
    """Keep independently confirmed labels across wide, blank paper gaps."""
    x, y, w, h = proposal.box
    if proposal.known_sound_effect or w < 5*h:
        return False
    candidates = []
    for label in labels:
        left, top, width, height = label.box
        if not (x <= left+width/2 < x+w and y <= top+height/2 < y+h):
            continue
        if not (.4*h <= label.glyph_height <= h and not label.angle):
            return False
        candidates.append(label)
    if len(candidates) < 2:
        return False
    candidates.sort(key=lambda item: item.box[0])
    remaining = proposal.crop(gray) < 195
    end = None
    for label in candidates:
        left, top, width, height = label.box
        if end is not None and left - end < 2*h:
            return False
        end = left + width
        remaining[max(0, top-y):top+height-y, max(0, left-x):end-x] = False
    return not remaining.any()


def _superseded_outline(region, gray, size, area):
    if region.detected_text:
        return False
    _, _, w, h = region.box
    ratio = w*h / area
    # Letters with closed counters can themselves look like balloons.
    if size > 45 and ratio < .25 and np.mean(region.crop(gray) < 155) > .55:
        return True
    if not region.extra_outline or _plain_dialogue(region, gray):
        return False
    if dialogue_blocks.staggered_pair(gray, region):
        return False
    return (_secondary_outline(region, gray) or
            ((ratio > 4 or ratio < .35) and np.mean(region.crop(gray) < 155) > .20))


def _supplement_rows(gray, regions, assets, alternatives, flat_reads):
    """Recover free lettering without splitting a known balloon or a model detection."""
    found = {}
    for candidate in free_rows.detect(gray):
        x, y, _, _ = candidate.box
        a, b, w, h = cv2.boundingRect(candidate.erase.astype(np.uint8))
        ink_box = x+a, y+b, w, h
        collisions = [r for r in regions if ocr.covered(ink_box, [r], .35)]
        if len(collisions) == 1 and collisions[0].detected_text:
            alternatives.setdefault(collisions[0].box, []).append(candidate)
        # Two centered lines of the same size may have been read as
        # separate fragments. Join only when the full view confirms both.
        pair = sorted(collisions, key=lambda r: r.box[1])
        merge = (len(pair) == 2 and all(r.box in flat_reads for r in pair)
                 and pair[0].box[1]+pair[0].box[3] <= pair[1].box[1]
                 and abs(pair[0].box[0]-pair[1].box[0]) < candidate.glyph_height
                 and abs(pair[0].box[2]-pair[1].box[2]) < candidate.glyph_height)
        if not merge and not all(_superseded_outline(r, gray, candidate.glyph_height, w*h) for r in collisions):
            continue
        if len(found) >= 8:
            break
        if text := free_rows.read(candidate, assets):
            if merge and _ocr_key(text) != _ocr_key(" ".join(flat_reads[r.box] for r in pair)):
                continue
            found[candidate.box] = (text, candidate)
            replaced = {r.box for r in collisions}
            regions = [r for r in regions if r.box not in replaced]
            regions.append(detector.rectangle(candidate.box))
    return regions, found


def _embedded_rows(records, alternatives, assets, translate_sfx):
    """Recover isolated Latin lines inside an otherwise unreadable model box."""
    for row in records:
        box = tuple(row["box"])
        choices = alternatives.get(box, ())
        if (len(choices) != 1 or row["status"] != "ocr_unsicher"
                or row.get("sound_effect") or re.search("[a-zA-Z]", row.get("original", ""))):
            continue
        candidate = choices[0]
        x, y, w, h = candidate.box
        if (candidate.display_ink is not None or w*h > .6*box[2]*box[3]
                or h < 3*candidate.glyph_height or any(
                    other is not row and other["status"] == "offen"
                    and max(x, a) < min(x+w, a+u) and max(y, b) < min(y+h, b+v)
                    for other in records for a, b, u, v in [other["box"]])):
            continue
        text = free_rows.read(candidate, assets)
        if (len(text.split()) < 3 or not translate_sfx and (ocr.is_sound_effect(text) or ocr.vocalization(text))):
            continue
        row.update(original=text, box=list(candidate.box), reader="baberu", detector="free_rows",
                   text_confirmed=True, status="offen", glyph_mask="floating",
                   reason="Freistehende Zeilen innerhalb einer größeren Erkennung separat bestätigt")


def _art_paragraphs(gray, pixels, records, assets):
    """Replace partial line proposals only when the entire print is confirmed."""
    seen = set()
    for row in records.copy():
        if (row not in records or row.get("sound_effect") or row.get("glyph_mask") != "floating"
                or not 16 <= row["box"][3] <= 44 or tuple(row["box"]) in seen):
            continue
        found = art_caption.around(gray, row["box"])
        if not found:
            continue
        x, y, w, h = found.box
        group = [r for r in records for a, b, u, v in [r["box"]]
                 if x < a+u and a < x+w and y < b+v and b < y+h]
        if (len(group) < 2 or any(r.get("sound_effect") or r.get("region_slice")
                or not (x <= r["box"][0]+r["box"][2]/2 < x+w and y <= r["box"][1]+r["box"][3]/2 < y+h)
                or (r.get("glyph_mask") != "floating" and r["status"] != "ocr_unsicher")
                for r in group) or np.any(np.ptp(pixels[y:y+h, x:x+w], axis=2) > 24)):
            continue
        seen.update(tuple(r["box"]) for r in group)
        first, second = art_caption.reads(gray, found, assets)
        key = _ocr_key(first)
        if (len(key) >= 15 and _ocr_key(second) == key and re.fullmatch("[a-zA-Z]+", key)
                and not ocr.is_sound_effect(first) and not ocr.vocalization(first)
                and any(len(part := _ocr_key(r.get("original", ""))) >= 4 and part in key for r in group)):
            natural = Image.fromarray(pixels[y:y+h, x:x+w])
            text = " ".join(baberu.read(natural, assets).split())
            if _ocr_key(text) == key:
                pos = records.index(group[0])
                records[:] = [r for r in records if r not in group]
                records.insert(pos, dict(box=list(found.box), original=text, status="offen", detector="free_rows",
                                         reader="baberu", glyph_mask="art_caption", text_confirmed=True,
                                         reason="Konturabsatz auf Zeichnung als Ganzes bestätigt"))
                continue
        for r in group:
            if r["status"] == "offen":
                r.update(status="ocr_unsicher", reason="Konturabsatz nicht vollständig bestätigt")
                r.pop("text_confirmed", None)

    # A horizontal drawing stroke can prevent detection of a middle line.
    # Do not release just the two surviving fragments around it.
    floating = [r for r in records if r.get("glyph_mask") == "floating" and not r.get("sound_effect")]
    for upper in floating:
        x, y, w, h = upper["box"]
        for lower in floating:
            a, b, u, v = lower["box"]
            l, end = max(x, a), min(x+w, a+u)
            if not (.45*h < b-y-h < 1.65*h and .65*h <= v <= 1.55*h and end-l >= .65*min(w, u)):
                continue
            gap = gray[y+h:b, l:end]
            if (gap.size and np.any((gap < 55).mean(axis=1) > .95)
                    and np.mean(gap > 225) >= .15):
                for part in (upper, lower):
                    part.update(status="ocr_unsicher", reason="Zeichen und Querstrich zwischen Konturzeilen")
                    part.pop("text_confirmed", None)


def _screen_fragments(pixels, records, assets):
    """Reunite staggered single-line fragments only on verified screen texture."""
    pending = [r for r in records if (r.get("status") == "ocr_unsicher" or r.get("glyph_mask") == "floating")
               and r.get("status") != "soundeffekt" and not r.get("sound_effect")
               and 15 <= r["box"][3] <= 45 and len(_ocr_key(r.get("original", ""))) >= 3
               and not r.get("region_slice") and not r.get("ocr_review_required")]
    while pending:
        group = [pending.pop(0)]
        for row in group:
            x, y, w, h = row["box"]
            for other in pending.copy():
                a, b, u, v = other["box"]
                if (min(a+u, x+w)-max(a, x) >= .55*min(w, u)
                        and .60*h <= v <= 1.7*h and -.27*min(h, v) <= max(y-b-v, b-y-h) <= .65*min(h, v)):
                    group.append(other)
                    pending.remove(other)
        if not 2 <= len(group) <= 5:
            continue
        rows = sorted(group, key=lambda r: r["box"][1])
        bounds = np.array([r["box"] for r in rows])
        pad = round(np.median(bounds[:, 3]))
        left, top = bounds[:, :2].min(axis=0)
        right, bottom = (bounds[:, :2]+bounds[:, 2:]).max(axis=0)
        margin = 2*pad if right-left < 3*pad else pad
        x, y = max(0, int(left-margin)), max(0, int(top-pad//4))
        w = min(pixels.shape[1], int(right+margin))-x
        h = min(pixels.shape[0], int(bottom+pad//4))-y
        box = (x, y, w, h)
        if any(r not in group and x < a+u and a < x+w and y < b+v and b < y+h
               for r in records for a, b, u, v in [r["box"]]):
            continue
        candidate = dark_lettering.screened_caption(pixels, box)
        if candidate is None:
            if (all(r.get("glyph_mask") == "floating" for r in group)
                    and any(r.get("status") == "ocr_unsicher" for r in group)):
                for row in group:
                    if row.get("status") == "offen":
                        row.update(status="ocr_unsicher", reason="Angrenzende Schriftzeile nicht sicher trennbar")
                        row.pop("text_confirmed", None)
            continue
        text = dark_lettering.read(candidate, assets)
        key = _ocr_key(text)
        offset = 0
        for row in rows:
            fragment = _ocr_key(row["original"])
            start = key.find(fragment, offset)
            if start < 0:
                break
            offset = start + len(fragment)
        else:
            natural = Image.fromarray(pixels[y:y+h, x:x+w])
            if (not ocr.is_sound_effect(text) and not ocr.vocalization(text)
                    and key == _ocr_key(baberu.read(natural, assets))):
                first = records.index(group[0])
                records[:] = [r for r in records if r not in group]
                records.insert(first, dict(box=list(box), original=text, status="offen", detector="free_rows",
                                           reader="baberu", glyph_mask="screen", text_confirmed=True,
                                           reason="Konturzeilen auf Raster im Gesamtbild bestätigt"))
                continue
        for row in group:
            if row.get("status") == "offen":
                row.update(status="ocr_unsicher", reason="Konturzeilen nicht gemeinsam bestätigt")
                row.pop("text_confirmed", None)


def recognize(image, source, right_to_left, tesseract, assets, translate_sfx,
              extended=False, comic_detector=False, *, diagnostics=False, koharu_detector=False,
              baberu_plausibility=None, exhaustive=False, use_gpu=True):
    with baberu.page_inference(use_gpu) as stats:
        result = _recognize(image, source, right_to_left, tesseract, assets, translate_sfx,
                            extended, comic_detector, diagnostics, koharu_detector,
                            baberu_plausibility, exhaustive, use_gpu)
    if stats.reads:
        result["baberu_backend"] = stats.backend
        result["baberu_reads"] = stats.reads
        # Already included in detection and OCR. Do not double-count it in seconds.
        result["baberu_seconds"] = round(stats.elapsed, 4)
    return result


def _recognize(image, source, right_to_left, tesseract, assets, translate_sfx,
               extended, comic_detector, diagnostics, koharu_detector,
               baberu_plausibility, exhaustive, use_gpu):
    if source != "auto" and source not in baberu.LANGUAGES:
        raise ValueError("Baberu liest Englisch, Japanisch und Chinesisch; diese Sprache wird nicht unterstützt.")
    pixels, gray = _pixels(image)
    start = perf_counter()
    regions = ocr.detect(gray, right_to_left, extended)
    outlined = ({candidate.box: candidate for candidate in outlined_text.detect(pixels, regions)}
                if extended and source in {"auto", "en"} else {})
    # An unconfirmed geometric guess must not suppress a model proposal.
    retries = set()
    flat_reads = {}
    rejected = []
    for box, candidate in list(outlined.items()):
        if getattr(candidate, "paper", None) is not None:
            raw = outlined_text.read(candidate, assets)
            if not raw and not getattr(candidate, "short_row", False) and len(retries) < 5:
                retries.add(box)
                raw = baberu_retry.rescue(candidate.ocr_image, assets)
            if raw:
                flat_reads[box] = raw
            else:
                if diagnostics:
                    rejected.append({"box": list(box), "status": "ocr_unsicher", "detector": "outlined",
                                     "reason": "Freistehende Schrift erkannt, Lesungen nicht bestätigt"})
                del outlined[box]
    if outlined:
        regions = [*regions, *(detector.rectangle(box) for box in outlined)]
    detector_trace = [] if (comic_detector or koharu_detector) and diagnostics else None
    koharu_backend = []
    if koharu_detector:
        deferred = {r.box for r in regions if extended and source in {"auto", "en"}
                    and _secondary_outline(r, gray)}
        # A confirmed light-on-dark row needs its inverted crop. A normal
        # model box over the same word would lose that polarity information.
        deferred.update(box for box, item in outlined.items()
                        if getattr(item, "short_row", False) and not getattr(item, "light_glyphs", None))
        tails = {box for box in flat_reads if box not in deferred and _nearby_print(outlined[box], gray)}
        deferred.update(tails)
        anchors = [r for r in regions if r.box not in deferred]
        extra = koharu.proposals(pixels, anchors, assets, diagnostics=detector_trace, translate_sfx=translate_sfx,
                                 use_gpu=use_gpu, backend=koharu_backend)
        # Only a substantially taller dialog with ink in several rows
        # can supersede an independently verified free-standing label.
        extra = [p for p in extra if all(
            not ocr.covered(box, [p], .55) or
            (not p.known_sound_effect and p.box[3] >= 2*box[3]
             and len(baberu_retry._line_bands(p.crop(gray) < 155)) >= 3)
            for box in tails)]
        labels = [outlined[box] for box in flat_reads if box in deferred and outlined[box].paper == 255]
        if len(labels) >= 2:
            extra = [p for p in extra if not _separate_labels(p, gray, labels)]
        for region in regions:
            if region.box not in deferred or region.detected_text:
                continue
            matches = [p for p in extra if ocr.covered(region.box, [p], .55)]
            if len(matches) == 1 and _prefer_balloon(region, matches[0], gray, pixels):
                extra = [p for p in extra if p is not matches[0]]
        regions = [r for r in regions if r.box not in deferred or not ocr.covered(r.box, extra, .55)]
        regions = ocr.sort_regions(regions + extra, right_to_left)
    elif comic_detector:
        extra = detector.proposals(gray, regions, assets, diagnostics=detector_trace)
        regions = ocr.sort_regions(regions + extra, right_to_left)
    floating = {}
    stacked = {}
    labels = {}
    alternatives = {}
    if extended and koharu_detector and source in {"auto", "en"}:
        regions, floating = _supplement_rows(gray, regions, assets, alternatives, flat_reads)
        stacked = dict(stacked_text.isolated_columns(gray, [r.box for r in regions], assets))
        regions.extend(detector.rectangle(box) for box in stacked)
        labels = dict(outlined_text.printed_labels(pixels, gray, regions, assets))
        regions.extend(detector.rectangle(box) for box in labels)
        regions = ocr.sort_regions(regions, right_to_left)
    ordered = panels.reading_order(gray, regions, right_to_left)
    detection_time = seconds(start)
    start = perf_counter()
    samples = []
    dark = set()
    complete_rows = set()
    halos = set()
    for panel_number, region in ordered:
        if region.box in stacked or region.box in labels:
            text = stacked.get(region.box) or labels[region.box]
            samples.append((panel_number, region, None, None, text, text))
            continue
        if region.box in floating:
            text = floating[region.box][0]
            samples.append((panel_number, region, None, None, text, text))
            continue
        if candidate := outlined.get(region.box):
            raw = flat_reads.get(region.box) or outlined_text.read(candidate, assets)
            # Banners already require agreement on each group. A full-width
            # re-read would shrink the letters and mix those groups again.
            if raw and not getattr(candidate, "banner_words", ()):
                x, y, w, h = region.box
                natural = image.crop((x, y, x+w, y+h))
                raw = _verify_letter(natural, raw, assets, dark=np.median(region.crop(gray)) < 45)
            samples.append((panel_number, region, None, None, raw, " ".join(raw.split())))
            continue
        ink = ocr.positioning_ink(gray, region, extended)
        crop = None
        raw = ""
        if (extended and source in {"auto", "en"} and not region.known_sound_effect
                and not ocr.panel_sized(region.box, gray.shape)
                and (halo := dark_lettering.outlined_candidate(pixels, region.box))
                and (masked := dark_lettering.read(halo, assets))):
            if region.detected_text or _ocr_key(baberu.read(_reader_crop(image, region), assets)) == _ocr_key(masked):
                halos.add(region.box)
                samples.append((panel_number, region, None, None, masked, masked))
                continue
        if ink.any() and (translate_sfx or not region.known_sound_effect):
            crop = _reader_crop(image, region)
            raw = baberu.read(crop, assets)
        if extended and raw and region.detected_text and not region.known_sound_effect and source in {"auto", "en"}:
            if 0 < getattr(raw, "margin", 0) < 1:
                natural = _reader_crop(image, region, detected_padding=False)
                raw = _verify_letter(natural, raw, assets, dark=np.median(region.crop(gray)) < 45)
            candidate = dark_lettering.candidate_from_box(pixels, region.box)
            if candidate and (masked := dark_lettering.read(candidate, assets)):
                original_key, masked_key = _ocr_key(raw), _ocr_key(masked)
                if (original_key and .89 <= len(masked_key) / len(original_key) <= 1.12
                        and _text_agrees(original_key, masked_key, .91)):
                    rows = bubble_lettering.row_candidate(gray, region)
                    if (rows is not None and np.any(rows.letters & ~candidate.erase)
                            and bubble_lettering.confirm(rows, raw, assets, grayscale=region.crop(gray))):
                        complete_rows.add(region.box)
                    else:
                        dark.add(region.box)
                    if (re.match(r"(?i)^I\s+(this|that|these|those)\s+(is|are|was|were)\b", raw)
                            and original_key == "i" + masked_key):
                        raw = masked
        samples.append((panel_number, region, ink, crop, raw, " ".join(raw.split())))
    language = ocr.preferred_language([sample[-1] for sample in samples]) if source == "auto" else source
    joined = _joined_captions(pixels, gray, samples, assets) if extended and language == "en" else {}

    records = []
    for panel_number, region, ink, crop, raw, original in samples:
        if region.box in joined:
            if caption := joined[region.box]:
                if panel_number is not None:
                    caption["panel"] = panel_number
                records.append(caption)
            continue
        record = {"box": list(region.box), "status": "ocr_unsicher"}
        if region.box in retries:
            record["baberu_retry"] = "Kontrast und Entzerrung"
        if panel_number is not None:
            record["panel"] = panel_number
        if region.box in labels:
            if language == "en":
                record.update(original=original, reader="baberu", detector="printed_label", text_confirmed=True,
                              reason="Schräge Aufschrift in zwei Ansichten gelesen",
                              position_warning="Farbige Oberfläche bleibt im Original erhalten")
                records.append(record)
            continue
        if region.box in floating:
            if language == "en":
                record.update(original=original, reader="baberu", detector="free_rows", glyph_mask="floating",
                              text_confirmed=True, status="offen", reason="Freie Schrift in zwei Ausschnitten bestätigt")
                if ocr.is_sound_effect(original) or ocr.vocalization(original):
                    record["sound_effect"] = True
                    if not translate_sfx:
                        record.update(status="soundeffekt", reason="Soundeffekt (unverändert)")
                candidate = floating[region.box][1]
                if candidate.display_ink is not None:
                    record["display_lettering"] = True
                elif record["status"] == "offen":
                    x, y, _, _ = region.box
                    a, b, w, h = cv2.boundingRect(candidate.erase.astype(np.uint8))
                    if free_rows.adjacent_lettering(gray, (x+a, y+b, w, h), candidate.glyph_height):
                        record.update(status="ocr_unsicher",
                                      reason="Freistehende Zeile gehört möglicherweise zu einem größeren Schriftblock")
                        record.pop("text_confirmed", None)
                if (candidate.display_ink is not None and record["status"] == "offen"
                        and not display_lettering.background(region.crop(gray), candidate.display_ink)):
                    record.update(status="ocr_unsicher",
                                  reason="Text gelesen, Hintergrund der Großschrift nicht sicher rekonstruierbar")
                records.append(record)
            continue
        if region.box in outlined or region.box in dark or region.box in halos or region.box in complete_rows:
            color_outline = region.box in outlined
            detector_name = "outlined" if color_outline else "koharu" if koharu_detector else "comic"
            sound_effect = ocr.is_sound_effect(original) or ocr.vocalization(original)
            minimum = 3 if color_outline and (getattr(outlined[region.box], "list_item", False)
                                              or getattr(outlined[region.box], "short_row", False)) else 5
            if language == "en" and len(_ocr_key(original)) >= minimum and ocr.SCRIPT["en"].search(original):
                reason = ("Freistehender Text mit getrennt lokalisierter Kontur" if color_outline else
                          "Freistehende Buchstaben von benachbarter Zeichnung getrennt")
                record.update(original=original, reader="baberu", detector=detector_name, text_confirmed=True,
                              reason=reason, glyph_mask="outline" if color_outline else "dark")
                if region.box in halos:
                    record.update(glyph_mask="halo", reason="Buchstaben innerhalb der weißen Kontur bestätigt")
                if region.box in complete_rows:
                    record.update(glyph_mask="rows", reason="Vollständige Zeilen einschließlich Randbuchstaben bestätigt")
                if sound_effect:
                    record["sound_effect"] = True
                record["status"] = "soundeffekt" if sound_effect and not translate_sfx else "offen"
                records.append(record)
            elif diagnostics:
                record.update(detector=detector_name, reason="Freistehender Vorschlag ohne sichere Lesung")
                records.append(record)
            continue
        if region.box in stacked:
            record["detector"] = "stacked"
            if language != "en":
                continue
        elif region.detected_text:
            record["detector"] = "koharu" if koharu_detector else "comic"
        if extended and language == "en" and region.detected_text and not region.known_sound_effect:
            if not original and (fine_print := footer_lettering.dark_footer(gray, region.box, assets)):
                record.update(original=fine_print, reader="baberu", baberu_recheck_status="kein_konsens",
                              reason="Kleingedrucktes in Wortgruppen gelesen. Unsichere Lesung, Original bleibt erhalten.")
                records.append(record)
                continue
            upright = stacked.get(region.box)
            if not upright and (column := stacked_text.column(region.crop(gray))):
                upright = stacked_text.read(region.crop(gray), column, assets)
            if upright:
                record.update(original=upright, reader="baberu", text_confirmed=True, status="offen",
                              glyph_mask="stacked", baberu_first_pass=original,
                              reason="Senkrechte Einzelbuchstaben in zwei Ansichten bestätigt")
                if ocr.is_sound_effect(upright) or ocr.vocalization(upright) or re.search(r"(.)\1{5}", upright):
                    record["sound_effect"] = True
                    if not translate_sfx:
                        record.update(status="soundeffekt", reason="Soundeffekt (unverändert)")
                records.append(record)
                continue
            if footer := footer_lettering.candidate_from_box(pixels, region.box):
                localized = footer_lettering.read(footer, assets)
                record["baberu_recheck_status"] = "bestätigt" if localized else "kein_konsens"
                if localized:
                    record.update(box=list(footer.box), original=localized, reader="baberu", text_confirmed=True, status="offen",
                                  glyph_mask="footer", baberu_first_pass=original,
                                  baberu_retry="überlappende Wortgruppen",
                                  reason="Baberu erneut gelesen: überlappende Wortgruppen")
                else:
                    if original:
                        record.update(original=original, reader="baberu")
                    record["reason"] = "Gezielte Baberu-Nachprüfung ergab keine bestätigte Lesung"
                records.append(record)
                continue
        check_pair = extended and language == "en" and not region.known_sound_effect
        pair = _separate_dialogue(gray, region, assets, right_to_left) if check_pair else []
        if pair:
            for box, text in pair:
                child = dict(record, box=list(box), original=text, reader="baberu", text_confirmed=True,
                             status="offen", glyph_mask="rows", baberu_recheck_status="bestätigt",
                             reason="Versetzte Dialogblöcke einzeln bestätigt")
                if not region.detected_text:
                    child["region_slice"] = list(region.box)
                records.append(child)
            continue
        if check_pair and (pair is None or dialogue_blocks.joined_interiors(gray, region)):
            if original:
                record.update(original=original, reader="baberu")
            record.update(reason="Verbundene Blasen konnten nicht vollständig einzeln gelesen werden",
                          baberu_recheck_status="kein_konsens")
            records.append(record)
            continue
        if original:
            record.update(original=original, reader="baberu")
        compatible = (bool(ocr.SCRIPT[language].search(original)) and not ocr.SCRIPT["ko"].search(original)
                      and (language != "en" or not ocr.SCRIPT["ja"].search(original)))
        tight = _tight_lettering(region, gray) if extended else None
        sound_effect = region.known_sound_effect or (ocr.is_sound_effect(original) and (
            region.detected_text or language != "en" or tight is not None
            or bool(re.fullmatch(r"(?:BANG|BOOM|KRAK|WHAM|ZAP)[!?]+", original))))
        if language == "en" and ocr.vocalization(original):
            sound_effect = True
        if sound_effect:
            record.update(sound_effect=True)
        if sound_effect and not translate_sfx:
            record.update(status="soundeffekt", reason="Soundeffekt (unverändert)")
        elif tight and language == "en" and free_rows.adjacent_lettering(gray, tight, tight[3]):
            record.update(status="ocr_unsicher", reason="Konturschrift gehört möglicherweise zu einem größeren Textblock")
        elif language == "en" and original.strip().upper() == "O" and not region.detected_text:
            record.update(status="ocr_unsicher", reason="Einzelner Kreis ohne weiteren Text")
        elif (extended and language == "en" and not _ocr_key(original)
              and (single := bubble_lettering.single_candidate(gray, region))
              and (letter := bubble_lettering.read_single(single, region.crop(gray), assets))):
            record.update(original=letter, reader="baberu", text_confirmed=True, status="offen",
                          glyph_mask="single", baberu_first_pass=original,
                          reason="Einzelnes Zeichen in drei Ausschnitten bestätigt")
        elif (extended and language == "en" and not _ocr_key(original)
              and (caption := _numeric_caption(gray, region, original, assets))):
            record.update(caption, baberu_first_pass=original)
        elif (extended and language == "en" and (not original or baberu_retry.punctuation_loop(original))
              and (confirmed := _retry_plain_rows(gray, region, "", assets))):
            if original:
                record["baberu_first_pass"] = original
            record.update(original=confirmed, reader="baberu", text_confirmed=True, status="offen",
                          glyph_mask="rows", baberu_recheck_status="bestätigt",
                          reason="Erstlesung ohne Buchstaben anhand der vollständigen Textzeilen korrigiert")
        elif compatible:
            if extended and language == "en":
                labels_pair = bubble_lettering.read_label_pair(gray, region, original, assets)
                if labels_pair and not any(ocr.is_sound_effect(t) or ocr.vocalization(t) for _, t in labels_pair):
                    for child_box, word in labels_pair:
                        records.append(dict(record, original=word, box=list(child_box), region_slice=list(region.box),
                                            status="offen", glyph_mask="paired_labels", text_confirmed=True,
                                            baberu_first_pass=original, baberu_recheck_status="bestätigt",
                                            reason="Schmale Titelwörter einzeln und gemeinsam bestätigt"))
                    continue
                verified = bubble_lettering.compact_capitals(gray, region, original, assets)
                if verified is not None:
                    if verified and not ocr.is_sound_effect(verified) and not ocr.vocalization(verified):
                        record.update(original=verified, baberu_first_pass=original, text_confirmed=True,
                                      status="offen", glyph_mask="dense" if region.detected_text else "rows",
                                      reason="Schmale Versalien in mehreren Ausschnitten bestätigt")
                    else:
                        record.update(status="ocr_unsicher", reason="Schmale Versalien nicht eindeutig lesbar")
                    records.append(record)
                    continue
            boxes, vertical = ocr.positions(ink, tesseract, assets / "tessdata", language)
            coverage = 0.0
            if boxes:
                # The renderer uses only these boxes, never Tesseract's recognized strings.
                reading = ocr.Reading(language, original, 0., boxes, vertical)
                coverage = np.count_nonzero(ink & (render._word_areas(region, reading) > 0)) / np.count_nonzero(ink)
                safe = coverage >= .80
            else:
                safe = False
            if (extended and language == "en" and boxes and not vertical and region.extra_outline
                    and np.mean(region.crop(gray) > 215) < .60
                    and len(lines := render.line_bounds(boxes)) == 1):
                x, y, _, _ = region.box
                a, b, right, bottom = lines[0]
                if free_rows.adjacent_lettering(gray, (x+a, y+b, right-a, bottom-b), round(.8 * (bottom-b))):
                    record["reason"] = "Die Randlesung gehört möglicherweise zu einem größeren Schriftblock"
                    records.append(record)
                    continue
            if language == "en" and boxes and not vertical and not region.detected_text:
                if contact_dialogue.clipped_row(gray, region, reading):
                    if extended and _confirmed_interior(gray, region, original, assets, tesseract):
                        record.update(status="offen", text_confirmed=True, glyph_mask="rows",
                                      reason="Vollständiger Text innerhalb der Kontur unabhängig bestätigt")
                    else:
                        record.update(status="ocr_unsicher", reason="Schrift am Blasenrand nicht sicher trennbar")
                    records.append(record)
                    continue
                threshold = ocr.ink_threshold(region.crop(gray), region.mask, extended)
                rim = render.tiny_uncovered_rim(region.crop(gray), region, reading, threshold)
                if rim:
                    completed = _complete_rim_word(image, region, original, assets, rim)
                    if completed:
                        record.update(original=completed, baberu_first_pass=original, text_confirmed=True)
                    if extended and (found := bubble_lettering.row_candidate(gray, region)):
                        if confirmed := bubble_lettering.confirm(found, completed or original, assets,
                                                               grayscale=region.crop(gray)):
                            record.update(original=confirmed, text_confirmed=True, status="offen",
                                          glyph_mask="rows", reason="Randbuchstaben auf der Originalzeile bestätigt")
                            records.append(record)
                            continue
                    record.update(status="ocr_unsicher", reason="Buchstabe am Rand nicht vollständig lokalisierbar",
                                  position_warning="Text bleibt vollständig im Original, damit kein Buchstabe stehen bleibt")
                    records.append(record)
                    continue
                rescued = _restore_tall_read(crop, reading, original, region, assets)
                if extended and not rescued and len(render.line_bounds(boxes)) == 2 and (
                        re.fullmatch(r"[A-Z]{4,}-[A-Z]{3,}[!?]*", original)
                        or (re.fullmatch("[A-Z]{3,5}", original) and min(b[3] for b in boxes) <= .3*max(b[3] for b in boxes))):
                    x, y, w, h = region.box
                    natural = image.crop((x, y, x+w, y+h))
                    direct = " ".join(baberu.read(natural, assets).split())
                    if "-" in original and direct == original.replace("-", ""):
                        rescued = direct
                    elif ("-" not in original and len(direct) == len(original) and direct[:-1] == original[:-1]
                          and direct[-1].isalpha() and direct != original
                          and baberu.read(ImageOps.expand(natural, border=4, fill="white"), assets).strip() == direct):
                        rescued = direct
                if rescued:
                    record.update(original=rescued, baberu_first_pass=original, baberu_retry="enger Zeilenbereich")
                    original = rescued
            else:
                rescued = None
            if (extended and language == "en" and boxes and not vertical
                    and not region.detected_text and region.extra_outline):
                minor_rim = _recover_minor_rim_dialogue(image, gray, region, reading, assets) if safe else None
                piece = minor_rim or _recover_clipped_dialogue(image, gray, region, boxes, assets)
                if piece:
                    clipped, localized = piece
                    threshold = ocr.ink_threshold(region.crop(gray), region.mask, True)
                    found = contact_dialogue.candidate(gray, region, reading, threshold)
                    # A minor rim crop can retain all row *positions* while
                    # still masking parts of a glyph in those rows. Verify
                    # the complete raw text against the independently clean tail.
                    excerpt = (piece if not minor_rim else
                               _recover_clipped_dialogue(image, gray, region, boxes, assets)) if found else None
                    full = (contact_dialogue.full_read(image, region, found, excerpt[1].text, assets)
                            if excerpt else None)
                    if full:
                        reading.text = full
                        record.update(original=full, text_confirmed=True, status="offen",
                                      reason="Vollständige Lesung am Rand; Berührung wird lokal übermalt",
                                      contact_dialogue=True, reading=asdict(reading), vertical=False)
                    elif found or (not minor_rim and
                                   (len(render.line_bounds(localized.words)) < len(render.line_bounds(boxes))
                                    or _ocr_key(localized.text) != _ocr_key(original))):
                        # Don't repaint only a subset while the rest of the
                        # source remains visible.
                        record.update(status="ocr_unsicher", reason="Nicht alle Textzeilen vollständig lokalisierbar",
                                      position_warning="Die ganze Blase bleibt unverändert.",
                                      local_excerpt=localized.text)
                    else:
                        record.update(box=list(clipped.box), region_slice=list(region.box), original=localized.text,
                                      text_confirmed=True, status="offen",
                                      reason="Alle Textzeilen gelesen; einzelne Randpixel bleiben erhalten",
                                      reading=asdict(localized), vertical=False)
                        if minor_rim:
                            record["edge_sliver"] = True
                    records.append(record)
                    continue
            if extended and language == "en" and safe and not vertical and not region.detected_text:
                blocks = baberu_retry.separated_blocks(crop, ink, original, assets)
                if blocks == "":
                    record.update(baberu_recheck_status="kein_konsens",
                                  reason="Getrennte Textblöcke nicht vollständig bestätigt")
                    records.append(record)
                    continue
                if blocks:
                    record.update(original=blocks, baberu_first_pass=original, baberu_retry="getrennte Textblöcke",
                                  baberu_recheck_status="bestätigt")
                    original = rescued = blocks
            first_pass = not exhaustive and _clear_first_read(raw, original, language, region, boxes,
                                                                vertical, coverage)
            stable = bool(rescued) or first_pass or _baberu_stable(crop, original, assets)
            malformed = language == "en" and baberu_retry.broken_latin_quote(original)
            if language == "en" and not vertical and (malformed or (not (first_pass or rescued) and boxes)):
                refined, method, disagreement = baberu_retry.retry(
                    _reader_crop(image, region, detected_padding=False), ink, original, stable, assets,
                    plausibility=baberu_plausibility if malformed else None)
                if malformed:
                    record["baberu_recheck_status"] = "bestätigt" if refined else "kein_konsens"
                if refined:
                    stable = True
                    if refined != original:
                        record.update(original=refined, baberu_first_pass=original, baberu_retry=method)
                        original = refined
                elif disagreement:
                    stable = False
                elif (not refined and stable and region.detected_text and not malformed
                      and 0 < getattr(raw, "margin", 0) < .5 and len(original.split()) >= 10):
                    checked = _rim_consensus(region.crop(pixels), original, assets)
                    if checked:
                        record.update(original=checked, baberu_first_pass=original,
                                      baberu_retry="Absatz ohne farbige Ränder", baberu_recheck_status="bestätigt")
                        original = checked
                    elif checked == "":
                        stable = False
            if (extended and safe and not stable and language == "en" and not vertical
                    and not malformed and len(retries) < 5):
                retries.add(region.box)
                retry = baberu_retry.rescue(crop, assets, original)
                record["baberu_recheck_status"] = "bestätigt" if retry else "kein_konsens"
                if retry:
                    record.update(original=retry, baberu_first_pass=original, baberu_retry="Kontrast und Entzerrung")
                    original, stable = retry, True
            if (extended and language == "en" and not vertical
                    and (_broken_numeric_bracket(original) or record.get("baberu_recheck_status") == "kein_konsens")
                    and (caption := _numeric_caption(gray, region, original, assets))):
                record.update(caption, baberu_first_pass=original)
                records.append(record)
                continue
            if (extended and language == "en" and not vertical and not malformed
                    and record.get("baberu_recheck_status") == "kein_konsens"
                    and (confirmed := _retry_plain_rows(gray, region, original, assets))):
                record.update(original=confirmed, baberu_first_pass=original, text_confirmed=True, status="offen",
                              glyph_mask="rows", baberu_recheck_status="bestätigt",
                              reason="Vollständige Textzeilen in zwei engeren Ausschnitten bestätigt")
                records.append(record)
                continue
            key = _ocr_key(original)
            if (extended and language == "en" and region.detected_text and not vertical
                    and not safe and stable and not malformed and not sound_effect and len(key) >= 15
                    and record.get("baberu_recheck_status") != "kein_konsens"
                    and (paragraph := art_caption.detect(gray, region.box))
                    and all(_ocr_key(t) == key for t in art_caption.reads(gray, paragraph, assets))):
                record.update(status="offen", text_confirmed=True, glyph_mask="art_caption",
                              reason="Konturabsatz auf Zeichnung in zwei Maskenansichten bestätigt")
                records.append(record)
                continue
            if (extended and language == "en" and region.detected_text and not vertical
                    and not sound_effect and stable and not malformed and len(key) >= 9
                    and record.get("baberu_recheck_status") != "kein_konsens"
                    and (screen := dark_lettering.screened_caption(pixels, region.box))
                    and _ocr_key(dark_lettering.read(screen, assets)) == key):
                record.update(status="offen", text_confirmed=True, glyph_mask="screen",
                              reason="Konturschrift auf wiederkehrendem Raster bestätigt")
                records.append(record)
                continue
            if (extended and language == "en" and not vertical
                    and (not safe or record.get("baberu_recheck_status") == "kein_konsens")
                    and (pair := _paired_rows(gray, region, assets, right_to_left, original))):
                for box, text in pair:
                    records.append(dict(record, box=list(box), region_slice=list(region.box),
                                        original=text, text_confirmed=True, status="offen",
                                        glyph_mask="rows", baberu_recheck_status="bestätigt",
                                        reason="Getrennte Textblöcke einzeln bestätigt" if len(pair) == 2
                                        else "Text neben einer Kontur in zwei Ausschnitten bestätigt"))
                continue
            if (not safe and extended and language == "en" and not vertical
                    and (recovered := _recover_bubble_lettering(image, gray, region, original, assets))):
                confirmed, mask = recovered
                record.update(original=confirmed, text_confirmed=True, status="offen", glyph_mask=mask,
                              reason="Alle Buchstabenzeilen im Bild erneut gelesen und lokalisiert")
                records.append(record)
                continue
            if (stable and language == "en" and not vertical and not malformed
                    and record.get("baberu_recheck_status") != "kein_konsens"):
                match = next((candidate for candidate in alternatives.get(region.box, ())
                              if (not safe or candidate.screen_ink is not None)
                              if _ocr_key(free_rows.read(candidate, assets)) == key), None)
                if match and key:
                    record.update(box=list(match.box), text_confirmed=True, status="offen",
                                  detector="free_rows", glyph_mask="floating",
                                  reason="Buchstabenmaske auf Raster bestätigt" if safe else
                                         "Fehlende Positionen durch bestätigte Buchstabenmaske ergänzt")
                    records.append(record)
                    continue
            if safe:
                if (extended and language == "en" and not vertical and not translate_sfx
                        and region.box[3] > region.box[2] and _diagonal_fragments(original, boxes)):
                    record.update(status="ocr_unsicher", reason="Schräge Schriftfragmente, möglicher Soundeffekt")
                    records.append(record)
                    continue
                if (extended and stable and language == "en" and not vertical and not malformed
                        and record.get("baberu_recheck_status") != "kein_konsens"):
                    local = region.crop(gray)
                    if region.detected_text and baberu_retry.missing_brackets(local, original):
                        note = baberu_retry.bracket_note(local, original, assets)
                        if not note:
                            record.update(status="ocr_unsicher", reason="Klammerpaar im Bild fehlt in der Lesung")
                            records.append(record)
                            continue
                        note, heading = note
                        record.setdefault("baberu_first_pass", original)
                        record.update(original=note, baberu_retry="Klammerzeile und Absatz",
                                      baberu_recheck_status="bestätigt")
                        # The word localizer may have skipped the same bracket.
                        # Cover the verified row, not just its individual words.
                        boxes = [heading] + [b for b in boxes if b[1] >= heading[1]+heading[3]]
                        reading.words = boxes
                        original = note
                    check = "Zeichenanzahl, Wort und Zeile"
                    revised = baberu_retry.missing_letter(local, boxes, original, assets)
                    if (revised is None and not region.detected_text and 2 <= len(boxes) <= 5
                            and re.search(r"\b[A-Za-z]{2,4}[.?!…]{2,}$", original)
                            and (reply := bubble_lettering.row_candidate(gray, region))):
                        check = "Kurzantwort und Schlusszeile"
                        revised = baberu_retry.short_ending(local, reply, original, assets)
                    if revised is None and region.detected_text:
                        check = "Überschrift und Einzelwort"
                        revised = baberu_retry.list_heading(local, boxes, original, assets)
                    if revised == "":
                        record.update(status="ocr_unsicher", baberu_recheck_status="kein_konsens",
                                      reason=check + " widersprechen sich")
                        records.append(record)
                        continue
                    if revised:
                        record.setdefault("baberu_first_pass", original)
                        record.update(original=revised, baberu_retry=check,
                                      baberu_recheck_status="bestätigt")
                        original = revised
                reading.text = original
                tokens = original.split()
                reading.word_texts = tokens if language == "en" and len(tokens) == len(boxes) else None
                if (extended and stable and language == "en" and not vertical and not malformed
                        and record.get("detector") in {"koharu", "comic"}
                        and record.get("baberu_recheck_status") != "kein_konsens"):
                    leading = _leading_row(gray, region, reading, regions, assets)
                    if leading is not None:
                        if leading:
                            record.update(box=list(leading[0]), original=leading[1], glyph_mask="rows",
                                          status="offen", text_confirmed=True, baberu_first_pass=original,
                                          reason="Einzelzeichen oberhalb des Textes im Gesamtblock bestätigt")
                        else:
                            record.update(status="ocr_unsicher", reason="Mögliche erste Zeile nicht bestätigt")
                        records.append(record)
                        continue
                # Word coordinates sometimes include the balloon border.
                # Trust isolated rows only after rereading the entire sentence.
                if (extended and language == "en" and stable and region.detected_text and not vertical
                        and not malformed and (rows := bubble_lettering.row_candidate(gray, region))):
                    local = region.crop(gray)
                    if (record.get("baberu_recheck_status") != "kein_konsens" and len(boxes) >= 5
                            and any(h >= 2*rows.height for _, _, _, h in boxes[-2:])):
                        revised = baberu_retry.final_line(local, rows, original, assets)
                        if revised is not None:
                            if revised:
                                record.update(original=revised, baberu_first_pass=original, status="offen",
                                              text_confirmed=True, glyph_mask="rows",
                                              reason="Letztes Wort in Absatz und Schlusszeile bestätigt")
                            else:
                                record.update(status="ocr_unsicher", reason="Schlusszeile widerspricht dem Absatz")
                            records.append(record)
                            continue
                    stray = (local < 155) & ~rows.letters & (render._word_areas(region, reading) > 0)
                    oversized = (len(boxes) >= 5 and any(h > 3*rows.height for _, _, _, h in boxes)
                                 and stray.sum() > 2*rows.height)
                    if oversized or stray.sum() > .1 * rows.letters.sum():
                        if bubble_lettering.confirm(rows, original, assets, grayscale=local):
                            record.update(status="offen", text_confirmed=True, glyph_mask="rows",
                                          reason="Vollständige Zeilen getrennt vom Blasenrand bestätigt")
                            records.append(record)
                            continue
                        if _unplaced_strokes(rows.letters, stray, boxes):
                            record.update(status="ocr_unsicher", reason="Wortpositionen außerhalb der bestätigten Zeilen")
                            records.append(record)
                            continue
                record.update(status="offen", reading=asdict(reading), vertical=vertical)
                if not diagnostics:
                    threshold = ocr.ink_threshold(region.crop(gray), region.mask, extended)
                    if emphasized := render.emphasis(gray, region, reading, threshold):
                        record["emphasis"] = emphasized
            else:
                record["position_warning"] = "Positionen zum sicheren Ersetzen fehlen; Original bleibt unverändert"
            # A single Han character next to expressive punctuation can also be a
            # misread effect. Ask for the same local check rather than guessing.
            short_han_shout = bool(re.fullmatch(r"[\u3400-\u9fff]", key)
                                   and re.search(r"[!?！？]", original))
            if record.get("baberu_recheck_status") == "kein_konsens":
                record.update(status="ocr_unsicher",
                              reason="Gezielte Baberu-Nachprüfung ergab keine bestätigte Lesung")
                record.pop("reading", None)
                record.pop("position_warning", None)
            elif stable and not short_han_shout:
                record["text_confirmed"] = True
                if not safe:
                    record["reason"] = "Baberu hat den Text gelesen · " + record["position_warning"]
                if method := record.get("baberu_retry"):
                    record["reason"] = ("Baberu erneut gelesen: " + method
                                        + (" · " + record["position_warning"] if not safe else ""))
            elif 1 <= len(key) <= 240 and any(c.isalpha() for c in key):
                record.update(ocr_review_required=True, reason="Baberu-Lesung unsicher")
            else:
                record.update(status="ocr_unsicher", reason="Baberu-Lesung nicht stabil genug")
                record.pop("reading", None)
        elif (extended and language == "en"
              and (recovered := _recover_bubble_lettering(image, gray, region, None, assets))):
            confirmed, mask = recovered
            record.update(original=confirmed, reader="baberu", text_confirmed=True, status="offen", glyph_mask=mask,
                          reason="Alle Buchstabenzeilen im Bild erneut gelesen und lokalisiert")
        elif original:
            record["reason"] = "Baberu-Lesung passt nicht zur gewählten Sprache"
        else:
            record["reason"] = "Baberu hat keinen Text gelesen"
        if diagnostics or not region.extra_outline or record.get("original") or sound_effect:
            records.append(record)

    if extended and language == "en" and koharu_detector:
        _embedded_rows(records, alternatives, assets, translate_sfx)
        _art_paragraphs(gray, pixels, records, assets)
        _screen_fragments(pixels, records, assets)
        small_print.recover(pixels, records, assets)
        measurement_label.recover(pixels, records, assets)
        screen_dialogue.recover(gray, pixels, records, assets)
    result = {"language": language, "reader": "baberu", "regions": records, "extended": extended,
              "seconds": {"detection": detection_time}}
    if koharu_backend:
        result["koharu_backend"] = koharu_backend[0]
    finish_ocr_review(result, baberu_plausibility)
    if extended and language == "en" and koharu_detector:
        plain_dialogue.review(pixels, records, assets, tesseract)
    if extended and language == "en" and not translate_sfx:
        _protect_slanted_calls(gray, records)
    result["seconds"]["ocr"] = seconds(start)
    if diagnostics:
        records.extend(rejected)
        result["comic_detector_trace"] = detector_trace
        if koharu_detector:
            result["detector_label"] = "Koharu vor Filtern"
    return result


def _broken_numeric_bracket(text):
    """A missing square bracket can itself have been read as a digit."""
    value = unicodedata.normalize("NFKC", text)
    return (value.count("[") != value.count("]")
            and bool(re.search(r"\[\s*\d|\d\s*\]", value)))


def finish_ocr_review(analysis, check):
    """Resolve uncertain candidates before any translation request (also for old checkpoints)."""
    for record in analysis["regions"]:
        if record.get("status") == "offen" and _broken_numeric_bracket(record.get("original", "")):
            record.update(status="ocr_unsicher", reason="Unvollständige Zahlenklammer. Original bleibt erhalten.")
            for key in ("ocr_review_required", "text_confirmed", "ocr_local_confirmed", "reading"):
                record.pop(key, None)
    candidates = [record for record in analysis["regions"] if record.get("ocr_review_required")]
    for offset in range(0, len(candidates), 5):
        batch = candidates[offset:offset + 5]
        results = check(analysis["language"], [record["original"] for record in batch]) if check else [None] * len(batch)
        for record, plausible in zip(batch, results, strict=True):
            record.pop("ocr_review_required", None)
            if plausible is True:
                reason = "Baberu-Lesung lokal als plausibel eingestuft"
                if warning := record.get("position_warning"):
                    reason += " · " + warning
                record.update(text_confirmed=True, ocr_local_confirmed=True, reason=reason)
            else:
                reason = ("Baberu-Lesung lokal als unplausibel eingestuft" if plausible is False else
                          "Lokale OCR-Sprachprüfung nicht verfügbar; Original bleibt unverändert")
                record.update(status="ocr_unsicher", reason=reason)
                record.pop("reading", None)


UNCHANGED = "unverändert"


def unchanged_translation(original, translated):
    """Preserve identical text and minor typographic variations of short cries."""
    source = " ".join(original.split())
    plain = render.plain_text(translated)
    if source and source in (" ".join(translated.split()), plain):
        return True
    if source.lower() == plain.lower() and re.fullmatch(r"(?:[A-Za-z]+-){2,}[A-Za-z]*[.!?…]*", source):
        return True
    # Short cries often come back with normalized punctuation or letter spacing.
    key = _ocr_key(source)
    target = _ocr_key(plain)
    if ocr.vocalization(source) and ocr.vocalization(plain):
        return re.sub(r"(.)\1+", r"\1", key) == re.sub(r"(.)\1+", r"\1", target)
    return (key == target and len(key) <= 6
            and re.fullmatch(r"[a-zA-Z]+[.!?…~–—-]*", source) is not None)


def suspect_short_edit(original, translated):
    source, target = _ocr_key(original), _ocr_key(translated)
    return (3 <= len(source) <= 6 and len(source) == len(target)
            and re.fullmatch(r"[A-Z]+[.!?…~–—-]*", original.strip()) is not None
            and re.fullmatch(r"[A-Za-z]+[.!?…~–—-]*", translated.strip()) is not None
            and sum(a != b for a, b in zip(source, target)) == 1
            and (re.search(r"[-~…–—]{2,}", original) is not None
                 or re.search(r"[bcdfghjklmnpqrstvwxz]j$", target) is not None))


def _colored_rim(source):
    """Find colored art entering a rectangular crop around black text on white."""
    if not np.any(np.ptp(source, axis=2) > 24):
        return None
    content = source.min(axis=2) < 235
    if content.mean() > .4 or np.mean(source.max(axis=2) < 100) < .02:
        return None
    _, labels = cv2.connectedComponents(content.astype(np.uint8))
    edge = np.unique(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    colors = np.bincount(labels[np.ptp(source, axis=2) > 18], minlength=int(labels.max())+1)
    sizes = np.bincount(labels.ravel())
    art = edge[(edge > 0) & (colors[edge] >= 5) & (colors[edge] >= .5*sizes[edge])]
    if len(art):
        return np.isin(labels, art)


def _dialogue_interior(gray, region, reading):
    """Keep the text side of a contour with a hairline break in it."""
    if region.detected_text or not region.extra_outline or reading.vertical or len(reading.words) < 3:
        return region
    kernel = np.ones((3, 3), np.uint8)
    inner = cv2.erode(region.mask, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(inner)
    if count < 3 or np.count_nonzero(stats[1:, 4] > .1*inner.size) < 2:
        return region
    h, w = inner.shape
    centers = [(x+u//2, y+v//2) for x, y, u, v in reading.words]
    if any(not (0 <= x < w and 0 <= y < h) for x, y in centers):
        return region
    owner = labels[centers[0][1], centers[0][0]]
    if not owner or any(labels[y, x] != owner for x, y in centers):
        return region
    keep = cv2.dilate((labels == owner).astype(np.uint8), kernel) > 0
    ink = (region.crop(gray) < 155) & (region.mask > 0)
    # A second dense block could be another part of the same dialogue.
    retained = ink & keep
    if (np.count_nonzero(ink & ~keep) > .12*np.count_nonzero(ink)
            or any(not retained[max(y, 0):y+v, max(x, 0):x+u].any()
                   for x, y, u, v in reading.words)):
        return region
    return ocr.Region(region.box, np.where(keep, region.mask, 0).astype(np.uint8), extra_outline=True)


def _enclosing_balloon(gray, region, reading):
    """Look beyond a detector crop for a closed, text-only paper interior."""
    x, y, w, h = region.box
    if reading.vertical or not reading.words or max(w, h) > 320:
        return None
    margin = min(96, max(w, h))
    left, top = max(0, x-margin), max(0, y-margin)
    crop = gray[top:y+h+margin, left:x+w+margin]
    paper = (crop >= 215).astype(np.uint8)
    center = (float(x-left+w/2), float(y-top+h/2))
    for diameter in (1, 5):
        # A tiny break in the contour may join the paper to the panel.
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (diameter, diameter))
        clean = cv2.morphologyEx(paper, cv2.MORPH_OPEN, kernel)
        contours, hierarchy = cv2.findContours(clean, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        for i, contour in enumerate(contours):
            a, b, width, height = cv2.boundingRect(contour)
            if (hierarchy[0, i, 3] != -1 or min(a, b, crop.shape[1]-a-width, crop.shape[0]-b-height) < 2
                    or not .85*w <= width <= 2*w or not 1.15*h <= height <= 4*h
                    or cv2.pointPolygonTest(contour, center, False) <= 0):
                continue
            area = cv2.contourArea(contour)
            if area < .65*width*height or area < .89*cv2.contourArea(cv2.convexHull(contour)):
                continue
            mask = np.zeros((height, width), np.uint8)
            cv2.drawContours(mask, [contour - np.array([a, b], np.int32)], 0, 255, cv2.FILLED)
            balloon = ocr.Region((left+a, top+b, width, height), mask)
            words = [(l+x-left-a, t+y-top-b, u, v) for l, t, u, v in reading.words]
            if any(l < 0 or t < 0 or l+u > width or t+v > height for l, t, u, v in words):
                continue
            local = ocr.Reading(reading.language, reading.text, reading.confidence, words, False, reading.word_texts)
            ink = (balloon.crop(gray) < 155) & (mask > 0)
            if (not .015 < ink.mean() < .32 or np.any(ink & (render._word_areas(balloon, local) == 0))
                    or any(not ink[t:t+v, l:l+u].any() for l, t, u, v in words)):
                continue
            return balloon, local
    return None


def _edge_from_checkpoint(pixels, gray, region, parent, reading, text, fonts, threshold, *,
                          custom_fonts, dry_run):
    # Old all-row slices were stored for a tighter text layout, not to crop
    # the erase search. Restore a narrow margin in the parent and translate
    # the cached per-word coordinates, without invoking recognition again.
    if parent is not None:
        x, y, w, h = region.box
        px, py, pw, ph = parent.box
        pad = 4
        left, top = max(px, x-pad), max(py, y-pad)
        right, bottom = min(px+pw, x+w+pad), min(py+ph, y+h+pad)
        region = _slice_region(parent, (left, top, right-left, bottom-top))
        reading = ocr.Reading(reading.language, reading.text, reading.confidence,
                              [(a+x-left, b+y-top, c, d) for a,b,c,d in reading.words],
                              reading.vertical, reading.word_texts)
    if region.detected_text and reading.words:
        # A proposal box can end in the middle of a positioned word. Recover
        # only the small overshoot from the original page instead of clipping
        # it off the glyph stencil or expanding a whole area of art.
        x, y, w, h = region.box
        left = min(0, min(a for a, _, _, _ in reading.words))
        top = min(0, min(b for _, b, _, _ in reading.words))
        right = max(w, max(a+c for a, _, c, _ in reading.words))
        bottom = max(h, max(b+d for _, b, _, d in reading.words))
        overshoot = max(-left, -top, right-w, bottom-h)
        size = float(np.median([d for _, _, _, d in reading.words]))
        if (0 < overshoot <= max(3, min(24, round(size * .55))) and x+left >= 0 and y+top >= 0
                and x+right <= pixels.shape[1] and y+bottom <= pixels.shape[0]):
            region = detector.rectangle((x+left, y+top, right-left, bottom-top))
            reading = ocr.Reading(reading.language, reading.text, reading.confidence,
                                  [(a-left, b-top, c, d) for a,b,c,d in reading.words],
                                  reading.vertical, reading.word_texts)
    return render.replace_at_edge(pixels, gray, region, reading, text, fonts, threshold,
                                  custom_fonts=custom_fonts, dry_run=dry_run)


def _partial_end_marks(gray, proposals, candidates):
    """Keep a sentence intact if the eraser covers a dot but misses its stem."""
    blocked = set()
    for index, row in enumerate(proposals):
        if (row.get("glyph_mask") != "floating" or row["status"] != "offen"
                or not row.get("original", "").rstrip().endswith((".", "!", "?"))):
            continue
        x, y, w, h = row["box"]
        found = candidates.get((x, y, w, h))
        if not found:
            continue
        size = found.glyph_height
        ink = gray[y:y+h, x:x+w] < 165
        erased = ink & found.erase
        cols = np.flatnonzero(erased.any(axis=0))
        if not len(cols):
            continue
        stats = cv2.connectedComponentsWithStats((ink & ~found.erase).astype(np.uint8))[2]
        rays = (row.get("display_lettering") and found.display_ink is not None
                and display_lettering.background(gray[y:y+h, x:x+w], found.display_ink) == "rays")
        for a, b, u, v, _ in stats[1:]:
            # Only a stem reaching the final line can belong to its dot.
            # Speed lines often point at a letter on the following line.
            if rays and b+v < np.flatnonzero(found.display_ink.any(axis=1))[-1] - .6*size:
                continue
            if not (.6*size <= v <= 1.5*size and u <= .45*size and a <= cols[-1] < a+u+.35*size):
                continue
            below = erased[b+v:b+v+round(.6*size), a:a+u]
            if not below.any():
                continue
            blocked.add(index)
            # A separately detected continuation may share the same balloon.
            if index and row.get("panel") is not None:
                prev = proposals[index-1]
                if (prev["status"] == "offen" and prev.get("panel") == row["panel"]
                        and prev.get("original", "").rstrip().endswith(",") and not prev.get("sound_effect")):
                    l, t, width, height = prev["box"]
                    if l <= x and x+w <= l+width and t < y <= t+height < y+h/2:
                        blocked.add(index-1)
            break
    return blocked


def _retry_end_marks(pixels, proposals, blocked, translations, transcript, fonts, custom_fonts, dry_run):
    """Repair incomplete punctuation masks on saved drafts without repeating OCR."""
    active = [i for i, row in enumerate(proposals) if row["status"] == "offen"]
    targets = dict(zip(active, translations))
    entries = dict(zip(active, transcript))
    repaired = {}
    for i in sorted(blocked):
        if proposals[i].get("glyph_mask") != "floating":
            continue
        if i-1 in blocked:
            joined = plain_dialogue.joined_block(pixels, proposals, i)
            if not joined:
                continue
            box, block = joined
            mask, indices = block.mask, (i-1, i)
        else:
            row = proposals[i]
            x, y, w, h = box = row["box"]
            if any(j != i and x < a+u and a < x+w and y < b+v and b < y+h
                   for j, other in enumerate(proposals) for a, b, u, v in [other["box"]]):
                continue
            mask = bubble_lettering.manual_candidate(pixels, box)
            indices = (i,)
        if not mask:
            continue
        texts = []
        for j in indices:
            row = proposals[j]
            text, foreign = _german_text(targets[j])
            plain = render.plain_text(text)
            if (not row.get("text_confirmed") or row.get("position_warning") or row.get("sound_effect")
                    or foreign or not ocr.SCRIPT["en"].search(plain) or entries.get(j, {}).get("uncertain")
                    or row.get("baberu_recheck_status") == "kein_konsens" or _broken_numeric_bracket(row["original"])
                    or unchanged_translation(row["original"], targets[j]) or suspect_short_edit(row["original"], plain)):
                break
            texts.append(text)
        else:
            status, style, method = bubble_lettering.replace(
                pixels, detector.rectangle(tuple(box)), mask, " ".join(texts), fonts,
                compact=True, custom_fonts=custom_fonts, dry_run=dry_run)
            if status == "übersetzt":
                for j in indices:
                    repaired[j] = dict(status=status, font=style, cleanup=method, replacement_box=list(box),
                                       reason="Vollständige Buchstabenmaske mit Satzzeichen neu aufgebaut")
    return repaired



def typeset(image, analysis, translations, right_to_left, fonts, tight=False, custom_fonts=None, *,
            dry_run=False, force_text_at_edge=False, transcript=()):
    start = perf_counter()
    pixels, gray = _pixels(image)
    extended = analysis.get("extended", False)
    regions = {tuple(region.box): region for region in ocr.detect(gray, right_to_left, extended)}
    previous_regions = None
    outlined = ({candidate.box: candidate for candidate in outlined_text.detect(pixels, regions.values())}
                if any(proposal.get("detector") == "outlined" and proposal["status"] == "offen"
                       for proposal in analysis["regions"]) else {})
    dark = ({c.box: c for c in free_rows.detect(gray)}
            if any(r.get("glyph_mask") == "floating" and r["status"] == "offen"
                   for r in analysis["regions"]) else {})
    for proposal in analysis["regions"]:
        if proposal.get("glyph_mask") in {"dark", "halo", "caption", "screen"} and proposal["status"] == "offen":
            box = tuple(proposal["box"])
            build = {"halo": dark_lettering.outlined_candidate, "caption": dark_lettering.caption_candidate,
                     "screen": dark_lettering.screened_caption, "dark": dark_lettering.candidate_from_box}
            dark[box] = build[proposal["glyph_mask"]](pixels, box)
    records = []
    blocked = _partial_end_marks(gray, analysis["regions"], dark) if dark else set()
    repaired = {}
    if blocked and force_text_at_edge:
        translations, transcript = list(translations), list(transcript)
        repaired = _retry_end_marks(pixels, analysis["regions"], blocked, translations, transcript,
                                    fonts, custom_fonts, dry_run)
    results = iter(translations)
    review = iter(transcript)
    for index, proposal in enumerate(analysis["regions"]):
        record = {key: value for key, value in proposal.items() if key != "reading"}
        if proposal["status"] == "offen":
            raw = next(results)
            entry = next(review, {})
            text, foreign_letters = _german_text(raw)
            plain = render.plain_text(text)
            if index in repaired:
                record.update(german=plain, **repaired[index])
                if text != plain:
                    record["formatted_german"] = text
            elif index in blocked:
                if force_text_at_edge:
                    record["replacement_warning"] = "Auch die neue Maske trennt Satzzeichen und Zeichnung nicht sicher oder der Text passt nicht."
                record.update(status="tinte_am_rand", german=plain,
                              reason="Satz bleibt im Original, weil die Maske das Satzzeichen nur teilweise erfasst.")
            elif (_broken_numeric_bracket(proposal["original"]) or
                    proposal.get("baberu_recheck_status") == "kein_konsens" or
                    (entry.get("uncertain") and proposal.get("ocr_local_confirmed"))):
                record.update(status="ocr_unsicher", reason="Widersprüchliche Lesung. Texterkennung erneut ausführen.")
                record.pop("text_confirmed", None)
            elif unchanged_translation(proposal["original"], raw):
                record.update(status=UNCHANGED, german=" ".join(proposal["original"].split()))
            elif suspect_short_edit(proposal["original"], plain):
                record.update(status="kurztext_unsicher", german=plain)
            elif plain_dialogue.incomplete_positions(pixels, proposal):
                record.update(status="ocr_unsicher", german=plain,
                              reason="Die Wortpositionen decken eine Textzeile nur teilweise ab. Texterkennung erneut ausführen.")
                record.pop("text_confirmed", None)
            elif (not proposal.get("glyph_mask") and not proposal.get("region_slice")
                  and ocr.panel_sized(proposal["box"], gray.shape)):
                record.update(status="bildbereich_unsicher", german=plain)
            elif (proposal.get("region_slice") and not proposal.get("edge_sliver") and
                    proposal.get("reason", "").startswith("Nur sicher lokalisierte Zeilen")):
                # Older OCR files could contain a cropped-out subset of a
                # bubble. They must not be partially repainted on a render rerun.
                record.update(status="tinte_am_rand", german=plain)
                if force_text_at_edge:
                    record["replacement_warning"] = "Gespeicherte Lesung enthält nur einen Teil der Blase. Texterkennung erneut ausführen."
            elif foreign_letters:
                record["status"] = "übersetzung_unplausibel"
            elif not any(character.isalpha() for character in plain):
                record["status"] = "übersetzung_leer"
            elif not ocr.SCRIPT["en"].search(plain):
                record["status"] = "übersetzung_unplausibel"
            elif record.get("sound_effect") and _letters(plain) == _letters(proposal["original"]):
                record["status"] = "soundeffekt"
            else:
                box = tuple(proposal["box"])
                try_force = bool(force_text_at_edge and proposal.get("text_confirmed")
                                 and not proposal.get("position_warning"))
                options = dict(custom_fonts=custom_fonts, dry_run=dry_run, compact=try_force)
                if proposal.get("glyph_mask") == "manual":
                    parent = detector.rectangle(box)
                    found = bubble_lettering.manual_candidate(pixels, box, proposal.get("previous_box"))
                    status, style, method = (bubble_lettering.replace(pixels, parent, found, text, fonts, **options)
                                             if found else ("keine_tintenmaske", None, None))
                elif proposal.get("glyph_mask") == "rim_paragraph":
                    parent = detector.rectangle(box)
                    block = plain_dialogue.rim_paragraph(parent.crop(pixels))
                    status, style, method = (bubble_lettering.replace(pixels, parent, block.mask, text, fonts, **options)
                                             if block else ("keine_tintenmaske", None, None))
                elif proposal.get("glyph_mask") == "plain_paragraph":
                    parent = detector.rectangle(box)
                    block = plain_dialogue.detect(parent.crop(pixels), paired=proposal.get("paired_paragraph", False),
                                                  leading=proposal.get("leading_shout", False))
                    status, style, method = (bubble_lettering.replace(pixels, parent, block.mask, text, fonts, **options)
                                             if block else ("keine_tintenmaske", None, None))
                elif proposal.get("glyph_mask") == "screen_dialogue":
                    found = next((block for block in screen_dialogue.groups(gray, proposal["screen_parent"])
                                  if block.box == box), None)
                    status, style, method = (screen_dialogue.replace(pixels, found, text, fonts, **options)
                                             if found else ("keine_tintenmaske", None, None))
                elif proposal.get("glyph_mask") in {"small_print", "small_paragraph", "measurement_label"}:
                    build = {"small_print": small_print.detect, "small_paragraph": small_print.paragraph,
                             "measurement_label": measurement_label.detect}
                    found = build[proposal["glyph_mask"]](pixels, box)
                    if re.findall(r"\d+", plain) != re.findall(r"\d+", proposal["original"]):
                        status, style, method = "zahlen_abweichend", None, None
                        record["reason"] = "Zahlen im Zieltext weichen von der bestätigten Lesung ab"
                    elif found and proposal["glyph_mask"] == "measurement_label":
                        status, style, method = measurement_label.replace(
                            pixels, found, text, proposal.get("units"), fonts, **options)
                        if status == "bildbereich_unsicher":
                            record["reason"] = "Maßeinheiten im Zieltext nicht unverändert übernommen"
                    else:
                        status, style, method = (small_print.replace(pixels, found, text, fonts, **options)
                                                 if found else ("keine_tintenmaske", None, None))
                elif proposal.get("glyph_mask") == "art_caption":
                    found = art_caption.detect(gray, box)
                    status, style, method = (art_caption.replace(pixels, found, text, fonts, **options)
                                             if found else ("keine_tintenmaske", None, None))
                elif proposal.get("glyph_mask") == "stacked":
                    parent = detector.rectangle(box)
                    column = stacked_text.column(parent.crop(gray))
                    status, style, method = (stacked_text.replace(parent.crop(pixels), column, text, fonts,
                                                                 custom_fonts, dry_run)
                                             if column else ("keine_tintenmaske", None, None))
                elif proposal.get("glyph_mask") == "footer":
                    found = footer_lettering.candidate_from_box(pixels, box)
                    status, style, method = (footer_lettering.replace(pixels, found, text, fonts, **options)
                                             if found else ("keine_tintenmaske", None, None))
                elif proposal.get("detector") == "outlined" or proposal.get("glyph_mask") in {"dark", "halo", "floating", "caption", "screen"}:
                    colored = proposal.get("detector") == "outlined"
                    candidate = (outlined if colored else dark).get(box)
                    replacement = outlined_text.replace if colored else dark_lettering.replace
                    if not colored and candidate and candidate.display_ink is not None:
                        replacement = display_lettering.replace
                    status, style, method = (replacement(pixels, candidate, text, fonts, **options)
                                             if candidate else ("keine_tintenmaske", None, None))
                elif proposal.get("glyph_mask") in {"bubble", "bubble_rim", "rows", "single", "dense", "paired_labels"}:
                    parent = detector.rectangle(box) if proposal.get("detector") else regions.get(box)
                    container = None
                    if proposal.get("region_slice"):
                        container = regions.get(tuple(proposal["region_slice"]))
                        parent = _slice_region(container, box) if container else None
                    found = None
                    if container and proposal["glyph_mask"] == "paired_labels":
                        found = dict(bubble_lettering.paired_labels(gray, container)).get(box)
                    elif parent and proposal["glyph_mask"] == "single":
                        found = bubble_lettering.single_candidate(gray, parent)
                    elif parent and proposal["glyph_mask"] == "dense":
                        found = bubble_lettering.dense_label(gray, parent)
                        if _colored_rim(parent.crop(pixels)) is not None:
                            found = None
                    elif parent:
                        found = (bubble_lettering.row_candidate(gray, parent, split=bool(proposal.get("region_slice")))
                                 if proposal["glyph_mask"] == "rows"
                                 else bubble_lettering.candidate(gray, parent, open_rim=proposal["glyph_mask"] == "bubble_rim"))
                        if found is not None and parent.detected_text:
                            rim = _colored_rim(parent.crop(pixels))
                            if rim is not None:
                                found.safe[rim] = 0
                                found.erase[rim] = False
                    sibling_ink = None
                    if (found and getattr(found, "leading_dash", False)
                            and not re.match(r"^[-‐‑–—―]", proposal.get("original", "").strip())):
                        found = None
                    if found and proposal["glyph_mask"] == "rows" and proposal.get("region_slice"):
                        others = [p for p in analysis["regions"] if p is not proposal
                                  and p.get("glyph_mask") == "rows" and p["status"] == "offen"
                                  and p.get("region_slice") == proposal["region_slice"]]
                        if len(others) == 1:
                            sibling = _slice_region(container, tuple(others[0]["box"]))
                            other = bubble_lettering.row_candidate(gray, sibling, split=True)
                            if other and abs(found.height-other.height) <= 1:
                                sibling_ink = other.letters
                    status, style, method = (bubble_lettering.replace(pixels, parent, found, text, fonts,
                                                                     sibling_ink=sibling_ink, **options)
                                             if found else ("keine_tintenmaske", None, None))
                else:
                    status = None
                if status is not None:
                    if status == "text_passt_nicht" and try_force:
                        record["replacement_warning"] = "Auch der engere Satz passt nicht in die bestätigte Fläche."
                    record.update(status=status, german=plain, font=style, cleanup=method)
                    if text != plain:
                        record["formatted_german"] = text
                    records.append(record)
                    continue
                reading = ocr.Reading(**proposal["reading"])
                region = detector.rectangle(box) if proposal.get("detector") else regions.get(box)
                parent = None
                if source_box := proposal.get("region_slice"):
                    parent = regions.get(tuple(source_box))
                    if parent is None:
                        if previous_regions is None:
                            previous_regions = {item.box: item for item in ocr.detect(gray, right_to_left, extended, split=False)}
                        parent = previous_regions.get(tuple(source_box))
                    region = _slice_region(parent, box) if parent else None
                if region is None:
                    if previous_regions is None:
                        previous_regions = {item.box: item for item in ocr.detect(gray, right_to_left, extended, split=False)}
                    region = previous_regions.get(box)
                if region is None:
                    raise ValueError("Textregion passt nicht zum gespeicherten OCR-Ergebnis.")
                if not proposal.get("region_slice") and not proposal.get("contact_dialogue"):
                    interior = _dialogue_interior(gray, region, reading)
                    if interior is not region:
                        region = interior
                        try_force = False
                if contact_dialogue.clipped_row(gray, region, reading):
                    record.update(status="tinte_am_rand", reason="Schrift am Blasenrand nicht sicher trennbar")
                    records.append(record)
                    continue
                rim = _colored_rim(region.crop(pixels)) if region.detected_text else None
                if rim is not None:
                    # The detected rectangle may include colored corners that
                    # even the word localizer mistakes for short words.
                    region = ocr.Region(region.box, np.where(rim, 0, region.mask).astype(np.uint8),
                                        detected_text=True)
                threshold = ocr.ink_threshold(region.crop(gray), region.mask, extended)
                contact = (contact_dialogue.candidate(gray, region, reading, threshold,
                                                      allow_position_repair=bool(try_force))
                           if proposal.get("contact_dialogue") or (proposal.get("region_slice") and
                                                                  proposal.get("text_confirmed")) else None)

                def normal(probe):
                    return render.replace(pixels, gray, region, reading, text, fonts, threshold,
                                          tight=tight, custom_fonts=custom_fonts, dry_run=probe, compact=try_force,
                                          allow_edge_sliver=bool(proposal.get("edge_sliver")),
                                          allow_rim_clip=rim is None and bool(proposal.get("text_confirmed")))

                if contact is not None:
                    status, style, method = contact_dialogue.replace(pixels, region, contact, text, fonts, **options)
                    if method == "rand_erzwungen":
                        record["replacement_warning"] = "Text am Rand eingesetzt; Zeichnung lokal übermalt."
                elif proposal.get("contact_dialogue"):
                    status, style, method = "tinte_am_rand", None, None
                else:
                    # For opt-in, inspect without changing the source first:
                    # a prior 'success with clipping' can still leave English
                    # ink and would otherwise hide the requested fallback.
                    status, style, method = normal(dry_run or try_force)
                recovered_normally = False
                enclosed = None
                if (rim is None and contact is None and region.detected_text and not proposal.get("contact_dialogue")
                        and status in {"tinte_am_rand", "text_passt_nicht", "kein_sicherer_hintergrund"}
                        and proposal.get("text_confirmed") and reading.language == "en"):
                    enclosed = _enclosing_balloon(gray, region, reading)
                    if enclosed:
                        balloon, local = enclosed
                        status, style, method = render.replace(pixels, gray, balloon, local, text, fonts,
                                                              enclosed_paper=True, **options)
                        recovered_normally = status == "übersetzt"
                if (not enclosed and rim is None and status in {"tinte_am_rand", "text_passt_nicht"} and proposal.get("detector") in {"koharu", "comic"}
                        and proposal.get("text_confirmed") and reading.language == "en"
                        and (recovered := dark_lettering.positioned_candidate(pixels, region, reading))):
                    repaired = dark_lettering.replace(pixels, recovered, text, fonts, **options)
                    if repaired[0] == "übersetzt":
                        status, style, method = repaired
                        recovered_normally = True
                if (status == "tinte_am_rand" and region.detected_text
                        and (proposal.get("plain_verified") or proposal.get("plain_pair_verified"))):
                    block = plain_dialogue.detect(region.crop(pixels), paired=proposal.get("plain_pair_verified", False))
                    if block:
                        status, style, method = bubble_lettering.replace(
                            pixels, region, block.mask, text, fonts, **options)
                        recovered_normally = status == "übersetzt"
                if status == "tinte_am_rand" and proposal.get("rim_verified"):
                    parent = detector.rectangle(box)
                    block = plain_dialogue.rim_paragraph(parent.crop(pixels))
                    if block:
                        status, style, method = bubble_lettering.replace(
                            pixels, parent, block.mask, text, fonts, **options)
                        recovered_normally = status == "übersetzt"
                forced = None
                if not enclosed and try_force and rim is None and (status in {"tinte_am_rand", "text_passt_nicht", "kein_sicherer_hintergrund"} or (
                        status == "übersetzt" and contact is None and
                        (proposal.get("edge_sliver") or "rand_geclippt" in (method or "").split("+")))):
                    forced = _edge_from_checkpoint(pixels, gray, region, parent, reading, text, fonts, threshold,
                                                   custom_fonts=custom_fonts, dry_run=dry_run)
                if forced is not None:
                    status, style, method = forced
                    record["replacement_warning"] = "Text am Rand eingesetzt; Zeichnung lokal übermalt."
                elif try_force and not dry_run and contact is None and status == "übersetzt" and not recovered_normally:
                    status, style, method = normal(False)
                if force_text_at_edge and forced is None and status in {
                        "tinte_am_rand", "text_passt_nicht", "kein_sicherer_hintergrund"}:
                    if not try_force:
                        record["replacement_warning"] = (
                            "Original beibehalten: Gespeicherte Lesung oder Buchstabenpositionen sind nicht bestätigt.")
                    elif status == "text_passt_nicht":
                        record["replacement_warning"] = "Auch der engere Satz passt nicht in die bestätigte Fläche."
                    else:
                        record["replacement_warning"] = (
                            "Original beibehalten: Der Rand lässt sich nicht auf die gespeicherten Buchstaben begrenzen.")
                if method and method.endswith("+enger_satz"):
                    method = method.removesuffix("+enger_satz")
                    record["tight_typesetting"] = True
                record.update(status=status, german=plain, font=style, cleanup=method)
                if text != plain:
                    record["formatted_german"] = text
        records.append(record)
    return Image.fromarray(pixels), records, seconds(start)


def _letters(text):
    return "".join(character for character in text.casefold() if character.isalpha())
