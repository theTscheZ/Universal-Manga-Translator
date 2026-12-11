"""Read-only, local OCR diagnostics for one source page."""

import json
import shutil
import sys
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from . import detector, formats, ocr, page


def analyze(path, number, source, assets, comic_detector=False):
    if number < 1:
        raise ValueError("Die erste Seite hat die Nummer 1.")
    paths_file = assets / "windows-tools.json"
    paths = (json.loads(paths_file.read_text(encoding="utf-8"))
             if sys.platform == "win32" and paths_file.is_file() else {})
    tesseract = shutil.which(paths.get("tesseract") or "tesseract") or shutil.which("tesseract")
    if not tesseract:
        raise ValueError("Tesseract fehlt. Bitte zuerst die App einrichten.")
    profiles = ocr.OCR_PROFILES if source == "auto" else [source]
    for language in profiles:
        for profile in ocr.OCR_PROFILES[language]:
            for variant in (profile,) if language == "en" else (profile, profile + "_vert"):
                if not (assets / "tessdata" / f"{variant}.traineddata").is_file():
                    raise ValueError(f"OCR-Profil fehlt: {variant}. Bitte das Setup ausführen.")
    if comic_detector and not detector.model_path(assets).is_file():
        raise ValueError("Comic-Textdetektor fehlt. In den Einstellungen einrichten.")
    with formats.chapter_pages(path) as pages:
        if not 1 <= number <= len(pages):
            raise ValueError(f"Seite {number} fehlt. Die Quelle enthält {len(pages)} Seiten.")
        name, load = pages[number - 1]
        image = load()
    result = page.recognize(image, source, True, tesseract, assets, False, extended=True,
                            comic_detector=comic_detector, diagnostics=True)
    return name, image, result


def show(parent, name, image, result):
    window = tk.Toplevel(parent)
    window.title(f"Texterkennung prüfen · {name}")
    width = min(960, parent.winfo_screenwidth() - 70)
    height = min(850, parent.winfo_screenheight() - 100)
    window.geometry(f"{width}x{height}")
    frame = ttk.Frame(window, padding=12)
    frame.pack(fill="both", expand=True)
    regions = result["regions"]
    green = sum(region["status"] == "offen" for region in regions)
    ttk.Label(frame, text=f"{len(regions)} Regionen · Grün: {green} lesbar · "
                        f"Gelb: {len(regions) - green} unsicher oder übersprungen").pack(anchor="w")
    details = tk.StringVar(value="Klicke auf einen Rahmen für den gelesenen Text." if regions
                           else "Keine Textregion gefunden.")
    canvas = tk.Canvas(frame, background="#192233", highlightthickness=0)
    canvas.pack(fill="both", expand=True, pady=8)
    ttk.Label(frame, textvariable=details, wraplength=max(200, width - 45),
              justify="left").pack(anchor="w", fill="x")
    selected = None

    def draw(_event=None):
        canvas.delete("all")
        scale = min(canvas.winfo_width() / image.width, canvas.winfo_height() / image.height)
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        preview = image.resize(size, Image.Resampling.LANCZOS)
        canvas.preview = ImageTk.PhotoImage(preview, master=window)
        x0 = (canvas.winfo_width() - size[0]) / 2
        y0 = (canvas.winfo_height() - size[1]) / 2
        canvas.create_image(x0, y0, anchor="nw", image=canvas.preview)
        for index, region in enumerate(regions):
            x, y, w, h = region["box"]
            color = "#16c273" if region["status"] == "offen" else "#ffbf24"
            canvas.create_rectangle(x0 + x * scale, y0 + y * scale,
                                    x0 + (x + w) * scale, y0 + (y + h) * scale,
                                    outline=color, width=3 if index == selected else 2)

        def hit(event):
            px, py = (event.x - x0) / scale, (event.y - y0) / scale
            matches = []
            for index, region in enumerate(regions):
                x, y, w, h = region["box"]
                if x - 2 <= px <= x + w + 2 and y - 2 <= py <= y + h + 2:
                    matches.append((w * h, index))
            if matches:
                choose(min(matches)[1])

        canvas.bind("<Button-1>", hit)

    def choose(index):
        nonlocal selected
        selected = index
        region = regions[index]
        reason = region.get("reason", "OCR akzeptiert")
        confidence = f" · Konfidenz {region['confidence']:g}" if "confidence" in region else ""
        details.set(f"Region {index + 1} · {reason}{confidence}\n"
                    f"{region.get('original') or '(kein Text gelesen)'}")
        draw()

    canvas.bind("<Configure>", draw)
