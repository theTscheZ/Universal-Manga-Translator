"""Visual components and presentation rules for the native processing queue."""

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from zipfile import BadZipFile

from PIL import Image, ImageDraw, ImageOps, ImageTk

from . import formats
from .staged_chapter import original_location
from .ui_widgets import SelectableLabel
from .workflow import STAGES, STAGE_LABELS, stages_for


BG = "#15171e"
PANEL = "#1b1d26"
FIELD = "#252833"
TEXT = "#f5f4fb"
MUTED = "#aaaab8"
ACCENT = "#c4a0f4"
ACTIVE = "#383049"
EDGE = "#373946"
GREEN = "#82e5a1"
AMBER = "#efbe6b"
RED = "#f297a4"
THUMB_SIZE = (76, 48)

# All coordinates are on a 24 px grid; rasterize at 3× for clean lines at fractional DPI.
ICONS = {
    "book": [((3, 5), (10, 5), (12, 7), (14, 5), (21, 5), (21, 18), (14, 18), (12, 20),
              (10, 18), (3, 18), (3, 5)), ((12, 7), (12, 20))],
    "discover": [((12, 3), (18, 5), (21, 11), (19, 17), (13, 21), (7, 19), (3, 13), (5, 7), (12, 3)),
                 ((16, 8), (13, 14), (8, 16), (11, 10), (16, 8))],
    "library": [((4, 4), (8, 4), (8, 20), (4, 20), (4, 4)), ((10, 4), (14, 4), (14, 20), (10, 20), (10, 4)),
                ((15, 5), (19, 4), (22, 19), (18, 20), (15, 5))],
    "queue": [((3, 8), (12, 3), (21, 8), (12, 13), (3, 8)), ((3, 12), (12, 17), (21, 12)),
              ((3, 16), (12, 21), (21, 16))],
    "import": [((3, 14), (3, 20), (21, 20), (21, 14)), ((12, 17), (12, 4)),
               ((7, 9), (12, 4), (17, 9))],
    "history": [((12, 3), (18, 5), (21, 11), (19, 17), (13, 21), (7, 19), (3, 13), (5, 7), (12, 3)),
                ((12, 7), (12, 12), (16, 14))],
    "models": [((3, 8), (12, 3), (21, 8), (21, 17), (12, 22), (3, 17), (3, 8)),
               ((3, 8), (12, 13), (21, 8)), ((12, 13), (12, 22))],
    "settings": [((3, 6), (21, 6)), ((3, 12), (21, 12)), ((3, 18), (21, 18)),
                 ((8, 3), (8, 9)), ((16, 9), (16, 15)), ((10, 15), (10, 21))],
    "download": [((3, 15), (3, 20), (21, 20), (21, 15)), ((12, 4), (12, 15)),
                 ((7, 11), (12, 16), (17, 11))],
    "ocr": [((4, 7), (4, 4), (8, 4)), ((16, 4), (20, 4), (20, 7)), ((4, 17), (4, 20), (8, 20)),
            ((16, 20), (20, 20), (20, 17)), ((8, 8), (16, 8)), ((12, 8), (12, 16))],
    "translate": [((3, 6), (14, 6)), ((8, 3), (8, 6)), ((12, 6), (9, 12), (4, 16)),
                  ((5, 9), (9, 13), (12, 15)), ((12, 21), (17, 10), (22, 21)), ((14, 17), (20, 17))],
    "render": [((4, 20), (5, 15), (16, 4), (20, 8), (9, 19), (4, 20)), ((14, 6), (18, 10))],
    "export": [((6, 3), (15, 3), (20, 8), (20, 21), (6, 21), (6, 3)), ((15, 3), (15, 8), (20, 8)),
               ((9, 13), (17, 13)), ((9, 17), (15, 17))],
}


def icon(master, name, color=TEXT, size=20):
    factor = 4
    image = Image.new("RGBA", (24 * factor, 24 * factor))
    draw = ImageDraw.Draw(image)
    for line in ICONS[name]:
        draw.line([(x * factor, y * factor) for x, y in line], fill=color, width=7, joint="curve")
    return ImageTk.PhotoImage(image.resize((size, size), Image.Resampling.LANCZOS), master=master)


def queue_stage_states(job):
    if not job:
        return {stage: "pending" for stage in STAGES}
    eligible = stages_for(job["options"])
    activity = job.get("activity")
    phase = activity["phase"] if activity else None
    current = phase if job["status"] == "running" and phase in eligible else job["next_stage"]
    current_index = eligible.index(current) if current in eligible else 0
    return {stage: ("skipped" if stage not in eligible else
                    "complete" if job["status"] in {"completed", "completed_with_warnings"}
                    or eligible.index(stage) < current_index else
                    ("error" if job["status"] == "failed" else "current")
                    if stage == current else "pending")
            for stage in STAGES}


def active_ocr_backend(job):
    """Report only the backend actually observed in this worker's OCR activity."""
    if job and job["status"] == "running" and (activity := job.get("activity")) and activity["phase"] == "ocr":
        return dict(activity).get("backend")
    return None


class StageRail(tk.Frame):
    """Real five-stage timeline; rendering is skipped if its state did not change."""

    STATES = {"complete": (GREEN, "Fertig"), "current": (ACCENT, ""),
              "error": (RED, "Fehlgeschlagen"), "skipped": (MUTED, "Nicht nötig"), "pending": (MUTED, "")}

    def __init__(self, parent):
        super().__init__(parent, background=PANEL, borderwidth=0, highlightthickness=0)
        self.columnconfigure(2, weight=1)
        self.items = {}
        self.last = None
        self.icons = [(icon(self, stage, TEXT, 18), icon(self, stage, MUTED, 18)) for stage in STAGES]
        for index, stage in enumerate(STAGES):
            dot = tk.Canvas(self, width=26, height=39, background=PANEL, borderwidth=0, highlightthickness=0)
            dot.grid(row=2 * index, column=0, sticky="ns")
            glyph = ttk.Label(self, image=self.icons[index][1], style="Panel.TLabel")
            glyph.grid(row=2 * index, column=1, padx=(4, 9), sticky="w")
            title = SelectableLabel(self, text=STAGE_LABELS[stage], style="PanelMuted.TLabel")
            title.grid(row=2 * index, column=2, sticky="ew")
            detail = tk.StringVar(master=self)
            caption = SelectableLabel(self, textvariable=detail, style="PanelMuted.TLabel", wraplength=125)
            caption.grid(row=2 * index, column=3, padx=(8, 0), sticky="e")
            self.items[stage] = (dot, glyph, title, detail)
            dot.bind("<Configure>", lambda _, value=stage: self._paint_dot(value))

    def _paint_dot(self, stage):
        dot, _, _, _ = self.items[stage]
        if self.last is None:
            return
        states = dict(self.last)
        index = STAGES.index(stage)
        height = dot.winfo_height()
        midpoint = height / 2
        state = states[stage]
        color = self.STATES[state][0]
        dot.delete("all")
        if index:
            previous = states[STAGES[index - 1]]
            dot.create_line(13, 0, 13, midpoint, fill=GREEN if previous == "complete" else EDGE, width=2)
        if index + 1 < len(STAGES):
            dot.create_line(13, midpoint, 13, height, fill=GREEN if state == "complete" else EDGE, width=2)
        dot.create_oval(5, midpoint - 8, 21, midpoint + 8, outline=color, width=2,
                        fill=color if state == "complete" else PANEL)
        if state == "complete":
            dot.create_line(9, midpoint, 12, midpoint + 3, 17, midpoint - 3, fill=PANEL, width=2)
        elif state in {"current", "error"}:
            dot.create_oval(10, midpoint - 3, 16, midpoint + 3, fill=color, outline="")
        elif state == "skipped":
            dot.create_line(10, midpoint, 16, midpoint, fill=MUTED, width=1)

    def set_job(self, job):
        states = queue_stage_states(job)
        snapshot = tuple(states.items())
        if self.last == snapshot:
            return
        self.last = snapshot
        for index, (stage, state) in enumerate(snapshot):
            _, glyph, title, detail = self.items[stage]
            strong = state in {"complete", "current", "error"}
            glyph.configure(image=self.icons[index][not strong])
            title.configure(foreground=TEXT if strong else MUTED)
            detail.set(self.STATES[state][1])
            self._paint_dot(stage)


def thumbnail_placeholder():
    card = Image.new("RGB", THUMB_SIZE, FIELD)
    draw = ImageDraw.Draw(card)
    x, y = 27, 11
    draw.rounded_rectangle((x, y, x + 20, y + 25), radius=3, outline=MUTED, width=1)
    for top, end in ((6, 14), (11, 11), (16, 15)):
        draw.line((x + 4, y + top, x + end, y + top), fill=ACCENT if top == 6 else MUTED)
    return card


def read_thumbnail(job):
    """Use one already-local source page; don't issue downloads while painting the queue."""
    try:
        path = original_location(job, job["options"])
        if not path.exists():
            return None
        with formats.chapter_pages(path) as pages:
            if not pages:
                return None
            first = (job["options"].get("replay_pages") or (1,))[0] - 1
            if not 0 <= first < len(pages):
                return None
            _, load = pages[first]
            return ImageOps.fit(load(), THUMB_SIZE, method=Image.Resampling.LANCZOS, centering=(.5, .28))
    except (OSError, ValueError, RuntimeError, BadZipFile, Image.DecompressionBombError, formats.pdfium.PdfiumError):
        return None
