"""Recognize and typeset an individual page with serializable OCR checkpoints."""

import re
from dataclasses import asdict
from time import perf_counter

import cv2
import numpy as np
from PIL import Image

from . import ocr, render


def seconds(start):
    return round(perf_counter() - start, 4)


def _pixels(image):
    cv2.setNumThreads(2)
    result = np.array(image)
    return result, cv2.cvtColor(result, cv2.COLOR_RGB2GRAY)


def recognize(image, source, right_to_left, tesseract, tessdata, translate_sfx):
    _, gray = _pixels(image)
    start = perf_counter()
    regions = ocr.detect(gray, right_to_left)
    detection_time = seconds(start)
    start = perf_counter()
    candidates = [ocr.readings(gray, region, tesseract, tessdata, source) for region in regions]
    language = ocr.preferred_language(candidates) if source == "auto" else source

    records = []
    for region, options in zip(regions, candidates, strict=True):
        reading = max((item for item in options if item.language == language),
                      key=lambda item: item.confidence, default=None)
        record = {"box": list(region.box), "status": "ocr_unsicher"}
        if reading:
            record.update(original=reading.text, confidence=round(reading.confidence, 1),
                          vertical=reading.vertical)
            sound_effect = ocr.is_sound_effect(reading.text)
            if sound_effect:
                record.update(sound_effect=True, status="soundeffekt")
            threshold = 75 if sound_effect else 54
            if (translate_sfx or not sound_effect) and reading.confidence >= threshold:
                record.update(status="offen", reading=asdict(reading))
        records.append(record)

    return {"language": language, "regions": records,
            "seconds": {"detection": detection_time, "ocr": seconds(start)}}


def typeset(image, analysis, translations, right_to_left, fonts):
    start = perf_counter()
    pixels, gray = _pixels(image)
    regions = {tuple(region.box): region for region in ocr.detect(gray, right_to_left)}
    records = []
    results = iter(translations)
    for proposal in analysis["regions"]:
        record = {key: value for key, value in proposal.items() if key != "reading"}
        if proposal["status"] == "offen":
            reading = ocr.Reading(**proposal["reading"])
            text = re.sub(r"\s+", " ", next(results)).strip()
            if not any(character.isalpha() for character in text):
                record["status"] = "übersetzung_leer"
            elif not ocr.SCRIPT["en"].search(text):
                record["status"] = "übersetzung_unplausibel"
            elif record.get("sound_effect") and _letters(text) == _letters(reading.text):
                record["status"] = "soundeffekt"
            else:
                region = regions.get(tuple(proposal["box"]))
                if region is None:
                    raise ValueError("Textregion passt nicht zum gespeicherten OCR-Ergebnis.")
                status, style, method = render.replace(pixels, gray, region, reading, text, fonts)
                record.update(status=status, german=text, font=style, cleanup=method)
        records.append(record)
    return Image.fromarray(pixels), records, seconds(start)


def _letters(text):
    return "".join(character for character in text.casefold() if character.isalpha())
