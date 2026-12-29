"""Independent visual cross-check of complete English lines on flat white paper."""
import os
import re
import subprocess
import unicodedata
from dataclasses import dataclass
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


def detect(rgb):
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
    if not 3 <= len(bands) <= 10:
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
        if (min(top, h-bottom, left, w-right) < 2 or right-left < 1.5*size
                or np.diff(cols).max(initial=0) > size or abs(left+right-w) > 2*size
                or protected[top:bottom, left:right].any()):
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


def confirm(found, original, assets, tesseract, *, verified):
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
        line = _vote(first, second, expected)
        if not line or not re.fullmatch(r"[a-zA-Z ,.!?*'’…:“”;/\"-]+", line):
            return None
        lines.append(line)
    return " ".join(lines)


def review(pixels, records, assets, tesseract):
    for row in records:
        original = row.get("original") or ""
        verified = row["status"] == "offen" and row.get("text_confirmed") and bool(row.get("reading"))
        disputed = row["status"] == "ocr_unsicher" and row.get("baberu_recheck_status") == "kein_konsens"
        if (not (verified or disputed) or row.get("detector") != "koharu" or row.get("vertical")
                or row.get("glyph_mask") or row.get("sound_effect") or row.get("region_slice")
                or row.get("position_warning") or row.get("contact_dialogue")
                or len(_words(original)) < 5 or any(c.isdigit() for c in original)):
            continue
        x, y, w, h = row["box"]
        # A second detector may already own part of the paragraph. Do not
        # replace across another released balloon, even with matching words.
        if any(other is not row and other["status"] == "offen"
               and max(0, min(x+w, l+u)-max(x, l)) * max(0, min(y+h, t+v)-max(y, t)) > .2*min(w*h, u*v)
               for other in records for l, t, u, v in [other["box"]]):
            continue
        crop = pixels[y:y+h, x:x+w]
        if verified and not np.any(np.ptp(crop, axis=2) > 24):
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
