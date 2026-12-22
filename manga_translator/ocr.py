"""Detect bounded light text regions and locate ink with Tesseract."""

import csv
import io
import os
import re
import subprocess
from dataclasses import dataclass

import cv2
import numpy as np


OCR_PROFILES = {"en": ("eng",), "ja": ("jpn",), "zh": ("chi_sim", "chi_tra")}
SCRIPT = {
    "en": re.compile(r"[A-Za-z]"),
    "ja": re.compile(r"[\u3040-\u30ff\u3400-\u9fff]"),
    "ko": re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]"),
    "zh": re.compile(r"[\u3400-\u9fff]"),
}
SFX = {
    "bang", "boom", "crash", "thud", "whoosh", "splash", "click", "clack", "buzz",
    "slam", "wham", "zap", "bam", "krak", "ドン", "ドーン", "バン", "ガタン", "ドキドキ",
    "쿵", "쾅", "탁", "砰", "轰", "轟", "咚",
}


@dataclass
class Region:
    box: tuple[int, int, int, int]
    mask: np.ndarray
    detected_text: bool = False
    extra_outline: bool = False
    known_sound_effect: bool = False

    def crop(self, pixels):
        x, y, width, height = self.box
        return pixels[y:y + height, x:x + width]


@dataclass
class Reading:
    language: str
    text: str
    confidence: float
    words: list[tuple[int, int, int, int]]
    vertical: bool
    word_texts: list[str] | None = None


def panel_sized(box, shape):
    """Exclude broad panel interiors before they hide smaller text proposals."""
    _, _, w, h = box
    height, width = shape[:2]
    return (min(w, h) >= 145 and
            (w > width * .62 or (w * h > height * width * .065 and min(w, h) > min(shape[:2]) * .28)))


def _outlined_regions(gray, threshold, conservative):
    light = cv2.inRange(gray, threshold, 255)
    contours, hierarchy = cv2.findContours(light, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return

    height, width = gray.shape
    for index, contour in enumerate(contours):
        if hierarchy[0, index, 3] != -1:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        min_side, max_side = ((max(28, min(gray.shape) * 0.035), min(gray.shape) * 0.11)
                              if conservative else (23, max(43, min(gray.shape) * 0.055)))
        if min(w, h) < min_side or max(w, h) < max_side or min(x, y, width - x - w, height - y - h) < 2:
            continue
        if panel_sized((x, y, w, h), gray.shape):
            continue
        area = cv2.contourArea(contour)
        if not ((0.50 if conservative else 0.46) * w * h < area < 0.32 * height * width):
            continue
        if area < (0.89 if conservative else 0.80) * cv2.contourArea(cv2.convexHull(contour)):
            continue
        mask = np.zeros((h, w), np.uint8)
        cv2.drawContours(mask, [contour - np.array([x, y], np.int32)], 0, 255, cv2.FILLED)
        outer = np.zeros((h + 4, w + 4), np.uint8)
        outer[2:-2, 2:-2] = mask
        ring = cv2.dilate(outer, np.ones((5, 5), np.uint8)) > outer
        neighborhood = gray[y - 2:y + h + 2, x - 2:x + w + 2]
        if np.mean(neighborhood[ring] < threshold) < (0.68 if conservative else 0.61):
            continue
        yield Region((x, y, w, h), mask)


def covered(candidate, existing, threshold=0.68):
    x, y, w, h = candidate
    for xx, yy, ww, hh in (region.box for region in existing):
        intersection = max(0, min(x + w, xx + ww) - max(x, xx)) * max(0, min(y + h, yy + hh) - max(y, yy))
        if intersection >= threshold * min(w * h, ww * hh):
            return True
    return False


def _split_touching(region):
    height, width = region.mask.shape
    if min(height, width) < 70:
        return [region]
    padded = cv2.copyMakeBorder(region.mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    distance = cv2.distanceTransform(padded, cv2.DIST_L2, 5)[1:-1, 1:-1]
    core = (distance >= min(height, width) * 0.13).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(core)
    large = [index for index, row in enumerate(stats[1:], 1) if row[4] > height * width * 0.045]
    if len(large) != 2:
        return [region]
    seeds = np.isin(labels, large)
    _, nearest = cv2.distanceTransformWithLabels((~seeds).astype(np.uint8), cv2.DIST_L2, 5,
                                                  labelType=cv2.DIST_LABEL_CCOMP)
    result = []
    x, y, _, _ = region.box
    for index in large:
        label = nearest[labels == index][0]
        mask = np.where((nearest == label) & (region.mask > 0), 255, 0).astype(np.uint8)
        left, top, w, h = cv2.boundingRect(mask)
        result.append(Region((x + left, y + top, w, h), mask[top:top+h, left:left+w],
                             extra_outline=region.extra_outline))
    return result


def dark_balloons(gray):
    """Find enclosed dark interiors with the same geometry as light balloons."""
    for region in _outlined_regions(255 - gray, 168, False):
        yield from _split_touching(region)


def _screen_leak(gray, parent, child, bands):
    """A pale connection can pull tall artwork into a balloon's text mask."""
    x, y, w, h = parent.box
    a, b, width, height = child.box
    if not .25*w*h < width*height < .72*w*h:
        return False
    outside = parent.mask > 0
    overlap = outside[b-y:b-y+height, a-x:a-x+width]
    if np.mean(overlap[child.mask > 0]) < .97:
        return False
    overlap[child.mask > 0] = False
    other = outside & (parent.crop(gray) < 155)
    stats = cv2.connectedComponentsWithStats(other.astype(np.uint8))[2][1:]
    typical = np.median([len(band) for band in bands])
    return bool(np.any(stats[:, cv2.CC_STAT_HEIGHT] >= 3*typical))


def _nested_balloons(gray, regions, inner):
    """A pale screen may connect two white balloons to the panel frame."""
    for parent in regions:
        x, y, w, h = parent.box
        rectangular = parent.mask.mean() >= .9*255
        children = []
        tighter = []
        for region in inner:
            a, b, width, height = region.box
            if not (x <= a and y <= b and a+width <= x+w and b+height <= y+h
                    and .07*w*h < width*height < .72*w*h):
                continue
            ink = (region.crop(gray) < 155) & (region.mask > 0)
            if not .02 < ink.mean() < .3:
                continue
            rows = np.flatnonzero(ink.any(axis=1))
            bands = np.split(rows, np.flatnonzero(np.diff(rows) > 2)+1)
            if 2 <= len(bands) <= 10 and all(5 <= len(band) <= 40 for band in bands):
                if (rectangular and x < a and y < b and a+width < x+w and b+height < y+h
                        and width*height < .6*w*h and not covered(region.box, children, .1)):
                    region.extra_outline = True
                    children.append(region)
                if _screen_leak(gray, parent, region, bands):
                    tighter.append(region)
        if len(children) >= 2:
            yield from children
        elif len(tighter) == 1 and not rectangular:
            tighter[0].extra_outline = True
            yield tighter[0]
        else:
            yield parent


def detect(gray: np.ndarray, right_to_left: bool, extended=False, split=True) -> list[Region]:
    regions = list(_outlined_regions(gray, 168, True))
    if extended:
        for threshold in (150, 195, 168, 210, 225):
            outlines = list(_outlined_regions(gray, threshold, False))
            if split and threshold == 225:
                regions = list(_nested_balloons(gray, regions, outlines))
            for region in outlines:
                if not covered(region.box, regions):
                    region.extra_outline = True
                    regions.append(region)
    if split and extended:
        regions = [part for region in regions for part in _split_touching(region)]
    return sort_regions(regions, right_to_left)


def sort_regions(regions, right_to_left):
    # Group overlapping vertical centers before applying horizontal reading direction.
    rows = []
    for region in sorted(regions, key=lambda item: item.box[1] + item.box[3] / 2):
        _, y, _, h = region.box
        center = y + h / 2
        if rows and abs(rows[-1][0] - center) < min(rows[-1][1], h) * 0.55:
            rows[-1][2].append(region)
        else:
            rows.append((center, h, [region]))
    return [
        region for _, _, row in rows
        for region in sorted(row, key=lambda item: item.box[0], reverse=right_to_left)
    ]


def _position_boxes(binary, tesseract, data, profile, segmentation, scale=1, shear=0.0):
    ink = cv2.findNonZero(255 - binary)
    x, y, width, height = cv2.boundingRect(ink)
    margin = 14
    cropped = binary[y:y + height, x:x + width]
    if shear:
        transform = np.float32([[1, shear, 0], [0, 1, 0]])
        cropped = cv2.warpAffine(cropped, transform, (width + int(shear * height) + 1, height), borderValue=255)
    if scale > 1:
        cropped = cv2.resize(cropped, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    cropped = cv2.copyMakeBorder(cropped, margin, margin, margin, margin, cv2.BORDER_CONSTANT, value=255)
    encoded = cv2.imencode(".png", cropped)[1].tobytes()
    process = subprocess.run(
        [tesseract, "stdin", "stdout", "--tessdata-dir", str(data), "-l", profile,
         "--psm", str(segmentation), "--dpi", "150", "-c", "tessedit_create_tsv=1"],
        input=encoded, capture_output=True, timeout=30, check=False,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if process.returncode:
        raise RuntimeError(process.stderr.decode("utf-8", "replace").strip())
    rows = csv.DictReader(io.StringIO(process.stdout.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE)
    if not rows.fieldnames or not {"level", "left", "top", "width", "height"} <= set(rows.fieldnames):
        raise RuntimeError("Tesseract lieferte keine Positionsdaten.")
    boxes = []
    for row in rows:
        # Deliberately ignore the recognized strings and confidence; only geometry is consumed.
        if int(row["level"]) != 5:
            continue
        left = (int(row["left"]) - margin) // scale
        top = (int(row["top"]) - margin) // scale
        width = (int(row["width"]) + scale - 1) // scale
        height = (int(row["height"]) + scale - 1) // scale
        if shear:
            right = left + width - int(shear * top)
            left -= int(np.ceil(shear * (top + height)))
            width = right - left
        if width > 0 and height > 0:
            boxes.append((x + left, y + top, width, height))
    return boxes


def ink_threshold(cropped, mask, adaptive):
    if not adaptive:
        return 155
    return min(155, int(np.median(cropped[mask > 0])) - 24)


def positioning_ink(gray, region, adaptive):
    cropped = region.crop(gray)
    clearance = cv2.distanceTransform(cv2.copyMakeBorder(
        region.mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0), cv2.DIST_L2, 3)[1:-1, 1:-1]
    inset = max(3, round(min(cropped.shape) * 0.045))
    return (cropped < ink_threshold(cropped, region.mask, adaptive)) & (clearance >= inset)


def positions(ink, tesseract, data, language):
    """Rank the attempts geometrically, without depending on the OCR text."""
    count = np.count_nonzero(ink)
    if count < 10:
        return [], False
    binary = np.where(ink, 0, 255).astype(np.uint8)
    y, x = np.where(ink)
    tall = np.ptp(y) > np.ptp(x) * 1.15
    initial = [(name, 6, 1, 0.) for name in OCR_PROFILES[language]]
    if tall and language != "en":
        initial.insert(0, (OCR_PROFILES[language][0] + "_vert", 5, 1, 0.))
    fallback = [(OCR_PROFILES[language][0], 6, 2, 0.),
                (OCR_PROFILES[language][0], 11, 1, 0.)]
    if language == "en":
        fallback.append((OCR_PROFILES[language][0], 6, 2, .28))
    best = (0., [], False)
    for profile, psm, scale, shear in initial + fallback:
        boxes = _position_boxes(binary, tesseract, data, profile, psm, scale, shear)
        mask = np.zeros(ink.shape, np.uint8)
        for left, top, width, height in boxes:
            cv2.rectangle(mask, (left - 1, top - 1), (left + width, top + height), 1, cv2.FILLED)
        coverage = np.count_nonzero(ink & (mask > 0)) / count
        if coverage > best[0]:
            best = coverage, boxes, psm == 5
        if coverage >= .88:
            break
    return best[1:]


def preferred_language(texts):
    counts = {code: sum(len(SCRIPT[code].findall(text)) for text in texts)
              for code in ("en", "ja", "zh")}
    if counts["ja"] > counts["zh"]:
        return "ja" if counts["ja"] >= counts["en"] else "en"
    return "zh" if counts["zh"] > counts["en"] else "en"


def vocalization(text):
    if not text.isascii() and any(c.isalpha() and not c.isascii() for c in text):
        return False
    letters = re.sub("[^a-z]", "", text.lower())
    sounds = re.findall("[a-z]+", text.lower())
    if (len(sounds) >= 2 and any("gh" in word for word in sounds)
            and all(re.fullmatch(r"[coghstu]{4,}", word) and ("gh" in word or "cou" in word) for word in sounds)):
        return True
    return bool(re.fullmatch(r"(?:(?:ha|he|hi|ho){2,}|(?:geh)?y?a?h?a+(?:h+a+){2,}h*|"
                             r"[gdwyhr]*[aeiou]{3,}h*|[ghmra]{1,3}h{3,})", letters))


def is_sound_effect(text: str) -> bool:
    tokens = re.findall(r"[^\W\d_]+", text.casefold())
    return bool(tokens) and all(token in SFX for token in tokens)
