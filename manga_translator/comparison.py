"""Synchronized source/render view with clickable OCR coordinates."""

import json
from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from . import formats
from .desktop_service import text_stage_status
from .exports import published_pdf
from .jobs import Queue
from .render import plain_text
from .replay import rendered_directory
from .staged_chapter import original_location
from .ui_widgets import AutoScrollbar, Choice, Scrollable, SelectableLabel
from .workflow import STAGE_LABELS, replay_next_stage, replay_scope, work_directory


@dataclass(frozen=True)
class TextSpot:
    number: int
    box: tuple[int, int, int, int]
    original: str
    german: str
    status: str
    placed: bool
    confirmed: bool


@dataclass(frozen=True)
class ComparisonPage:
    number: int
    original: Image.Image
    german: Image.Image | None
    spots: tuple[TextSpot, ...]
    has_draft: bool = False
    has_ocr: bool = False
    continue_translation: bool = False


def _snapshot(path, identifier):
    with Queue(path) as queue:
        row = dict(queue.get(identifier))
    return row, json.loads(row["settings"])


def pages_for(path, identifier):
    job, options = _snapshot(path, identifier)
    source = original_location(job, options)
    if not source.exists():
        raise ValueError("Keine Originalseiten verfügbar. Lade das Kapitel zuerst herunter.")
    with formats.chapter_pages(source) as pages:
        scope = replay_scope(options)
        numbers = tuple(n for n in range(1, len(pages) + 1) if scope is None or n in scope)
    if not numbers:
        raise ValueError("Dieses Kapitel enthält keine verfügbaren Originalseiten.")
    return numbers


def _text_spots(analysis, draft, result):
    if not analysis:
        return ()
    from .corrections import effective
    analysis, draft = effective(analysis, draft)
    lines = result.get("regions", [])
    translations = iter(draft.get("translations", []))
    spots = []
    for index, region in enumerate(analysis["regions"]):
        saved = lines[index] if index < len(lines) else {}
        target = next(translations, "") if region.get("status") == "offen" else ""
        target = plain_text(saved.get("formatted_german") or saved.get("german") or target or "")
        if box := region.get("box"):
            spots.append(TextSpot(index + 1, tuple(box), region.get("original", ""), target,
                                  text_stage_status(region, saved, target),
                                  saved.get("status") == "übersetzt",
                                  bool(region.get("text_confirmed") and region.get("status") == "offen"
                                       and not region.get("position_warning"))))
    return tuple(spots)


def _translated_image(job, options, number):
    filename = f"{number:04d}.png"
    directory = rendered_directory(job, options)
    work = work_directory(job)
    paths = (directory / filename, work / "pages" / filename, work / "result" / "pages" / filename)
    for path in dict.fromkeys(paths):
        if path.is_file():
            with Image.open(path) as image:
                return image.convert("RGB")
    output = Path(job["output"])
    if not (pdf := published_pdf(output)):
        return None
    try:
        report = json.loads((output / "report.json").read_text(encoding="utf-8"))
        order = [record["number"] for record in report.get("pages", []) if "number" in record]
    except (OSError, ValueError, TypeError):
        order = []
    scope = replay_scope(options)
    order = order or (sorted(scope) if scope is not None else [])
    if order and number not in order:
        return None
    index = order.index(number) if order else number - 1
    with formats.chapter_pages(pdf) as pages:
        return pages[index][1]() if index < len(pages) else None


def load_page(path, identifier, number):
    job, options = _snapshot(path, identifier)
    scope = replay_scope(options)
    source = original_location(job, options)
    if not source.exists():
        raise ValueError("Die Originalseiten sind nicht mehr verfügbar.")
    with formats.chapter_pages(source) as pages:
        if not 1 <= number <= len(pages) or (scope is not None and number not in scope):
            raise ValueError("Die Seite gehört nicht zu diesem Auftrag.")
        original = pages[number - 1][1]()
    return _assemble_page(path, identifier, job, options, number, original)


def first_page(path, identifier, preferred=None):
    """Enumerate and decode from one source handle, then publish the first pair."""
    job, options = _snapshot(path, identifier)
    source = original_location(job, options)
    if not source.exists():
        raise ValueError("Keine Originalseiten verfügbar. Lade das Kapitel zuerst herunter.")
    scope = replay_scope(options)
    with formats.chapter_pages(source) as pages:
        numbers = tuple(n for n in range(1, len(pages) + 1) if scope is None or n in scope)
        if not numbers:
            raise ValueError("Dieses Kapitel enthält keine verfügbaren Originalseiten.")
        number = preferred if preferred in numbers else numbers[0]
        original = pages[number - 1][1]()
    return numbers, _assemble_page(path, identifier, job, options, number, original)


def _assemble_page(path, identifier, job, options, number, original):
    with Queue(path) as queue:
        row = queue.db.execute("SELECT analysis, result FROM pages WHERE job=? AND number=?",
                               (identifier, number)).fetchone()
        draft = queue.db.execute("SELECT draft FROM translated_pages WHERE job=? AND number=?",
                                 (identifier, number)).fetchone()
        can_translate = (job["status"] == "waiting" and replay_scope(options) == {number}
                         and row is not None and not queue.archived(identifier)
                         and replay_next_stage(queue, job, options) == "translate")
    analysis = json.loads(row["analysis"]) if row and row["analysis"] else None
    result = json.loads(row["result"]) if row and row["result"] else {}
    drafts = json.loads(draft["draft"]) if draft else {}
    return ComparisonPage(number, original, _translated_image(job, options, number),
                          _text_spots(analysis, drafts, result), draft is not None,
                          analysis is not None, can_translate)


class ComparisonView(ttk.Frame):
    """Two page canvases in one shared viewport so zoom and scrolling stay linked."""

    def __init__(self, parent, database, task, back, replay):
        super().__init__(parent)
        self.database, self.task, self.back, self.replay = database, task, back, replay
        self.generation = 0
        self.identifier = None
        self.numbers = ()
        self.page = None
        self.highlight = None
        self.zoom = None
        self.busy = False
        self.replay_pending = None
        self.photos = {}
        self.photo_key = None
        self.layout = {}
        self.redraw_pending = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.heading = tk.StringVar(value="Seitenvergleich")
        self.chapter = tk.StringVar()
        self.page_pick = tk.StringVar()
        self.notice = tk.StringVar()
        self.ocr_frames = tk.BooleanVar(value=True)
        self.scale_text = tk.StringVar(value="Einpassen")

        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew", pady=(1, 8))
        ttk.Button(header, text="Zurück", command=self.back).pack(side="left", padx=(0, 10))
        SelectableLabel(header, textvariable=self.heading, style="Title.TLabel").pack(side="left")
        toolbar = ttk.Frame(self)
        toolbar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        toolbar.columnconfigure(1, weight=1)
        browse = ttk.Frame(toolbar)
        browse.grid(row=0, column=0, sticky="w")
        view = ttk.Frame(toolbar)
        view.grid(row=0, column=1, sticky="e")
        tools_below = False

        def layout_tools(event):
            nonlocal tools_below
            compact = event.width < browse.winfo_reqwidth() + view.winfo_reqwidth() + 14
            if compact != tools_below:
                tools_below = compact
                view.grid_configure(row=int(compact), column=0 if compact else 1,
                                    columnspan=2 if compact else 1,
                                    sticky="w" if compact else "e", pady=(5, 0) if compact else 0)

        toolbar.bind("<Configure>", layout_tools)
        self.prev = ttk.Button(browse, text="‹", width=2, command=lambda: self._step(-1))
        self.prev.pack(side="left")
        self.picker = Choice(browse, variable=self.page_pick, on_select=lambda _: self._pick(), placeholder="Seite")
        self.picker.pack(side="left", padx=4)
        self.next = ttk.Button(browse, text="›", width=2, command=lambda: self._step(1))
        self.next.pack(side="left")
        ttk.Checkbutton(browse, text="OCR-Rahmen", variable=self.ocr_frames, command=self._draw_frames).pack(
            side="left", padx=(11, 0))
        for label, fn in (("−", lambda: self._zoom(.8)), ("+", lambda: self._zoom(1.25)), ("Einpassen", self._fit)):
            ttk.Button(view, text=label, width=0 if label == "Einpassen" else -2, command=fn).pack(side="left", padx=(0, 4))
        SelectableLabel(view, textvariable=self.scale_text, style="Muted.TLabel").pack(side="left", padx=6)
        ttk.Button(view, text="Neu laden", command=self._reload).pack(side="left")

        content = ttk.Panedwindow(self, orient="horizontal")
        content.grid(row=2, column=0, sticky="nsew")
        viewer = ttk.Frame(content)
        viewer.rowconfigure(0, weight=1)
        viewer.columnconfigure(0, weight=1)
        content.add(viewer, weight=4)
        self.canvas = tk.Canvas(viewer, highlightthickness=0, background="#15171e")
        self.canvas.grid(row=0, column=0, sticky="nsew")
        ybar = AutoScrollbar(viewer, orient="vertical", command=self.canvas.yview)
        xbar = AutoScrollbar(viewer, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        self.canvas.bind("<Configure>", lambda _: self._queue_draw())
        self.canvas.bind("<Button-1>", self._choose)
        self.canvas.bind("<ButtonPress-2>", self._pan_start)
        self.canvas.bind("<B2-Motion>", self._pan_move)
        self.canvas.bind("<ButtonRelease-2>", self._pan_end)
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Button-4>", self._wheel)
        self.canvas.bind("<Button-5>", self._wheel)

        inspector = Scrollable(content, padding=(12, 12, 8, 8))
        px = self.winfo_toplevel()._manga_theme.px
        inspector.canvas.configure(width=px(218), height=260)
        content.add(inspector, weight=1)
        sidebar = inspector.content
        SelectableLabel(sidebar, textvariable=self.chapter, style="Muted.TLabel", wraplength=225).pack(anchor="w")
        self.spot_heading = tk.StringVar(value="Textstelle")
        SelectableLabel(sidebar, textvariable=self.spot_heading, style="Section.TLabel").pack(anchor="w", pady=(5, 6))
        self.spot_picker = Choice(sidebar, placeholder="Textstelle wählen", max_chars=20,
                                  on_select=lambda index: self._select(int(index)))
        self.spot_picker.pack(anchor="w", pady=(0, 10))
        self.source_text = self._text(sidebar, "Originaltext")
        self.target_text = self._text(sidebar, "Übersetzung")
        self.spot_status = tk.StringVar()
        self.spot_label = SelectableLabel(sidebar, textvariable=self.spot_status, wraplength=210, style="Muted.TLabel")
        self.spot_label.pack(anchor="w", pady=(6, 12))
        self.edit_button = ttk.Button(sidebar, text="Kapitel kontrollieren", command=self._review)
        self.edit_button.pack(fill="x", pady=(0, 5))
        self.render_button = ttk.Button(sidebar, text="Text ersetzen", style="Accent.TButton",
                                        command=lambda: self._start_replay("render"))
        self.render_button.pack(fill="x", pady=(0, 5))
        self.ocr_button = ttk.Button(sidebar, text="OCR wiederholen", command=lambda: self._start_replay("ocr"))
        self.ocr_button.pack(fill="x")
        self.translate_button = ttk.Button(sidebar, text="Weiter: Übersetzen",
                                           command=lambda: self._start_replay("translate"))
        self.replay_help = SelectableLabel(sidebar, text="Neu starten ersetzt die Ergebnisse ab dem gewählten Schritt in diesem Auftrag.",
                                          style="Muted.TLabel", wraplength=205)
        self.replay_help.pack(anchor="w", pady=(5, 0))
        SelectableLabel(self, textvariable=self.notice, style="Muted.TLabel", wraplength=700).grid(
            row=3, column=0, sticky="ew", pady=(7, 0))
        self._selected_text(None)

    @staticmethod
    def _text(parent, label):
        SelectableLabel(parent, text=label).pack(anchor="w", pady=(3, 3))
        field = tk.Text(parent, width=20, height=3, wrap="word", padx=8, pady=6,
                        highlightthickness=1, highlightbackground="#383049", relief="flat",
                        background="#1b1d26", foreground="#f5f4fb", selectbackground="#624b9b",
                        font="TkDefaultFont", exportselection=False)
        field.pack(fill="x", pady=(0, 7))
        field.configure(state="disabled")
        return field

    @staticmethod
    def _set_text(widget, value):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    def open(self, identifier, caption, *, passthrough=False, preferred=None):
        self.identifier = identifier
        self.replay_pending = None
        self.passthrough = passthrough
        self.generation += 1
        revision = self.generation
        self.page, self.highlight, self.numbers, self.zoom = None, None, (), None
        self.chapter.set(caption)
        self.heading.set("Seitenvergleich")
        self.page_pick.set("")
        self.picker.set_values(())
        self.notice.set("Suche Originalseiten …")
        self.busy = True
        self._selected_text(None)
        self._draw()
        self._buttons()

        def ready(result):
            if revision != self.generation:
                return
            self.numbers, page = result
            self.picker.set_values(self.numbers)
            self._show_page(page)

        self.task(lambda: first_page(self.database, identifier, preferred), ready,
                  lambda error: self._failed(revision, error))

    def _failed(self, revision, message):
        if revision != self.generation:
            return
        self.busy = False
        if self.page is not None:
            self.page_pick.set(str(self.page.number))
        self.notice.set(message)
        self._buttons()

    def _load(self, number):
        if number not in self.numbers or self.replay_pending:
            return
        self.generation += 1
        revision = self.generation
        identifier = self.identifier
        self.page_pick.set(str(number))
        self.notice.set(f"Lade Seite {number} …")
        self.busy = True
        self._buttons()

        def ready(page):
            if revision == self.generation:
                self._show_page(page)

        self.task(lambda: load_page(self.database, identifier, number), ready,
                  lambda error: self._failed(revision, error))

    def _show_page(self, page):
        self.page, self.highlight, self.busy = page, None, False
        self.page_pick.set(str(page.number))
        self.heading.set(f"Seite {page.number:02d} / {self.numbers[-1]}")
        if page.german is not None:
            self.notice.set("")
        elif page.continue_translation and page.has_ocr:
            count = sum(bool(spot.original) for spot in page.spots)
            self.notice.set(f"Texterkennung abgeschlossen: {count} Textstellen mit Lesung. Noch nicht übersetzt.")
        elif page.has_draft:
            self.notice.set("Übersetzung gespeichert. Mit „Text ersetzen“ ins Bild einsetzen.")
        else:
            self.notice.set("Für diese Seite ist noch kein deutsches Bild gespeichert.")
        self.spot_picker.set_values((str(index), f"#{spot.number}  {(spot.original or 'Ohne Text')[:25]}")
                                    for index, spot in enumerate(page.spots))
        self.spot_picker.set("")
        self._selected_text(None)
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self._draw()
        self._buttons()

    def _buttons(self):
        value = self.page_pick.get()
        n = int(value) if value.isdigit() else 0
        current = self.numbers.index(n) if n in self.numbers else -1
        free = self.replay_pending is None
        self.prev.configure(state="normal" if free and current > 0 else "disabled")
        self.next.configure(state="normal" if free and 0 <= current < len(self.numbers) - 1 else "disabled")
        self.picker.configure(state="normal" if free and self.numbers else "disabled")
        usable = free and not self.busy and self.page is not None and self.page.number == n
        self.ocr_button.configure(state="normal" if usable and not self.passthrough else "disabled")
        renderable = usable and (self.passthrough or self.page.has_draft or any(spot.german for spot in self.page.spots))
        self.edit_button.configure(state="normal" if usable and not self.passthrough else "disabled")
        self.render_button.configure(state="normal" if renderable else "disabled")
        if self.page and self.page.continue_translation:
            if not self.translate_button.winfo_manager():
                self.translate_button.pack(fill="x", pady=(5, 0), before=self.replay_help)
            self.translate_button.configure(state="normal" if usable else "disabled")
        else:
            self.translate_button.pack_forget()

    def _review(self):
        from .review import Review
        Review(self)

    def begin_replay(self, action, number):
        self.replay_pending = (None, action, number)
        self.notice.set(f"{STAGE_LABELS[action]} für Seite {number} wird vorbereitet …")
        self._buttons()

    def watch_replay(self, test, action, number):
        self.replay_pending = (test, action, number)
        self.notice.set(f"{STAGE_LABELS[action]} für Seite {number} eingereiht …")
        self._buttons()

    def replay_failed(self, message):
        self.replay_pending = None
        self.notice.set(message)
        self._buttons()

    def update_replay(self, jobs):
        if not self.replay_pending:
            return
        test, action, number = self.replay_pending
        if test is None or (job := jobs.get(test)) is None:
            return
        label = STAGE_LABELS[action]
        state = job["status"]
        if state in {"queued", "running"}:
            self.notice.set(f"{label} für Seite {number} "
                            + ("läuft …" if state == "running" else "eingereiht …"))
        elif state in {"failed", "cancelled", "paused", "missing"} or job["archived"]:
            self.replay_failed(job["error"] or f"{label} wurde nicht abgeschlossen. Siehe Warteschlange.")
        else:
            # Reload the page the user selected after the worker committed it.
            caption = (job["options"].get("catalog") or {}).get("chapter") or self.chapter.get()
            self.open(test, caption, passthrough=self.passthrough, preferred=number)

    def _start_replay(self, action):
        if (self.replay_pending is None and not self.busy and self.page is not None
                and str(self.page.number) == self.page_pick.get()):
            self.replay(self.identifier, action, self.page.number)

    def _reload(self):
        if self.page_pick.get().isdigit():
            self._load(int(self.page_pick.get()))

    def _pick(self):
        self._reload()

    def _step(self, delta):
        if self.page_pick.get().isdigit():
            number = int(self.page_pick.get())
            if number in self.numbers:
                index = self.numbers.index(number) + delta
                if 0 <= index < len(self.numbers):
                    self._load(self.numbers[index])

    def _fit(self):
        self.zoom = None
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self._draw()

    def _zoom(self, factor):
        if self.page:
            fit = self.layout.get("scale", 1)
            self.zoom = max(.15, min(2.5, (self.zoom or fit) * factor))
            self._draw()

    def _pan_start(self, event):
        self.canvas.configure(cursor="fleur")
        self.canvas.scan_mark(event.x, event.y)
        return "break"

    def _pan_move(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        return "break"

    def _pan_end(self, _event):
        self.canvas.configure(cursor="")
        return "break"

    def _wheel(self, event):
        upward = event.num == 4 or event.delta > 0
        if event.state & 4:
            self._zoom(1.15 if upward else 1 / 1.15)
        elif event.state & 1:
            self.canvas.xview_scroll(-2 if upward else 2, "units")
        else:
            self.canvas.yview_scroll(-2 if upward else 2, "units")
        return "break"

    def _queue_draw(self):
        if self.redraw_pending is not None:
            self.after_cancel(self.redraw_pending)
        self.redraw_pending = self.after(30, self._draw)

    def _draw(self):
        if self.redraw_pending is not None:
            self.after_cancel(self.redraw_pending)
            self.redraw_pending = None
        c = self.canvas
        if not self.page:
            c.delete("all")
            self.layout = {}
            self.photos = {}
            self.photo_key = None
            c.configure(scrollregion=(0, 0, 1, 1))
            return
        w, h = max(50, c.winfo_width()), max(60, c.winfo_height())
        a, b = self.page.original, self.page.german
        gap, margin, header = 14, 8, 32
        # A published PDF can rasterize at a different DPI than the source.
        # Compare the same physical page width, independent of raw pixels.
        page_w = a.width
        german_h = b.height * a.width / b.width if b else 0
        page_h = max(a.height, german_h)
        fit = max(.01, min(1., (w - gap - margin * 2) / (page_w * 2), (h - header - margin) / page_h))
        # Cap transient Tk textures for unusually large scans without altering
        # any source image or its OCR coordinates.
        max_texture = min(4096 / max(page_w, page_h), (8_000_000 / (page_w * page_h)) ** .5)
        scale = min(self.zoom or fit, max_texture)
        if self.zoom is not None:
            self.zoom = scale
        self.scale_text.set(f"{round(scale*100)} %")
        col = max(1, round(page_w * scale))
        block_w = 2 * col + gap
        left = max(margin, (w - block_w) // 2)
        sizes = ((col, max(1, round(a.height * scale))),
                 (col, max(1, round(german_h * scale))))
        photo_key = (id(self.page), sizes)
        if photo_key != self.photo_key:
            photos = {}
            for i, image in enumerate((a, b)):
                if image is not None:
                    scaled = (image if image.size == sizes[i] else
                              image.resize(sizes[i], Image.Resampling.LANCZOS, reducing_gap=3))
                    photos[i] = ImageTk.PhotoImage(scaled, master=c)
            self.photos, self.photo_key = photos, photo_key
        # Both images are ready; replace them in the same canvas paint.
        c.delete("all")
        for i, (name, image) in enumerate((("Original", a), ("Deutsch", b))):
            x = left + i * (col + gap)
            c.create_text(x, 12, anchor="w", fill="#f1edf8", text=name, font="TkDefaultFont")
            if image is None:
                c.create_rectangle(x, header, x + col, header + round(page_h*scale),
                                   fill="#191b22", outline="#303341")
                c.create_text(x + col / 2, header + 50, anchor="n", width=max(10, col - 8),
                              fill="#aaa5b7", text="Noch nicht eingesetzt")
                continue
            c.create_image(x, header, anchor="nw", image=self.photos[i])
        # A stale viewport-sized scrollregion can make the two scrollbars
        # alternately appear and hide during page changes. Only request
        # scrolling for actual content overflow, never for a fitted page.
        extent = (left + block_w + margin, header + max(sizes[0][1], sizes[1][1]) + margin)
        c.configure(scrollregion=(0, 0, *(extent if self.zoom is not None else (1, 1))))
        self.layout = {"x": left, "y": header, "scale": scale}
        self._draw_frames()

    def _draw_frames(self):
        self.canvas.delete("ocr")
        if not (self.page and self.layout and self.ocr_frames.get()):
            return
        x, y, scale = (self.layout[key] for key in ("x", "y", "scale"))
        for index, spot in enumerate(self.page.spots):
            left, top, width, height = spot.box
            chosen = index == self.highlight
            color = "#8b59ff" if chosen else "#22a36a" if spot.placed or spot.confirmed else "#d68820"
            opts = {"dash": (4, 3)} if not chosen and not spot.placed and not spot.confirmed else {}
            self.canvas.create_rectangle(x + left*scale, y + top*scale, x + (left+width)*scale,
                                         y + (top+height)*scale, outline=color, width=3 if chosen else 1,
                                         tags=("ocr",), **opts)

    def _choose(self, event):
        if not (self.page and self.layout and self.ocr_frames.get()):
            return
        x, y, scale = (self.layout[key] for key in ("x", "y", "scale"))
        px, py = (self.canvas.canvasx(event.x) - x) / scale, (self.canvas.canvasy(event.y) - y) / scale
        found = [(w*h, i) for i, spot in enumerate(self.page.spots) for l, t, w, h in [spot.box]
                 if l <= px <= l+w and t <= py <= t+h]
        if found:
            choices = [i for _, i in sorted(found)]
            index = (choices[(choices.index(self.highlight)+1) % len(choices)]
                     if self.highlight in choices else choices[0])
            self._select(index)

    def _select(self, index):
        if self.page and 0 <= index < len(self.page.spots):
            self.highlight = index
            self.spot_picker.set(index)
            self._selected_text(self.page.spots[index])
            self._draw_frames()

    def _selected_text(self, spot):
        self.spot_heading.set(f"Textstelle {spot.number}" if spot else "Textstelle")
        self._set_text(self.source_text, (spot.original or "Nicht gelesen") if spot else "")
        self._set_text(self.target_text, (spot.german or "Keine Übersetzung gespeichert") if spot else "")
        self.spot_status.set(spot.status if spot else "Klick auf einen OCR-Rahmen.")
        muted = ttk.Style(self).lookup("Muted.TLabel", "foreground")
        self.spot_label.configure(foreground="#82e5a1" if spot and spot.placed else muted)
