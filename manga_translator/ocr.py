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
    "slam", "wham", "zap", "bam", "ドン", "ドーン", "バン", "ガタン", "ドキドキ",
    "쿵", "쾅", "탁", "砰", "轰", "轟", "咚",
}


@dataclass
class Region:
    box: tuple[int, int, int, int]
    mask: np.ndarray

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


def detect(gray: np.ndarray, right_to_left: bool) -> list[Region]:
    light = cv2.inRange(gray, 168, 255)
    contours, hierarchy = cv2.findContours(light, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return []

    height, width = gray.shape
    regions = []
    for index, contour in enumerate(contours):
        if hierarchy[0, index, 3] != -1:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if (min(w, h) < max(28, min(gray.shape) * 0.035)
                or max(w, h) < min(gray.shape) * 0.11
                or min(x, y, width - x - w, height - y - h) < 2):
            continue
        area = cv2.contourArea(contour)
        if not (0.50 * w * h < area < 0.32 * height * width):
            continue
        if area < 0.89 * cv2.contourArea(cv2.convexHull(contour)):
            continue
        mask = np.zeros((h, w), np.uint8)
        cv2.drawContours(mask, [contour - np.array([x, y], np.int32)], 0, 255, cv2.FILLED)
        outer = np.zeros((h + 4, w + 4), np.uint8)
        outer[2:-2, 2:-2] = mask
        ring = cv2.dilate(outer, np.ones((5, 5), np.uint8)) > outer
        neighborhood = gray[y - 2:y + h + 2, x - 2:x + w + 2]
        if np.mean(neighborhood[ring] < 168) < 0.68:
            continue
        regions.append(Region((x, y, w, h), mask))

    # Group overlapping vertical centers before applying horizontal reading direction.
    rows = []
    for region in sorted(regions, key=lambda item: item.box[1] + item.box[3] / 2):
        _, y, _, h = region.box
        center = y + h / 2
        if rows and abs(rows[-1][0] - center) < min(rows[-1][1], h) * 0.38:
            rows[-1][2].append(region)
        else:
            rows.append((center, h, [region]))
    return [
        region for _, _, row in rows
        for region in sorted(row, key=lambda item: item.box[0], reverse=right_to_left)
    ]


def _recognize(binary, tesseract, data, profile, language, segmentation) -> Reading | None:
    vertical = segmentation == 5
    ink = cv2.findNonZero(255 - binary)
    x, y, width, height = cv2.boundingRect(ink)
    margin = 14
    cropped = binary[y:y + height, x:x + width]
    cropped = cv2.copyMakeBorder(cropped, margin, margin, margin, margin, cv2.BORDER_CONSTANT, value=255)
    encoded = cv2.imencode(".png", cropped)[1].tobytes()
    process = subprocess.run(
        [tesseract, "stdin", "stdout", "--tessdata-dir", str(data), "-l", profile,
         "--psm", str(segmentation), "--dpi", "150", "-c", "tessedit_create_tsv=1"],
        input=encoded, capture_output=True, timeout=30, check=False,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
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
        words.append((int(row["left"]) + x - margin, int(row["top"]) + y - margin,
                      int(row["width"]), int(row["height"])))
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
    if len(script_characters) < 2 and not is_sound_effect(joined):
        return None
    script_fraction = len(script_characters) / sum(character.isalnum() for character in joined)
    confidence = sum(conf * length for conf, length in confidences) / sum(length for _, length in confidences)
    score = confidence * script_fraction
    if vertical:
        score = min(100, score + 5)
    return Reading(language, joined, score, words, vertical)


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


def readings(gray, region, tesseract, data, source) -> list[Reading]:
    cropped = region.crop(gray)
    clearance = cv2.distanceTransform(
        cv2.copyMakeBorder(region.mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0),
        cv2.DIST_L2, 3,
    )[1:-1, 1:-1]
    inset = max(3, round(min(cropped.shape) * 0.05))
    dark = (cropped < 155) & (clearance >= inset)
    if np.count_nonzero(dark) < 13:
        return []
    binary = np.where(dark, 0, 255).astype(np.uint8)
    y, x = np.where(dark)
    ink_is_tall = np.ptp(y) > np.ptp(x) * 1.15
    results = []
    languages = OCR_PROFILES if source == "auto" else [source]
    for language in languages:
        for profile in OCR_PROFILES[language]:
            result = _recognize(binary, tesseract, data, profile, language, 6)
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
