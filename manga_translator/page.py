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

from . import baberu, baberu_retry, detector, koharu, ocr, panels, render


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
    return True


def recognize(image, source, right_to_left, tesseract, assets, translate_sfx,
              extended=False, comic_detector=False, *, diagnostics=False, koharu_detector=False,
              baberu_plausibility=None, exhaustive=False):
    if source != "auto" and source not in baberu.LANGUAGES:
        raise ValueError("Baberu liest Englisch, Japanisch und Chinesisch; diese Sprache wird nicht unterstützt.")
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
    detection_time = seconds(start)
    start = perf_counter()
    samples = []
    for panel_number, region in ordered:
        ink = ocr.positioning_ink(gray, region, extended)
        crop = None
        raw = ""
        if ink.any() and (translate_sfx or not region.known_sound_effect):
            crop = _reader_crop(image, region)
            raw = baberu.read(crop, assets)
        samples.append((panel_number, region, ink, crop, raw, " ".join(raw.split())))
    language = ocr.preferred_language([sample[-1] for sample in samples]) if source == "auto" else source

    records = []
    for panel_number, region, ink, crop, raw, original in samples:
        record = {"box": list(region.box), "status": "ocr_unsicher"}
        if panel_number is not None:
            record["panel"] = panel_number
        if region.detected_text:
            record["detector"] = "koharu" if koharu_detector else "comic"
        if original:
            record.update(original=original, reader="baberu")
        compatible = (bool(ocr.SCRIPT[language].search(original)) and not ocr.SCRIPT["ko"].search(original)
                      and (language != "en" or not ocr.SCRIPT["ja"].search(original)))
        sound_effect = region.known_sound_effect or (ocr.is_sound_effect(original) and (
            region.detected_text or language != "en"
            or bool(re.fullmatch(r"(?:BANG|BOOM|KRAK|WHAM|ZAP)[!?]+", original))))
        if sound_effect:
            record.update(sound_effect=True)
        if sound_effect and not translate_sfx:
            record.update(status="soundeffekt", reason="Soundeffekt (unverändert)")
        elif compatible:
            boxes, vertical = ocr.positions(ink, tesseract, assets / "tessdata", language)
            coverage = 0.0
            if boxes:
                # The renderer uses only these boxes, never Tesseract's recognized strings.
                reading = ocr.Reading(language, original, 0., boxes, vertical)
                coverage = np.count_nonzero(ink & (render._word_areas(region, reading) > 0)) / np.count_nonzero(ink)
                safe = coverage >= .80
            else:
                safe = False
            first_pass = not exhaustive and _clear_first_read(raw, original, language, region, boxes,
                                                                vertical, coverage)
            stable = first_pass or _baberu_stable(crop, original, assets)
            if not first_pass and language == "en" and boxes and not vertical:
                refined, method, disagreement = baberu_retry.retry(
                    _reader_crop(image, region, detected_padding=False), ink, original, stable, assets)
                if refined:
                    stable = True
                    if refined != original:
                        record.update(original=refined, baberu_first_pass=original, baberu_retry=method)
                        original = refined
                elif disagreement:
                    stable = False
            key = _ocr_key(original)
            if safe:
                reading.text = original
                tokens = original.split()
                reading.word_texts = tokens if language == "en" and len(tokens) == len(boxes) else None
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
            if stable and not short_han_shout:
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
        elif original:
            record["reason"] = "Baberu-Lesung passt nicht zur gewählten Sprache"
        else:
            record["reason"] = "Baberu hat keinen Text gelesen"
        if diagnostics or not region.extra_outline or original or sound_effect:
            records.append(record)

    result = {"language": language, "reader": "baberu", "regions": records, "extended": extended,
              "seconds": {"detection": detection_time}}
    finish_ocr_review(result, baberu_plausibility)
    result["seconds"]["ocr"] = seconds(start)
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
                reason = "Baberu-Lesung lokal als plausibel eingestuft"
                if warning := record.get("position_warning"):
                    reason += " · " + warning
                record.update(text_confirmed=True, ocr_local_confirmed=True, reason=reason)
            else:
                reason = ("Baberu-Lesung lokal als unplausibel eingestuft" if plausible is False else
                          "Lokale OCR-Sprachprüfung nicht verfügbar; Original bleibt unverändert")
                record.update(status="ocr_unsicher", reason=reason)
                record.pop("reading", None)


def typeset(image, analysis, translations, right_to_left, fonts, tight=False, custom_fonts=None, *, dry_run=False):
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
                                                       tight=tight, custom_fonts=custom_fonts, dry_run=dry_run)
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
