"""Recognize and typeset an individual page with serializable OCR checkpoints."""

import re
import unicodedata
from dataclasses import asdict, replace
from difflib import SequenceMatcher
from html import unescape
from time import perf_counter

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import baberu, detector, koharu, ocr, panels, render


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


def _ocr_key(text):
    return "".join(character for character in unicodedata.normalize("NFKC", text).casefold()
                   if character.isalnum())


def _text_agrees(first, second, ratio):
    return bool(first and second) and SequenceMatcher(None, first, second, autojunk=False).ratio() >= ratio


def _baberu_choice(image, gray, region, geometry, language, assets, threshold, extended):
    x, y, w, h = region.box
    crop = image.crop((x, y, x + w, y + h))
    if not region.detected_text:
        paper = Image.new("RGB", crop.size, "white")
        paper.paste(crop, mask=Image.fromarray(region.mask))
        crop = paper
    first = " ".join(baberu.read(crop, assets).split())
    key = _ocr_key(first)
    if not key or not ocr.SCRIPT[language].search(first):
        return None, None, False
    if language == "en" and len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", first)) > 0:
        return None, None, False
    if geometry is None or not geometry.words:
        return None, first, False
    legacy = _ocr_key(geometry.text)
    reliable = geometry.confidence >= threshold
    if reliable and not (0.50 <= len(key) / max(1, len(legacy)) <= 2.0):
        return None, first, False
    needs_review = False
    if not (reliable and _text_agrees(key, legacy, .72)):
        border = max(3, round(min(w, h) * .045))
        repeat = _ocr_key(baberu.read(ImageOps.expand(crop, border=border, fill="white"), assets))
        if not _text_agrees(key, repeat, .87):
            if reliable or not (2 <= len(key) <= 240) or not any(c.isalpha() for c in key):
                return None, first, False
            needs_review = True
    if not reliable:
        # A reader does not supply letter positions. Do not erase an area when
        # the OCR coordinates cover only a small portion of the visible ink.
        binary = region.crop(gray) < ocr.ink_threshold(region.crop(gray), region.mask, extended)
        inner = cv2.erode(region.mask, np.ones((5, 5), np.uint8), borderType=cv2.BORDER_CONSTANT,
                          borderValue=0) > 0
        ink = binary & inner
        areas = render._word_areas(region, geometry) > 0
        if not ink.any() or np.sum(areas & ink) / np.sum(ink) < .80:
            return None, first, False
    if first == geometry.text:
        return geometry, first, needs_review
    return replace(geometry, text=first, word_texts=None), first, needs_review


def recognize(image, source, right_to_left, tesseract, assets, translate_sfx,
              extended=False, comic_detector=False, *, diagnostics=False, koharu_detector=False,
              baberu_reader=False, baberu_plausibility=None):
    pixels, gray = _pixels(image)
    start = perf_counter()
    regions = ocr.detect(gray, right_to_left, extended)
    detector_trace = [] if (comic_detector or koharu_detector) and diagnostics else None
    if koharu_detector:
        extra = koharu.proposals(pixels, regions, assets, diagnostics=detector_trace, translate_sfx=translate_sfx)
        regions = ocr.sort_regions(regions + extra, right_to_left)
    elif comic_detector:
        extra = detector.proposals(gray, regions, assets, diagnostics=detector_trace)
        regions = ocr.sort_regions(regions + extra, right_to_left)
    ordered = panels.reading_order(gray, regions, right_to_left)
    regions = [region for _, region in ordered]
    detection_time = seconds(start)
    start = perf_counter()
    candidates = [ocr.readings(gray, region, tesseract, assets / "tessdata", source, extended)
                  for region in regions]
    raw_candidates = candidates
    candidates = [[reading for reading in options if not region.extra_outline or reading.confidence >= 64]
                  for region, options in zip(regions, candidates, strict=True)]
    language = ocr.preferred_language(candidates) if source == "auto" else source

    records = []
    for (panel_number, region), options, raw_options in zip(ordered, candidates, raw_candidates, strict=True):
        reading = max((item for item in options if item.language == language),
                      key=lambda item: item.confidence, default=None)
        record = {"box": list(region.box), "status": "ocr_unsicher"}
        if panel_number is not None:
            record["panel"] = panel_number
        if region.detected_text:
            record["detector"] = "koharu" if koharu_detector else "comic"
        use_baberu = baberu_reader and language in baberu.LANGUAGES and (
            translate_sfx or not region.known_sound_effect)
        if region.extra_outline and reading is None and not diagnostics and not use_baberu:
            continue
        baberu_used = False
        if use_baberu:
            geometry = reading or max((item for item in raw_options if item.language == language),
                                      key=lambda item: item.confidence, default=None)
            threshold = 79 if region.detected_text else 64 if region.extra_outline else 54
            try:
                alternative, transcription, needs_review = _baberu_choice(image, gray, region, geometry, language, assets,
                                                            threshold, extended)
            except (OSError, ValueError, RuntimeError) as error:
                record["baberu_error"] = str(error)
                baberu_reader = False
                alternative, transcription, needs_review = None, None, False
            if transcription:
                record["baberu_original"] = transcription
            if alternative is not None:
                if reading and (ocr.is_sound_effect(reading.text) and (
                        region.detected_text or bool(re.fullmatch(r"(?:BANG|BOOM|KRAK|WHAM|ZAP)[!?]+", reading.text.strip())))):
                    record["sound_effect"] = True
                reading = alternative
                baberu_used = True
                record["reader"] = "baberu"
                if needs_review:
                    record["ocr_review_required"] = True
                    record["reason"] = "Baberu-Lesung unsicher"
                if geometry.text != reading.text:
                    record["tesseract_original"] = geometry.text
            elif transcription and (reading is None or reading.confidence < threshold):
                record["reason"] = "Baberu gelesen, aber Lesung oder Buchstabenposition nicht sicher genug"
        if diagnostics and reading is None and "reason" not in record:
            best = max(raw_options, key=lambda item: item.confidence, default=None)
            if best is not None:
                record.update(original=best.text, confidence=round(best.confidence, 1))
            record["reason"] = ("Keine lesbaren Zeichen" if best is None else
                                "Lesung für die gewählte Sprache nicht sicher genug")
        if region.extra_outline and reading is None and not diagnostics and not record.get("baberu_original"):
            continue
        if reading:
            record.update(original=reading.text, confidence=round(reading.confidence, 1),
                          vertical=reading.vertical)
            # In a closed bubble, a dictionary match alone cannot distinguish
            # dialogue from an effect. Keep only distinctive, stylized spellings.
            sound_effect = region.known_sound_effect or record.get("sound_effect") or ocr.is_sound_effect(reading.text) and (
                region.detected_text or bool(re.fullmatch(r"(?:BANG|BOOM|KRAK|WHAM|ZAP)[!?]+", reading.text.strip()))
            )
            if sound_effect:
                record.update(sound_effect=True, status="soundeffekt")
            threshold = 79 if region.detected_text else 75 if sound_effect else 54
            if (translate_sfx or not sound_effect) and (baberu_used or reading.confidence >= threshold):
                record.update(status="offen", reading=asdict(reading))
                if not diagnostics:
                    threshold = ocr.ink_threshold(region.crop(gray), region.mask, extended)
                    if emphasized := render.emphasis(gray, region, reading, threshold):
                        record["emphasis"] = emphasized
            elif diagnostics:
                record.setdefault("reason", "Soundeffekt (unverändert)" if sound_effect and not translate_sfx else
                                  f"OCR-Konfidenz unter {threshold}")
        records.append(record)

    result = {"language": language, "regions": records, "extended": extended,
              "seconds": {"detection": detection_time, "ocr": seconds(start)}}
    finish_ocr_review(result, baberu_plausibility)
    if diagnostics:
        result["comic_detector_trace"] = detector_trace
        if koharu_detector:
            result["detector_label"] = "Koharu vor Filtern"
    return result


def finish_ocr_review(analysis, check):
    """Resolve uncertain candidates before any translation request (also for old checkpoints)."""
    candidates = [record for record in analysis["regions"] if record.get("ocr_review_required")]
    for offset in range(0, len(candidates), 5):
        batch = candidates[offset:offset + 5]
        results = check(analysis["language"], [record["original"] for record in batch]) if check else [None] * len(batch)
        for record, plausible in zip(batch, results, strict=True):
            record.pop("ocr_review_required", None)
            if plausible is True:
                record["ocr_local_confirmed"] = True
                record["reason"] = "Baberu-Lesung lokal als plausibel eingestuft"
            else:
                record.update(status="ocr_unsicher",
                              reason=("Baberu-Lesung lokal als unplausibel eingestuft" if plausible is False else
                                      "Lokale OCR-Sprachprüfung nicht verfügbar; Original bleibt unverändert"))
                record.pop("reading", None)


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
            elif record.get("sound_effect") and _letters(plain) == _letters(reading.text):
                record["status"] = "soundeffekt"
            else:
                box = tuple(proposal["box"])
                region = detector.rectangle(box) if proposal.get("detector") else regions.get(box)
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
