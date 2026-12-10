"""Command line entry point for milestone 1."""

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from time import perf_counter
from zipfile import BadZipFile

import cv2
import numpy as np
from PIL import Image

from . import formats, ocr, render
from .translation import Bergamot


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / ".assets"


def _seconds(start):
    return round(perf_counter() - start, 4)


def process_page(image, source, right_to_left, tesseract, translator):
    cv2.setNumThreads(2)
    result = np.array(image)
    gray = cv2.cvtColor(result, cv2.COLOR_RGB2GRAY)
    start = perf_counter()
    regions = ocr.detect(gray, right_to_left)
    detection_time = _seconds(start)
    start = perf_counter()
    candidates = [
        ocr.readings(gray, region, tesseract, ASSETS / "tessdata", source) for region in regions
    ]
    language = ocr.preferred_language(candidates) if source == "auto" else source
    readings = [
        max((item for item in options if item.language == language),
            key=lambda item: item.confidence, default=None)
        for options in candidates
    ]
    records = []
    pending = []
    for index, (region, reading) in enumerate(zip(regions, readings, strict=True)):
        record = {"box": region.box, "status": "ocr_unsicher"}
        if reading:
            record.update(original=reading.text, confidence=round(reading.confidence, 1),
                          vertical=reading.vertical)
            if ocr.is_sound_effect(reading.text):
                record["status"] = "soundeffekt"
            elif reading.confidence >= 54:
                pending.append(index)
        records.append(record)
    ocr_time = _seconds(start)

    start = perf_counter()
    translated = translator.translate(language, [readings[index].text for index in pending])
    translation_time = _seconds(start)
    start = perf_counter()
    for index, text in zip(pending, translated, strict=True):
        reading = readings[index]
        text = re.sub(r"\s+", " ", text).strip()
        if not text or not any(character.isalpha() for character in text):
            records[index]["status"] = "übersetzung_leer"
            continue
        if not ocr.SCRIPT["en"].search(text):
            records[index]["status"] = "übersetzung_unplausibel"
            continue
        status, style, method = render.replace(
            result, gray, regions[index], reading, text, ASSETS / "fonts",
        )
        records[index].update(status=status, german=text, font=style, cleanup=method)

    return Image.fromarray(result), {
        "language": language,
        "regions": records,
        "seconds": {
            "detection": detection_time,
            "ocr": ocr_time,
            "translation": translation_time,
            "cleanup_and_render": _seconds(start),
        },
    }


def _preflight(args):
    tool_paths = {}
    settings = ASSETS / "windows-tools.json"
    if sys.platform == "win32" and settings.is_file():
        tool_paths = json.loads(settings.read_text(encoding="utf-8"))
    tesseract = (shutil.which(args.tesseract) if args.tesseract else
                 shutil.which(tool_paths.get("tesseract") or "tesseract") or shutil.which("tesseract"))
    node = (shutil.which(args.node) if args.node else
            shutil.which(tool_paths.get("node") or "node") or shutil.which("node"))
    if not tesseract or not node:
        raise ValueError("Tesseract und Node.js sind erforderlich. Siehe README.md.")
    profiles = ocr.OCR_PROFILES if args.source == "auto" else [args.source]
    names = {language for language in profiles}
    names.add("en")
    for language in names:
        pair = "en-de" if language == "en" else f"{language}-en"
        model = ROOT / "node_modules" / "@langle" / f"mt-{pair}" / "manifest.json"
        if not model.is_file():
            raise ValueError("Übersetzungsmodelle fehlen. Bitte das Setup aus der README ausführen.")
        if language not in profiles:
            continue
        for profile in ocr.OCR_PROFILES[language]:
            variants = [profile] if language == "en" else [profile, profile + "_vert"]
            for variant in variants:
                if not (ASSETS / "tessdata" / f"{variant}.traineddata").is_file():
                    raise ValueError(f"OCR-Profil fehlt: {variant}. Bitte das Setup ausführen.")
    for name in ("fonts/ComicNeue-Regular.ttf", "fonts/ComicNeue-Bold.ttf",
                 "fonts/ComicNeue-Italic.ttf", "fonts/ComicNeue-BoldItalic.ttf",
                 "bergamot/runtime.js", "bergamot/runtime.wasm"):
        if not (ASSETS / name).is_file():
            raise ValueError(f"Lokale Datei fehlt: {name}. Bitte das Setup ausführen.")
    return tesseract, node


def run(args):
    source = args.input.resolve(strict=True)
    output = args.output.resolve()
    if output.exists():
        raise ValueError(f"Das Ausgabeverzeichnis existiert bereits: {output}")
    tesseract, node = _preflight(args)
    output.parent.mkdir(parents=True, exist_ok=True)
    started = perf_counter()

    with tempfile.TemporaryDirectory(prefix=".übersetzung-", dir=output.parent) as temp:
        staging = Path(temp) / "result"
        page_directory = staging / "pages"
        page_directory.mkdir(parents=True)
        records, files = [], []
        with Bergamot(node, ROOT / "scripts" / "translate.cjs") as translator:
            for index, (name, image) in enumerate(formats.pages(source), 1):
                page, record = process_page(image, args.source, args.direction == "rtl", tesseract, translator)
                path = page_directory / f"{index:04d}.png"
                start = perf_counter()
                page.save(path)
                record["seconds"]["png"] = _seconds(start)
                record.update(source=name, output=f"pages/{path.name}")
                files.append(path)
                records.append(record)
                count = sum(region["status"] == "übersetzt" for region in record["regions"])
                print(f"Seite {index} · {name} · {count} übersetzt", flush=True)

        if not files:
            raise ValueError("Keine lesbaren Bildseiten gefunden.")
        start = perf_counter()
        formats.write_pdf(files, staging / "manga.de.pdf")
        totals = {"translated": 0, "sound_effects": 0, "uncertain": 0, "pages_without_translation": 0}
        for page in records:
            statuses = [region["status"] for region in page["regions"]]
            totals["translated"] += statuses.count("übersetzt")
            totals["sound_effects"] += statuses.count("soundeffekt")
            totals["uncertain"] += sum(status not in {"übersetzt", "soundeffekt"} for status in statuses)
            totals["pages_without_translation"] += "übersetzt" not in statuses
        report = {"pages": records, "totals": totals, "pdf_seconds": _seconds(start),
                  "elapsed_seconds": _seconds(started)}
        (staging / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staging.rename(output)

    print(f"PDF: {output / 'manga.de.pdf'}")
    print(f"Bericht: {output / 'report.json'}")
    if totals["uncertain"] or totals["pages_without_translation"]:
        print("Hinweis: Der Bericht enthält unveränderte Regionen oder Seiten ohne Übersetzung.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="Lokale Mangaseiten nach Deutsch übersetzen.")
    parser.add_argument("input", type=Path, help="Bild, Bilderordner, CBZ, ZIP oder PDF")
    parser.add_argument("--output", "-o", type=Path, required=True, help="Neues Ausgabeverzeichnis")
    parser.add_argument("--source", choices=("auto", *ocr.OCR_PROFILES), default="auto")
    parser.add_argument("--direction", choices=("rtl", "ltr"), default="rtl")
    parser.add_argument("--tesseract", help="Tesseract-Programm oder Pfad")
    parser.add_argument("--node", help="Node.js-Programm oder Pfad")
    try:
        run(parser.parse_args())
    except (OSError, ValueError, RuntimeError, BadZipFile, Image.DecompressionBombError,
            cv2.error, formats.pdfium.PdfiumError) as error:
        parser.exit(1, f"Fehler: {error}\n")


if __name__ == "__main__":
    main()
