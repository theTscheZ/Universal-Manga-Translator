"""Read-only, local OCR diagnostics for one source page."""

import json
import shutil
import sys
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from . import baberu, detector, formats, koharu, ocr, ocr_language, ocr_runtime, page
from .ui_widgets import Scrollable, SelectableLabel


def analyze(path, number, source, assets, comic_detector=False, *, koharu_detector=False, exhaustive=False,
            use_gpu=True, right_to_left=True):
    if source != "auto" and source not in baberu.LANGUAGES:
        raise ValueError("Baberu liest Englisch, Japanisch und Chinesisch; diese Sprache wird nicht unterstützt.")
    if not baberu.ready(assets):
        raise ValueError("Baberu fehlt. Wähle in den Einstellungen „Baberu einrichten“.")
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
    if koharu_detector:
        koharu.require(assets)
    elif comic_detector and not detector.model_path(assets).is_file():
        raise ValueError("Comic-Textdetektor fehlt. In den Einstellungen einrichten.")
    with formats.chapter_pages(path) as pages:
        if not 1 <= number <= len(pages):
            raise ValueError(f"Seite {number} fehlt. Die Quelle enthält {len(pages)} Seiten.")
        name, load = pages[number - 1]
        image = load()
    result = page.recognize(image, source, right_to_left, tesseract, assets, False, extended=True,
                            comic_detector=comic_detector, diagnostics=True, koharu_detector=koharu_detector,
                            baberu_plausibility=ocr_language.Plausibility(), exhaustive=exhaustive, use_gpu=use_gpu)
    return name, image, result


def show(parent, name, image, result, *, assets=None, run_task=None):
    window = tk.Toplevel(parent)
    backend = ocr_runtime.backend_label(result)
    suffix = f" · {backend}" if backend else ""
    if "baberu_reads" in result:
        suffix += f" · {result['baberu_reads']} Lesungen in {result['baberu_seconds']:.1f} s"
    window.title(f"Texterkennung prüfen · {name}{suffix}")
    width = min(960, parent.winfo_screenwidth() - 70)
    height = min(850, parent.winfo_screenheight() - 100)
    window.geometry(f"{width}x{height}")
    viewport = Scrollable(window, padding=12)
    viewport.pack(fill="both", expand=True)
    frame = viewport.content
    ocr_regions = result["regions"]
    detector_regions = result.get("comic_detector_trace")
    layer = tk.StringVar(value="ocr")
    controls = ttk.Frame(frame)
    controls.pack(anchor="w", fill="x")
    ttk.Radiobutton(controls, text="OCR-Ergebnis", variable=layer, value="ocr",
                    command=lambda: switch()).pack(side="left", padx=(0, 12))
    ttk.Radiobutton(controls, text=result.get("detector_label", "Comic-Detektor vor Filtern"),
                    variable=layer, value="detector",
                    command=lambda: switch()).pack(side="left")
    summary = tk.StringVar()
    details = tk.StringVar()
    SelectableLabel(frame, textvariable=summary, wraplength=max(200, width - 70)).pack(anchor="w", fill="x", pady=(5, 0))
    canvas = tk.Canvas(frame, background="#192233", highlightthickness=0, width=300, height=380)
    canvas.pack(fill="both", expand=True, pady=8)
    SelectableLabel(frame, textvariable=details, wraplength=max(200, width - 70),
              justify="left").pack(anchor="w", fill="x")
    regions = ocr_regions
    selected = None
    baberu_busy = False
    baberu_hint = tk.StringVar()
    baberu_results = {}
    if run_task is not None and assets is not None:
        actions = ttk.Frame(frame)
        actions.pack(anchor="w", fill="x", pady=(8, 0))
        baberu_setup = ttk.Button(actions, text="Baberu einrichten", command=lambda: setup_baberu())
        baberu_setup.pack(side="left")
        baberu_read = ttk.Button(actions, text="Rahmen mit Baberu lesen", command=lambda: compare_baberu())
        baberu_read.pack(side="left", padx=(8, 0))
        SelectableLabel(frame, textvariable=baberu_hint, wraplength=max(200, width - 70),
                  justify="left").pack(anchor="w", fill="x")

    def selection_key():
        return (layer.get(), selected) if selected is not None else None

    def refresh_baberu(message=None):
        if run_task is None or assets is None:
            return
        present = baberu.installed(assets)
        baberu_setup.configure(state="disabled" if baberu_busy else "normal")
        baberu_read.configure(state="normal" if not baberu_busy and present and selected is not None else "disabled")
        if message is not None:
            baberu_hint.set(message)
        elif not baberu_busy:
            baberu_hint.set(baberu_results.get(selection_key()) or
                            ("Baberu ist lokal verfügbar." if present else "Baberu optional einrichten (122 MB)."))

    def setup_baberu():
        nonlocal baberu_busy
        if baberu_busy:
            return
        baberu_busy = True
        refresh_baberu("Baberu wird eingerichtet (122 MB Modell) …")
        run_task(lambda: baberu.install(assets, lambda _: None),
                 lambda _: done_baberu(message="Baberu eingerichtet. Wähle einen Rahmen."),
                 lambda error: done_baberu(message=f"Baberu konnte nicht eingerichtet werden: {error}"))

    def done_baberu(message=None, key=None, value=None):
        nonlocal baberu_busy
        if not window.winfo_exists():
            return
        baberu_busy = False
        if key is not None and value is not None:
            baberu_results[key] = "Baberu: " + (" ".join(value.split()) if value else "(kein Text gelesen)")
        refresh_baberu(message)

    def compare_baberu():
        nonlocal baberu_busy
        if baberu_busy or selected is None:
            return
        key = selection_key()
        region = regions[selected]
        box = tuple(region["box"])
        baberu_busy = True
        refresh_baberu(f"Baberu liest Rahmen {selected + 1} lokal …")
        run_task(lambda: baberu.read_box(image, box, assets),
                 lambda value: done_baberu(key=key, value=value),
                 lambda error: done_baberu(message=f"Baberu konnte den Rahmen nicht lesen: {error}"))

    def switch():
        nonlocal regions, selected
        selected = None
        if layer.get() == "detector":
            regions = detector_regions or []
            if detector_regions is None:
                summary.set("Für diesen Lauf war kein Zusatzdetektor aktiv.")
            else:
                summary.set(f"{len(regions)} Modellvorschläge ab 10 % · Blau: an OCR weitergegeben · "
                            "Orange: verworfen · Schwächere Vorschläge werden nicht angezeigt.")
        else:
            regions = ocr_regions
            green = sum(region["status"] == "offen" and bool(region.get("text_confirmed")) for region in regions)
            summary.set(f"{len(regions)} Regionen · Grün: {green} mit Position · "
                        f"Gelb: {len(regions) - green} unsicher oder übersprungen. Klick zeigt den Grund.")
        details.set("Klick auf einen Rahmen für Details. Mehrfachklick wechselt bei Überlappungen."
                    if regions else "In dieser Ebene sind keine Rahmen sichtbar.")
        refresh_baberu()
        draw()

    def draw(_event=None):
        canvas.delete("all")
        scale = min(canvas.winfo_width() / image.width, canvas.winfo_height() / image.height)
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        if getattr(canvas, "preview_size", None) != size:
            preview = image.resize(size, Image.Resampling.LANCZOS)
            canvas.preview = ImageTk.PhotoImage(preview, master=window)
            canvas.preview_size = size
        x0 = (canvas.winfo_width() - size[0]) / 2
        y0 = (canvas.winfo_height() - size[1]) / 2
        canvas.create_image(x0, y0, anchor="nw", image=canvas.preview)
        draw_order = [i for i in range(len(regions)) if i != selected]
        if selected is not None:
            draw_order.append(selected)
        for index in draw_order:
            region = regions[index]
            x, y, w, h = region["box"]
            if layer.get() == "detector":
                color = "#40a9ff" if region["accepted"] else "#ff8b38"
            else:
                color = "#16c273" if region["status"] == "offen" and region.get("text_confirmed") else "#ffbf24"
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
                ordered = [index for _, index in sorted(matches)]
                choose(ordered[(ordered.index(selected) + 1) % len(ordered)] if selected in ordered else ordered[0])

        canvas.bind("<Button-1>", hit)

    def choose(index):
        nonlocal selected
        selected = index
        region = regions[index]
        if layer.get() == "detector":
            details.set(f"Vorschlag {index + 1} · Modellwert {region['score']:.1%} · {region['reason']}")
        else:
            reason = region.get("reason", "OCR akzeptiert")
            reader = " · Baberu" if region.get("reader") == "baberu" else ""
            reason = reason + reader
            details.set(f"Region {index + 1} · {reason}\n"
                        f"{region.get('original') or '(kein Text gelesen)'}")
        refresh_baberu()
        draw()

    canvas.bind("<Configure>", draw)
    switch()
