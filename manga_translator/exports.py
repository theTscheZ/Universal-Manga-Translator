"""Portable chapter filenames and lookup of current and legacy exports."""

import json
import re
from pathlib import Path


LEGACY_PDF = "manga.de.pdf"
INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", re.IGNORECASE)
NUMBERED = re.compile(r"^(?:kapitel|chapter|ch\.?)\s*[ _-]*(\d+(?:[.,]\d+)?)\s*[:._ –—-]*\s*(.*)$", re.I)


def safe_name(label, limit=58):
    label = INVALID.sub("_", label).strip(" .")
    label = label[:limit].rstrip(" .") or "Manga"
    return f"_{label}" if RESERVED.match(label) else label


def local_metadata(name):
    if match := NUMBERED.fullmatch(name):
        return match[1].replace(",", "."), match[2].strip()
    if re.fullmatch(r"\d+(?:[.,]\d+)?", name):
        return name.replace(",", "."), ""
    return "", name


def chapter_filename(settings, source):
    catalog = settings.get("catalog") or {}
    number, title = local_metadata(Path(source).stem)
    number = catalog.get("chapter_number", number)
    title = catalog.get("chapter_title", title)
    if not number and settings.get("chapter") is not None:
        number = str(settings["chapter"]).removesuffix(".0")
    label = f"Kapitel {number} – {title}" if number and title else f"Kapitel {number}" if number else title
    return safe_name(label, 72) + ".pdf"


def published_pdf(directory, report=None):
    if report is None:
        try:
            report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = {}
    filename = report.get("pdf", LEGACY_PDF)
    if (isinstance(filename, str) and filename and not INVALID.search(filename)
            and filename.lower().endswith(".pdf")):
        path = directory / filename
        if path.is_file():
            return path
    return None
