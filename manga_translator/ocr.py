"""Detect bounded light text regions and recognize their contents."""

import csv
import io
import os
import re
import subprocess
from dataclasses import dataclass

import cv2
import numpy as np


OCR_PROFILES = {"en": ("eng",), "ja": ("jpn",), "ko": ("kor",), "zh": ("chi_sim", "chi_tra")}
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


def detect(gray: np.ndarray, right_to_left: bool, extended=False, split=True) -> list[Region]:
    regions = list(_outlined_regions(gray, 168, True))
    if extended:
        for threshold in (150, 195, 168, 210, 225):
            for region in _outlined_regions(gray, threshold, False):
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


def _recognize(binary, tesseract, data, profile, language, segmentation, scale=1, shear=0.0) -> Reading | None:
    vertical = segmentation == 5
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
    if not rows.fieldnames or "text" not in rows.fieldnames:
        raise RuntimeError("Tesseract lieferte keine TSV-Daten.")
    words, texts, confidences = [], [], []
    for row in rows:
        text = (row["text"] or "").strip()
        if not text or int(row["level"]) != 5:
            continue
        left = (int(row["left"]) - margin) // scale
        top = (int(row["top"]) - margin) // scale
        width = (int(row["width"]) + scale - 1) // scale
        height = (int(row["height"]) + scale - 1) // scale
        if shear:
            right = left + width - int(shear * top)
            left -= int(np.ceil(shear * (top + height)))
            width = right - left
        words.append((x + left, y + top, width, height))
        texts.append(text)
        if any(character.isalnum() for character in text):
            confidences.append((float(row["conf"]), len(text)))
    if not confidences:
        return None
    if language == "ko" and not vertical:
        joined = _korean_spacing(texts, words)
    else:
        joined = (" " if language == "en" else "").join(texts)
    script_characters = SCRIPT[language].findall(joined)
    if not script_characters and not is_sound_effect(joined):
        return None
    script_fraction = len(script_characters) / sum(character.isalnum() for character in joined)
    confidence = sum(conf * length for conf, length in confidences) / sum(length for _, length in confidences)
    score = confidence * script_fraction
    if vertical:
        score = min(100, score + 5)
    if len(script_characters) == 1 and score < 80 and not is_sound_effect(joined):
        return None
    return Reading(language, joined, score, words, vertical, texts)


def _korean_spacing(texts, words):
    # Tesseract may split one Hangul word into individual syllables. Keep gaps
    # large enough to have been a space in the original horizontal text.
    gap = max(4, np.median([word[3] for word in words]) * 0.22)
    result = texts[0]
    prev_x, prev_y, width, prev_height = words[0]
    edge = prev_x + width
    for text, (x, y, width, height) in zip(texts[1:], words[1:], strict=True):
        new_line = abs(y - prev_y) > min(prev_height, height) * 0.6
        if new_line or x - edge >= gap:
            result += " "
        result += text
        edge = x + width if new_line else max(edge, x + width)
        prev_y, prev_height = y, height
    return result


def ink_threshold(cropped, mask, adaptive):
    if not adaptive:
        return 155
    return min(155, int(np.median(cropped[mask > 0])) - 24)


def readings(gray, region, tesseract, data, source, adaptive=False) -> list[Reading]:
    cropped = region.crop(gray)
    clearance = cv2.distanceTransform(
        cv2.copyMakeBorder(region.mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0),
        cv2.DIST_L2, 3,
    )[1:-1, 1:-1]
    inset = max(3, round(min(cropped.shape) * 0.05))
    dark = (cropped < ink_threshold(cropped, region.mask, adaptive)) & (clearance >= inset)
    if np.count_nonzero(dark) < 13:
        return []
    binary = np.where(dark, 0, 255).astype(np.uint8)
    y, x = np.where(dark)
    ink_is_tall = np.ptp(y) > np.ptp(x) * 1.15
    results = []
    languages = OCR_PROFILES if source == "auto" else [source]
    small_outline = region.extra_outline and min(np.ptp(x), np.ptp(y)) < 22
    for language in languages:
        retry_english = adaptive and language == "en" and max(cropped.shape) <= 500
        retry_confidence = 83 if retry_english else 67
        for profile in OCR_PROFILES[language]:
            result = _recognize(binary, tesseract, data, profile, language, 6)
            if (small_outline or retry_english) and (result is None or result.confidence < retry_confidence):
                alternative = _recognize(binary, tesseract, data, profile, language, 6, scale=2)
                if alternative and (result is None or alternative.confidence > result.confidence):
                    result = alternative
            if adaptive and language == "en" and not region.detected_text and (
                result is None or result.confidence < 54 or (region.extra_outline and result.confidence < 64)
            ):
                for shear, scale in ((.10, 1), (.32, 2)):
                    alternative = _recognize(binary, tesseract, data, profile, language, 6, scale=scale, shear=shear)
                    if alternative and (result is None or alternative.confidence > result.confidence):
                        result = alternative
            if language in {"ja", "zh"} and np.ptp(x) > 3 * np.ptp(y) and (
                result is None or result.confidence < 54
            ):
                alternative = _recognize(binary, tesseract, data, profile, language, 13)
                if alternative and (result is None or alternative.confidence > result.confidence):
                    result = alternative
            if result:
                results.append(result)
            if language != "en" and ink_is_tall:
                result = _recognize(binary, tesseract, data, profile + "_vert", language, 5)
                if result:
                    results.append(result)
    return results


def preferred_language(candidates: list[list[Reading]]) -> str | None:
    scores = dict.fromkeys(OCR_PROFILES, 0.0)
    for region in candidates:
        for language in scores:
            options = [item for item in region if item.language == language]
            if not options:
                continue
            best = max(options, key=lambda item: item.confidence)
            # Kana and hangul disambiguate CJK against overlapping Han characters.
            distinctive = any("\u3040" <= letter <= "\u30ff" or "\uac00" <= letter <= "\ud7af"
                              for letter in best.text)
            bonus = 12 if distinctive and language in {"ja", "ko"} else 0
            scores[language] += max(0, best.confidence - 45 + bonus)
    return max(scores, key=scores.get) if any(scores.values()) else None


def is_sound_effect(text: str) -> bool:
    tokens = re.findall(r"[^\W\d_]+", text.casefold())
    return bool(tokens) and all(token in SFX for token in tokens)
