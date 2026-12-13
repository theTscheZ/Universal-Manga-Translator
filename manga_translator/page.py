"""Recognize and typeset an individual page with serializable OCR checkpoints."""

import re
import unicodedata
from dataclasses import asdict
from html import unescape
from time import perf_counter

import cv2
import numpy as np
from PIL import Image

from . import detector, ocr, panels, render


def _german_text(text):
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


def recognize(image, source, right_to_left, tesseract, assets, translate_sfx,
              extended=False, comic_detector=False):
    _, gray = _pixels(image)
    start = perf_counter()
    regions = ocr.detect(gray, right_to_left, extended)
    if comic_detector:
        regions = ocr.sort_regions(regions + detector.proposals(gray, regions, assets), right_to_left)
    ordered = panels.reading_order(gray, regions, right_to_left)
    regions = [region for _, region in ordered]
    detection_time = seconds(start)
    start = perf_counter()
    candidates = [ocr.readings(gray, region, tesseract, assets / "tessdata", source, extended)
                  for region in regions]
    candidates = [[reading for reading in options if not region.extra_outline or reading.confidence >= 64]
                  for region, options in zip(regions, candidates, strict=True)]
    language = ocr.preferred_language(candidates) if source == "auto" else source

    records = []
    for (panel_number, region), options in zip(ordered, candidates, strict=True):
        reading = max((item for item in options if item.language == language),
                      key=lambda item: item.confidence, default=None)
        record = {"box": list(region.box), "status": "ocr_unsicher"}
        if panel_number is not None:
            record["panel"] = panel_number
        if region.detected_text:
            record["detector"] = "comic"
        if region.dark_background:
            record["dark_background"] = True
        if region.extra_outline and reading is None:
            continue
        if reading:
            record.update(original=reading.text, confidence=round(reading.confidence, 1),
                          vertical=reading.vertical)
            if reading.detached:
                x, y, w, h = reading.detached
                records.append({"box": [region.box[0]+x, region.box[1]+y, w, h],
                                "status": "ocr_unsicher", "detached": True})
            # In a closed bubble, a dictionary match alone cannot distinguish
            # dialogue from an effect. Keep only distinctive, stylized spellings.
            sound_effect = ocr.is_sound_effect(reading.text) and (
                region.detected_text or bool(re.fullmatch(r"(?:BANG|BOOM|KRAK|WHAM|ZAP)[!?]+", reading.text.strip()))
            )
            if reading.language == "en" and _vocalization(reading.text):
                sound_effect = True
            if not render.plausible_text(region, reading):
                record.update(status="bildbereich_unsicher")
                records.append(record)
                continue
            if sound_effect:
                record.update(sound_effect=True, status="soundeffekt")
            threshold = 79 if region.detected_text else 75 if sound_effect else 54
            if (translate_sfx or not sound_effect) and reading.confidence >= threshold:
                record.update(status="offen", reading=asdict(reading))
                threshold = ocr.ink_threshold(region.crop(gray), region.mask, extended)
                if not region.dark_background and (emphasized := render.emphasis(gray, region, reading, threshold)):
                    record["emphasis"] = emphasized
        records.append(record)

    return {"language": language, "regions": records, "extended": extended,
            "seconds": {"detection": detection_time, "ocr": seconds(start)}}


def typeset(image, analysis, translations, right_to_left, fonts, tight=False, custom_fonts=None):
    start = perf_counter()
    pixels, gray = _pixels(image)
    extended = analysis.get("extended", False)
    regions = {tuple(region.box): region for region in ocr.detect(gray, right_to_left, extended)}
    previous_regions = None
    records = []
    results = iter(translations)
    for proposal in analysis["regions"]:
        record = {key: value for key, value in proposal.items() if key != "reading"}
        if proposal["status"] == "offen":
            reading = ocr.Reading(**proposal["reading"])
            raw = next(results)
            text, foreign_letters = _german_text(raw)
            plain = render.plain_text(text)
            if foreign_letters:
                record["status"] = "übersetzung_unplausibel"
            elif not any(character.isalpha() for character in plain):
                record["status"] = "übersetzung_leer"
            elif not ocr.SCRIPT["en"].search(plain):
                record["status"] = "übersetzung_unplausibel"
            elif _equivalent(plain, reading.text):
                record["status"] = "soundeffekt" if record.get("sound_effect") else "unverändert"
            elif _suspect_short_edit(reading, plain):
                record["status"] = "kurztext_unsicher"
            elif ocr.panel_sized(proposal["box"], gray.shape):
                record["status"] = "bildbereich_unsicher"
            else:
                box = tuple(proposal["box"])
                region = (detector.rectangle(box, proposal.get("dark_background", False))
                          if proposal.get("detector") else regions.get(box))
                if region is None:
                    if previous_regions is None:
                        previous_regions = {item.box: item for item in ocr.detect(gray, right_to_left, extended, split=False)}
                    region = previous_regions.get(box)
                if region is None:
                    raise ValueError("Textregion passt nicht zum gespeicherten OCR-Ergebnis.")
                threshold = ocr.ink_threshold(region.crop(gray), region.mask, extended)
                status, style, method = render.replace(pixels, gray, region, reading, text, fonts, threshold,
                                                       tight=tight, custom_fonts=custom_fonts)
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


def _equivalent(first, second):
    # Keep numbers significant even if punctuation, spacing or emphasis changed.
    def key(text):
        return "".join(c for c in text.casefold() if c.isalnum())
    return key(first) == key(second)


def _vocalization(text):
    letters = _letters(text)
    return bool(re.search(r"(.)\1{2,}", letters) and len(set(letters)) <= 4
                or re.fullmatch(r"(?:ha|he|hi|ho){2,}", letters))


def _suspect_short_edit(reading, text):
    # A one-letter mutation of a short cry/name is often an OCR artifact.
    src, dst = _letters(reading.text), _letters(text)
    return (reading.language == "en" and 3 <= len(src) <= 6 and len(src) == len(dst)
            and len(re.findall(r"[A-Za-z]+", reading.text)) == 1
            and sum(a != b for a, b in zip(src, dst)) == 1
            and (len(src) <= 4 or reading.confidence < 75 or re.search(r"[-–—!]{2,}", reading.text) is not None))
