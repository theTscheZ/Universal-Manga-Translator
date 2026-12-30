"""Native Windows interface for manga discovery, imports, and the chapter queue."""

import io
import os
import queue
import sqlite3
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path
from time import monotonic
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageTk

from . import baberu, chatgpt, detector, formats, koharu, model_inventory, models, ocr_language, ocr_preview, ocr_runtime
from .desktop_service import DesktopService, FINISHED, STATUSES, chapter_range, progress_text, selectable
from .desktop_theme import UI_FONT, apply_theme as _styles, enable_system_dpi_awareness, section_card, section_heading
from .comparison import ComparisonView
from .exports import local_metadata, published_pdf
from .jobs import profile_key, worker_lock
from .profile_dialog import ProfileDialog
from .queue_panel import (ACCENT, ACTIVE, BG, EDGE, FIELD, GREEN, MUTED, PANEL, TEXT,
                          StageRail, active_ocr_backend, icon, read_thumbnail, thumbnail_placeholder)
from .queue_selection import QueueSelection
from .staged_chapter import original_location
from .table_order import TableOrder
from .replay import REPLAY_STAGES, rendered_directory
from .replay_dialog import dialog_origin, fitted_label
from .window_geometry import WindowGeometry, work_areas
from .workflow import STAGES, STAGE_LABELS
from .providers import LANGUAGES
from .ui_widgets import (AutoScrollbar, Choice, ColumnWidths, Scrollable, SelectableLabel, copyable_tree,
                         popup_menu, post_popup, show_message)



ASSETS = Path(__file__).resolve().parents[1] / ".assets"
SOURCES = {"auto": "Automatisch", **{code: LANGUAGES[code] for code in ("en", "ja", "zh")}}
LOCAL_MODEL_CHOICES = tuple(name for name in models.MODEL_SIZES if not name.casefold().startswith("qwen"))


def _model_key(name):
    return "".join(char for char in name.casefold() if char.isalnum())


def _chatgpt_menu_choices(options):
    """Show the friendly name only; disambiguate genuinely different colliding names."""
    unique = {}
    seen = set()
    for model_id, name in options:
        if model_id.casefold() not in seen:
            seen.add(model_id.casefold())
            unique[model_id] = name.strip() or model_id
    primary = {}
    for model_id, label in unique.items():
        key = _model_key(label)
        if key not in primary or key == _model_key(model_id):
            primary[key] = model_id
    return tuple((model_id, label if primary[_model_key(label)] == model_id
                  else f"{label} ({model_id})") for model_id, label in unique.items())


def _tree(parent, columns, select="browse", *, action_menu=False):
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=tuple(column[0] for column in columns),
                        show="headings", selectmode=select)
    for name, label in columns:
        tree.heading(name, text=label, anchor="w")
        tree.column(name, width=60, minwidth=24, stretch=False)
    scroll = AutoScrollbar(frame, orient="vertical", command=tree.yview)
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=1)
    tree.grid(row=0, column=0, sticky="nsew")
    scroll.grid(row=0, column=1, sticky="ns")
    tree.configure(yscrollcommand=scroll.set)
    across = AutoScrollbar(frame, orient="horizontal", command=tree.xview)
    across.grid(row=1, column=0, sticky="ew")
    tree.configure(xscrollcommand=across.set)
    tree.column_widths = ColumnWidths(tree)
    # Only one handler may own the right-click; Ctrl+C remains available in either case.
    copyable_tree(tree, cell_menu=not action_menu)
    return frame, tree


def _local_table_scroll(frame, tree, *, rows=6):
    """Keep long headers inside a scrollable table, not a wider app pane."""
    tree.configure(height=rows)
    root = tree.winfo_toplevel()
    style = ttk.Style(root)
    row_height = int(style.lookup("Treeview", "rowheight"))
    frame.configure(width=1, height=rows * row_height + root._manga_theme.px(56))
    frame.grid_propagate(False)


def _set_rows(tree, rows):
    selected = tree.selection()
    identifiers = set()
    changed = False
    for identifier, values in rows:
        identifiers.add(identifier)
        if tree.exists(identifier):
            if tuple(map(str, tree.item(identifier, "values"))) != tuple(map(str, values)):
                tree.item(identifier, values=values)
                changed = True
        else:
            tree.insert("", "end", iid=identifier, values=values)
            changed = True
    for identifier in tree.get_children():
        if identifier not in identifiers:
            tree.delete(identifier)
            changed = True
    tree.column_widths.set_rows(rows, changed=changed)
    selection = tuple(identifier for identifier in selected if identifier in identifiers)
    if selection and selection != tree.selection():
        tree.selection_set(selection)


QUEUE_VISIBLE = frozenset({"queued", "running", "paused", "failed", "waiting"})
QUEUE_RESUMABLE = frozenset({"paused", "failed"})
QUEUE_PAUSABLE = frozenset({"queued", "running"})


def _selection_profile(jobs):
    keys = {profile_key(job["options"]) for job in jobs}
    return next(iter(keys)) if len(keys) == 1 else None


def _queue_title(job):
    catalog = job["options"].get("catalog") or {}
    manga = catalog.get("manga") or Path(job["source"]).stem
    chapter = catalog.get("chapter") or ""
    return f"{manga} · {chapter}" if chapter else manga


def _replay_choices(job):
    return tuple((step, STAGE_LABELS[step]) for step in REPLAY_STAGES
                 if not job["options"].get("passthrough") or step not in {"ocr", "translate"})


def _replay_default(job, choices):
    return job["next_stage"] if any(step == job["next_stage"] for step, _ in choices) else choices[0][0]


def _queue_page_spec(pages):
    pages = sorted(set(pages or ()))
    if not pages:
        return ""
    spans = []
    first = last = pages[0]
    for number in pages[1:]:
        if number == last + 1:
            last = number
        else:
            spans.append(str(first) if first == last else f"{first}–{last}")
            first = last = number
    spans.append(str(first) if first == last else f"{first}–{last}")
    return ", ".join(spans)


def _queue_scope(job):
    options = job["options"]
    pages = options.get("replay_pages") or ()
    if pages:
        return ("Testkopie · Seite " if len(set(pages)) == 1 else "Testkopie · Seiten ") + _queue_page_spec(pages)
    return "Testkopie · Ganzes Kapitel" if options.get("replay_origin") is not None else "Ganzes Kapitel"


def _queue_status(job):
    if job["status"] == "waiting":
        return "Bereit"
    if job["status"] == "running":
        activity = job.get("activity")
        return STAGE_LABELS.get(activity["phase"], _queue_next(job)) if activity else _queue_next(job)
    return STATUSES[job["status"]]



def _queue_row(job):
    """Keep title, series, chapter and status in independent cells."""
    options = job["options"]
    catalog = options.get("catalog") or {}
    series = catalog.get("manga") or ""
    label = catalog.get("chapter") or ""
    number = catalog.get("chapter_number")
    title = catalog.get("chapter_title") or ""
    prefix, separator, suffix = label.partition(" · ")
    is_chapter_label = prefix.startswith("Kapitel ") or prefix == "Sonderkapitel"
    if not title and separator and is_chapter_label:
        title = suffix  # Older records may only have the combined label.
    if not title:
        if label and not is_chapter_label and label != series:
            title = label
        elif not series and not options.get("remote"):
            title = Path(job["source"]).stem
    chapter = str(number) if number not in ("", None) else ""
    if not chapter and is_chapter_label:
        chapter = prefix.removeprefix("Kapitel ")
    state = _queue_status(job)
    if options.get("replay_step"):
        state = "Test: " + state
    # job_runs exists in old databases too; missing simply means no known start,
    # never substitute the host clock or a source file timestamp.
    started_ns = job.get("started_ns")
    started = datetime.fromtimestamp(started_ns // 1_000_000_000).strftime("%d.%m.%Y %H:%M") if started_ns else ""
    return title or "—", series or "—", chapter or "—", state, started or "—"

def _queue_next(job):
    return STAGE_LABELS.get(job["next_stage"], "Verarbeiten")


def _queue_global_action(paused, jobs):
    if paused:
        return "Warteschlange fortsetzen", "resume"
    if any(job["status"] == "running" for job in jobs):
        return "Warteschlange pausieren", "pause"
    return "Warteschlange starten", "start" if any(job["status"] == "queued" for job in jobs) else None


def _queue_primary_action(selected):
    waiting = [job for job in selected if job["status"] == "waiting"]
    if waiting:
        stages = {_queue_next(job) for job in waiting}
        step = next(iter(stages)) if len(stages) == 1 else "Nächste Schritte"
        return f"Weiter: {step}", "next"
    if len(selected) == 1 and selected[0]["status"] == "queued":
        return "Auftrag starten", "start"
    resumable = [job for job in selected if job["status"] in QUEUE_RESUMABLE]
    if resumable:
        return ("Erneut versuchen" if all(job["status"] == "failed" for job in resumable)
                else "Fortsetzen"), "resume"
    if any(job["status"] == "running" for job in selected):
        return "Pausieren", "pause"
    if len(selected) == 1:
        return STATUSES[selected[0]["status"]], None
    return ("Auswahl" if selected else "Auftrag auswählen"), None


class Desktop:
    def __init__(self, root, service=None):
        self.root = root
        self.service = service or DesktopService()
        self.preferences = self.service.settings()
        self.cloud_preferences = self.service.cloud_settings()
        self.cloud_setup_busy = False
        self.events = queue.SimpleQueue()
        self.jobs = {}
        self.queue_globally_paused = False
        self.manga = None
        self.titles = {}
        self.chapters = []
        self.remote_generation = 0
        self.status = tk.StringVar()
        self.queue_marked = tk.StringVar()
        self.tabs = {}
        self.nav = {}
        self.current_tab = ""
        root.title("Universal Manga Translator")
        root.geometry("1220x780")
        root.minsize(740, 450)
        _styles(root)
        self._shell()
        self._search_tab()
        self._import_tab()
        self._library_tab()
        self._queue_tab()
        self._history_tab()
        self._models_tab()
        self._settings_tab()
        self.show("Entdecken")
        self._refresh()
        root.after(100, self._drain_events)

    def _shell(self):
        layout = ttk.Frame(self.root)
        layout.pack(fill="both", expand=True)
        layout.columnconfigure(2, weight=1)
        layout.rowconfigure(2, weight=1)
        header = ttk.Frame(layout, style="Sidebar.TFrame", padding=(15, 9))
        header.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.brand_icon = icon(self.root, "book", ACCENT, 27)
        ttk.Label(header, image=self.brand_icon, style="Panel.TLabel").pack(side="left")
        SelectableLabel(header, text="Manga Translator", style="Panel.TLabel",
                        font=(UI_FONT, 15, "bold")).pack(side="left", padx=(11, 0))
        tk.Frame(layout, background=EDGE, height=1).grid(row=1, column=0, columnspan=3, sticky="ew")
        sidebar_width = min(233, self.root._manga_theme.px(183))
        sidebar = ttk.Frame(layout, style="Sidebar.TFrame", width=sidebar_width, padding=(9, 14))
        sidebar.grid(row=2, column=0, sticky="ns")
        sidebar.grid_propagate(False)
        sidebar.columnconfigure(0, weight=1)
        tk.Frame(layout, background=EDGE, width=1).grid(row=2, column=1, sticky="ns")
        self.nav_icons = {}
        for index, (name, glyph) in enumerate((
                ("Entdecken", "discover"), ("Bibliothek", "library"), ("Warteschlange", "queue"),
                ("Dateiimport", "import"), ("Verlauf", "history"), ("Modelle", "models"),
                ("Einstellungen", "settings"))):
            self.nav_icons[name] = (icon(self.root, glyph), icon(self.root, glyph, BG))
            button = ttk.Button(sidebar, text="  " + name, image=self.nav_icons[name][0], compound="left",
                                style="Nav.TButton", command=lambda name=name: self.show(name))
            button.grid(row=index, column=0, sticky="ew", pady=(0, 5))
            self.nav[name] = button
        self.body = ttk.Frame(layout, padding=(22, 18, 19, 8))
        self.body.grid(row=2, column=2, sticky="nsew")
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)
        footer = ttk.Frame(self.body)
        footer.grid(row=1, column=0, sticky="ew", pady=(9, 0))
        footer.columnconfigure(0, weight=1)
        SelectableLabel(footer, textvariable=self.status, style="Muted.TLabel", fixed_lines=1).grid(
            row=0, column=0, sticky="ew")
        SelectableLabel(footer, textvariable=self.queue_marked, style="Muted.TLabel",
                        fixed_lines=1, columns=18, justify="right").grid(row=0, column=1, sticky="e", padx=(8, 0))
        compact = False

        def fit_navigation():
            # The fixed rail must fit the measured labels in their current
            # styles, including the bold selected button at system DPI.
            requested = max(button.winfo_reqwidth() for button in self.nav.values())
            needed = max(sidebar_width - (13 if compact else 0), requested + 18)
            if int(sidebar.cget("width")) != needed:
                sidebar.configure(width=needed)

        self._fit_navigation = fit_navigation
        self.root.after_idle(fit_navigation)

        def fit_shell(event):
            nonlocal compact
            if event.widget is not self.root:
                return
            narrow = event.width < 900
            if narrow == compact:
                return
            compact = narrow
            fit_navigation()
            self.body.configure(padding=(15, 14, 11, 8) if narrow else (22, 18, 19, 8))

        self.root.bind("<Configure>", fit_shell, add="+")

    def _tab(self, key, title, caption=None):
        viewport = Scrollable(self.body, padding=(0, 0, 8, 8))
        viewport.grid(row=0, column=0, sticky="nsew")
        viewport.grid_remove()
        self.tabs[key] = viewport
        frame = viewport.content
        if title:
            SelectableLabel(frame, text=title, style="Title.TLabel").pack(anchor="w", pady=(0, 5))
        if caption:
            SelectableLabel(frame, text=caption, style="Muted.TLabel").pack(anchor="w", pady=(0, 18))
        return frame

    def show(self, key):
        previous = self.current_tab
        if key != previous:
            if previous:
                self.tabs[previous].grid_remove()
            self.current_tab = key
            self.tabs[key].grid()
        active = self._comparison_back if key == "Seitenvergleich" else key
        old_active = self._comparison_back if previous == "Seitenvergleich" else previous
        if old_active != active:
            if old_active in self.nav:
                self.nav[old_active].configure(style="Nav.TButton", image=self.nav_icons[old_active][0])
            self.nav[active].configure(style="Selected.Nav.TButton", image=self.nav_icons[active][1])
            self.root.after_idle(self._fit_navigation)
        self._queue_selection_summary()
        if key == "Modelle":
            self._refresh_models()
        elif key == "Verlauf":
            self._refresh_history()
        elif key == "Bibliothek":
            self._refresh_library(force=key != previous)
        elif key == "Warteschlange":
            self.root.after(70, self._queue_refresh_thumbnails)

    def _task(self, action, success, failure=None):
        def work():
            try:
                result = action()
            except Exception as error:
                self.events.put((failure or self._error, str(error)))
            else:
                self.events.put((success, result))

        threading.Thread(target=work, daemon=True).start()

    def _drain_events(self):
        try:
            while True:
                callback, value = self.events.get_nowait()
                callback(value)
        except queue.Empty:
            pass
        self.root.after(100, self._drain_events)

    def _error(self, text):
        self.status.set(text)
        show_message(self.root, "Manga Translator", text)

    def _search_tab(self):
        frame = self._tab("Entdecken", "Manga entdecken", "Suche nach einem Titel oder füge einen MangaDex-Link ein.")
        search = section_card(frame, "Auf MangaDex suchen")
        query = ttk.Frame(search, style="Panel.TFrame")
        query.pack(fill="x")
        self.query = tk.StringVar()
        entry = ttk.Entry(query, textvariable=self.query)
        entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        entry.bind("<Return>", lambda _: self._search())
        ttk.Button(query, text="Suchen", style="Accent.TButton", command=self._search).pack(side="right")
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=3)
        body.rowconfigure(0, weight=1)

        results = ttk.Frame(body, style="Card.TFrame", padding=(12, 10))
        section_heading(results, "Suchergebnisse")
        title_table, self.title_tree = _tree(results, (("title", "Titel"),))
        title_table.pack(fill="both", expand=True)
        self.title_tree.bind("<<TreeviewSelect>>", self._manga_selected)

        detail = ttk.Frame(body, style="Card.TFrame", padding=(13, 10))
        section_heading(detail, "Manga & Kapitel")
        info = ttk.Frame(detail, style="Panel.TFrame")
        info.pack(fill="x", pady=(0, 10))
        self.cover = ttk.Label(info, style="PanelMuted.TLabel")
        self.cover.pack(side="left", padx=(0, 8))
        words = ttk.Frame(info, style="Panel.TFrame")
        words.pack(side="left", fill="both", expand=True)
        self.series_title = tk.StringVar(value="Noch kein Titel ausgewählt")
        SelectableLabel(words, textvariable=self.series_title, style="Panel.TLabel",
                  font=(UI_FONT, 13, "bold"), wraplength=480).pack(anchor="w", pady=(0, 3))
        self.description = tk.Text(words, height=4, width=28, wrap="word", borderwidth=0, highlightthickness=0,
                                   bg=PANEL, fg=MUTED, font=(UI_FONT, 10))
        self.description.pack(fill="x")
        self._describe("Wähle einen Titel, um die verfügbaren Kapitel zu sehen.")

        ttk.Separator(detail).pack(fill="x", pady=(0, 8))
        controls = ttk.Frame(detail, style="Panel.TFrame")
        controls.pack(fill="x", pady=(0, 7))
        self.lang_filter = tk.StringVar(value="Alle Sprachen")
        self.languages = Choice(controls, variable=self.lang_filter, values=("Alle Sprachen",),
                                on_select=lambda _: self._show_chapters())
        self.languages.pack(side="left")
        ttk.Button(controls, text="Kapitel laden", command=self._load_feed).pack(side="left", padx=(6, 0))
        ttk.Button(controls, text="Manga-Kontext", command=self._online_context).pack(side="left", padx=(6, 0))

        chapter_columns = (("chapter", "Kapitel"),
                           ("vol", "Band"),
                           ("lang", "Sprache"),
                           ("pages", "Seiten"),
                           ("state", "Status"))
        chapter_table, self.chapter_tree = _tree(detail, chapter_columns, "extended")
        actions = ttk.Frame(detail, style="Panel.TFrame")
        actions.pack(side="bottom", fill="x", pady=(8, 0))
        extras = ttk.Frame(detail, style="Panel.TFrame")
        extras.pack(side="bottom", fill="x", pady=(7, 0))
        pick = ttk.Frame(detail, style="Panel.TFrame")
        pick.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(pick, text="Alle", command=lambda: self._select("all")).pack(side="left")
        ttk.Button(pick, text="Offene", command=lambda: self._select("missing")).pack(side="left", padx=(6, 8))
        self.from_chapter = tk.StringVar()
        self.to_chapter = tk.StringVar()
        ttk.Entry(pick, textvariable=self.from_chapter, width=5).pack(side="left")
        SelectableLabel(pick, text="bis", style="Panel.TLabel").pack(side="left", padx=4)
        ttk.Entry(pick, textvariable=self.to_chapter, width=5).pack(side="left")
        ttk.Button(pick, text="Bereich", command=lambda: self._select("range")).pack(side="left", padx=6)

        self.remote_sfx = tk.BooleanVar()
        ttk.Checkbutton(actions, text="Soundeffekte übersetzen", variable=self.remote_sfx,
                        style="Switch.TCheckbutton").pack(side="left")
        self.process_selection = ttk.Button(actions, text="Auswahl verarbeiten", style="Accent.TButton",
                                            command=self._enqueue_online)
        self.process_selection.pack(side="right")
        ttk.Button(extras, text="Neu verarbeiten", command=lambda: self._enqueue_online(fresh=True)).pack(
            side="left", padx=(0, 6))
        ttk.Button(extras, text="Nur herunterladen", command=lambda: self._enqueue_online(True)).pack(side="left")
        _local_table_scroll(chapter_table, self.chapter_tree)
        chapter_table.pack(fill="both", expand=True)

        canvas = self.tabs["Entdecken"].canvas
        wide = None

        def reflow(_event=None):
            nonlocal wide
            current = canvas.winfo_width() >= 710
            if wide == current:
                return
            wide = current
            results.grid_forget()
            detail.grid_forget()
            body.columnconfigure(1, weight=int(wide) * 3)
            body.rowconfigure(0, weight=int(wide))
            body.rowconfigure(1, weight=int(not wide))
            results.grid(row=0, column=0, sticky="nsew", padx=(0, 12 if wide else 0))
            detail.grid(row=0 if wide else 1, column=1 if wide else 0, sticky="nsew",
                        pady=(0, 0) if wide else (12, 0))
            _local_table_scroll(title_table, self.title_tree, rows=6 if wide else 3)

        canvas.bind("<Configure>", reflow, add="+")
        reflow()

    def _online_context(self):
        if self.manga is None:
            self.status.set("Wähle zuerst einen Manga aus.")
        else:
            ProfileDialog(self, self.manga.id, self.manga.title)

    def _local_context(self):
        title = self.import_title.get().strip()
        if not title:
            self.status.set("Gib zuerst den Manga-Titel ein.")
        else:
            ProfileDialog(self, self.service.local_series(title), title)

    def _describe(self, description):
        self.description.configure(state="normal")
        self.description.delete("1.0", "end")
        self.description.insert("1.0", description[:2500])
        self.description.configure(state="disabled")

    def _search(self):
        query = self.query.get().strip()
        if not query:
            return
        self.remote_generation += 1
        generation = self.remote_generation
        self.status.set("Frage MangaDex ab …")
        self.manga = None
        self.chapters = []
        self.titles = {}
        self.series_title.set("MangaDex")
        self._describe("Suche läuft …")
        self.cover.configure(image="")
        _set_rows(self.title_tree, [])
        self._show_chapters()
        if "://" in query:
            self._task(lambda: self.service.provider.resolve(query),
                       lambda result: self._resolved(result) if generation == self.remote_generation else None,
                       lambda error: self._remote_error(generation, error))
        else:
            self._task(lambda: self.service.provider.search(query),
                       lambda titles: self._results(titles) if generation == self.remote_generation else None,
                       lambda error: self._remote_error(generation, error))

    def _remote_error(self, generation, error):
        if generation == self.remote_generation:
            self._describe(error)
            self.status.set(error)

    def _results(self, titles):
        self.titles = {manga.id: manga for manga in titles}
        _set_rows(self.title_tree, [(manga.id, (manga.title,)) for manga in titles])
        self.status.set(f"{len(titles)} Titel gefunden")
        if len(titles) == 1:
            self.title_tree.selection_set(titles[0].id)
        elif titles:
            self._describe("Wähle einen Titel aus der Liste.")
        else:
            self._describe("Kein Titel gefunden.")

    def _resolved(self, result):
        manga, chapter = result
        self._display_manga(manga, chapter)
        self._results([manga])

    def _manga_selected(self, _):
        selected = self.title_tree.selection()
        if selected and selected[0] in self.titles and (not self.manga or self.manga.id != selected[0]):
            self._display_manga(self.titles[selected[0]], None)

    def _display_manga(self, manga, chapter):
        self.remote_generation += 1
        generation = self.remote_generation
        self.manga = manga
        self.series_title.set(manga.title)
        self._describe(manga.description or "Für diesen Titel ist keine Beschreibung verfügbar.")
        self.cover.configure(image="")
        self._task(lambda: self.service.cover(manga),
                   lambda payload: self._show_cover(payload, generation),
                   lambda _: None)
        self._accept_feed([chapter] if chapter else [])
        if chapter:
            self.chapter_tree.selection_set(chapter.id)
        else:
            self._load_feed()

    def _show_cover(self, payload, generation):
        if payload and generation == self.remote_generation:
            try:
                with Image.open(io.BytesIO(payload)) as image:
                    image.thumbnail((85, 110))
                    self.cover_photo = ImageTk.PhotoImage(image)
                self.cover.configure(image=self.cover_photo)
            except (OSError, ValueError, Image.DecompressionBombError):
                self.cover.configure(image="")

    def _load_feed(self):
        if not self.manga:
            return
        manga = self.manga
        generation = self.remote_generation
        self.status.set("Lade Kapitel …")
        self._task(lambda: self.service.provider.chapters(manga.id),
                   lambda chapters: self._accept_feed(chapters) if generation == self.remote_generation else None,
                   lambda error: self._remote_error(generation, error))

    def _accept_feed(self, chapters):
        self.chapters = chapters
        languages = sorted({LANGUAGES.get(chapter.language, chapter.language) for chapter in chapters})
        self.languages.set_values(("Alle Sprachen", *languages))
        self.lang_filter.set("Alle Sprachen")
        self._show_chapters()
        self.status.set(f"{len(chapters)} Kapitelausgaben")

    def _visible(self):
        selected = self.lang_filter.get()
        return [chapter for chapter in self.chapters
                if selected == "Alle Sprachen" or LANGUAGES.get(chapter.language, chapter.language) == selected]

    def _show_chapters(self):
        states = {job["options"].get("remote", {}).get("chapter"): job["catalog_status"]
                  for job in self.jobs.values() if job.get("catalog_status")}
        _set_rows(self.chapter_tree, [(chapter.id, (chapter.label, chapter.volume or "–",
                                                   LANGUAGES.get(chapter.language, chapter.language),
                                                   chapter.pages if not chapter.external else "–",
                                                   "Extern" if chapter.external else
                                                   STATUSES.get(states.get(chapter.id), "")))
                                     for chapter in self._visible()])

    def _select(self, mode):
        try:
            chapters = self._visible()
            if mode == "range":
                chapters = chapter_range(chapters, self.from_chapter.get().strip(), self.to_chapter.get().strip())
            known = {job["options"].get("remote", {}).get("chapter") for job in self.jobs.values()
                     if job.get("catalog_status") not in {None, "cancelled", "missing"}}
            known_labels = {job["options"].get("catalog", {}).get("chapter_number") for job in self.jobs.values()
                            if self.manga and job["options"].get("catalog", {}).get("manga_id") == self.manga.id
                            and job.get("catalog_status") not in {None, "cancelled", "missing"}}
            preferred = self.preferences["preferred_language"]
            grouped = {}
            for chapter in chapters:
                if not selectable(chapter, self.preferences["keep_german"]):
                    continue
                if mode == "missing" and (chapter.id in known or (chapter.number and chapter.number in known_labels)):
                    continue
                key = (chapter.volume, chapter.number) if chapter.number else chapter.id
                grouped.setdefault(key, []).append(chapter)
            best = [min(variants, key=lambda chapter: (
                0 if chapter.language == "de" else 1 if chapter.language == preferred else
                2 if chapter.language == "en" else 3, -chapter.pages
            )) for variants in grouped.values()]
            self.chapter_tree.selection_set([chapter.id for chapter in best])
            self.status.set(f"{len(best)} Kapitel ausgewählt")
        except ValueError as error:
            self._error(str(error))

    def _enqueue_online(self, download_only=False, *, fresh=False):
        selection = set(self.chapter_tree.selection())
        if not selection or not self.manga:
            self.status.set("Wähle zuerst ein Kapitel aus.")
            return
        if fresh and not messagebox.askyesno(
            "Kapitel neu verarbeiten",
            "Ausgewählte Kapitel neu herunterladen und bis zum PDF verarbeiten? "
            "Texterkennung und Übersetzung starten ohne alte Ergebnisse. "
            "Vorhandene Dateien bleiben erhalten.",
            parent=self.root,
        ):
            return
        try:
            chapters = [chapter for chapter in self.chapters if chapter.id in selection]
            ids, skipped = self.service.add_online(self.manga, chapters, self.remote_sfx.get(),
                                                   download_only=download_only, fresh=fresh)
            completed = {job["options"].get("remote", {}).get("chapter") for job in self.jobs.values()
                         if job["status"] in FINISHED}
            repeat = [chapter for chapter in chapters if chapter.id in completed]
            if not fresh and not download_only and not ids and repeat and messagebox.askyesno(
                "Kapitel erneut übersetzen",
                "Für diese Auswahl gibt es bereits fertige PDFs. Erneut mit den aktuellen Einstellungen verarbeiten? "
                "Die vorhandenen PDFs bleiben erhalten.", parent=self.root,
            ):
                ids, skipped = self.service.add_online(self.manga, repeat, self.remote_sfx.get(), retranslate=True)
            skipped_text = f" · {len(skipped)} übersprungen" if skipped else ""
            if fresh and skipped:
                skipped_text += " (bereits aktiv oder nicht verfügbar)"
            self.status.set(f"{len(ids)} Kapitel eingereiht{skipped_text}")
            if ids:
                self._start_staged(ids)
                self.show("Warteschlange")
        except (OSError, ValueError, sqlite3.Error) as error:
            self._error(str(error))

    def _import_tab(self):
        frame = self._tab("Dateiimport", "Lokales Kapitel importieren", "Wähle ein CBZ, ZIP, PDF, Bild oder einen Seitenordner.")
        self.import_path = tk.StringVar()
        self.import_title = tk.StringVar()
        self.import_number = tk.StringVar()
        self.import_chapter_title = tk.StringVar()
        self.import_source = tk.StringVar(value="Automatisch")
        self.import_ltr = tk.BooleanVar()
        self.local_sfx = tk.BooleanVar()

        source = section_card(frame, "01 · Quelle", "Importiere eine lokale Datei oder einen Ordner mit Seitenbildern.")
        field = ttk.Frame(source, style="Panel.TFrame")
        field.pack(fill="x")
        ttk.Entry(field, textvariable=self.import_path, width=16).pack(
            side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(field, text="Datei wählen", command=lambda: self._browse_import(False)).pack(
            side="left", padx=(0, 6))
        ttk.Button(field, text="Ordner wählen", command=lambda: self._browse_import(True)).pack(side="left")
        chapter = section_card(frame, "02 · Kapitel", "Titel und Kapitelnummer können beim Import angepasst werden.")
        SelectableLabel(chapter, text="Manga-Titel", style="Panel.TLabel").pack(anchor="w", pady=(0, 4))
        title_line = ttk.Frame(chapter, style="Panel.TFrame")
        title_line.pack(fill="x", pady=(0, 9))
        ttk.Entry(title_line, textvariable=self.import_title, width=18).pack(side="left", fill="x", expand=True)
        ttk.Button(title_line, text="Manga-Kontext", command=self._local_context).pack(side="left", padx=(8, 0))
        SelectableLabel(chapter, text="Kapitelnummer und Kapiteltitel", style="Panel.TLabel").pack(anchor="w", pady=(0, 4))
        chapter_line = ttk.Frame(chapter, style="Panel.TFrame")
        chapter_line.pack(fill="x")
        ttk.Entry(chapter_line, textvariable=self.import_number, width=8).pack(side="left")
        ttk.Entry(chapter_line, textvariable=self.import_chapter_title, width=18).pack(
            side="left", fill="x", expand=True, padx=(8, 0))

        processing = section_card(frame, "03 · Verarbeitung", "Vorschau prüft die Texterkennung, ohne ein Kapitel zu starten.")
        SelectableLabel(processing, text="Ausgangssprache", style="Panel.TLabel").pack(anchor="w", pady=(0, 4))
        Choice(processing, variable=self.import_source, values=SOURCES.values()).pack(anchor="w", pady=(0, 4))
        ttk.Checkbutton(processing, text="Dialoge von links nach rechts lesen", variable=self.import_ltr,
                        style="Switch.TCheckbutton").pack(anchor="w")
        ttk.Checkbutton(processing, text="Soundeffekte übersetzen", variable=self.local_sfx,
                        style="Switch.TCheckbutton").pack(anchor="w")
        preview_actions = ttk.Frame(processing, style="Panel.TFrame")
        preview_actions.pack(fill="x", pady=(8, 0))
        ttk.Button(preview_actions, text="Importieren und verarbeiten", style="Accent.TButton",
                   command=self._enqueue_import).pack(side="left", padx=(0, 7))
        self.ocr_preview_button = ttk.Button(preview_actions, text="Texterkennung prüfen",
                                             command=self._preview_ocr)
        self.ocr_preview_button.pack(side="left")
        self.ocr_preview_progress = ttk.Progressbar(preview_actions, mode="indeterminate", length=70)
        self.ocr_preview_busy = False

    def _set_ocr_preview_busy(self, busy):
        self.ocr_preview_busy = busy
        if busy:
            self.ocr_preview_button.configure(state="disabled", text="Texterkennung läuft …")
            self.ocr_preview_progress.pack(side="left", padx=(10, 0))
            self.ocr_preview_progress.start(12)
        else:
            self.ocr_preview_progress.stop()
            self.ocr_preview_progress.pack_forget()
            self.ocr_preview_button.configure(state="normal", text="Texterkennung prüfen")

    def _preview_ocr(self):
        if self.ocr_preview_busy or getattr(self, "model_removal_busy", False):
            return
        chosen = self.import_path.get().strip()
        if not chosen:
            chosen = filedialog.askopenfilename(parent=self.root, title="Originalseite oder Kapitel wählen",
                                                filetypes=[("Manga-Dateien", "*.png *.jpg *.jpeg *.webp *.gif *.bmp *.tiff *.tif *.cbz *.zip *.pdf"),
                                                           ("Alle Dateien", "*")])
        if not chosen:
            return
        path = Path(chosen)
        number = 1
        if path.is_dir() or path.suffix.casefold() not in formats.IMAGE_TYPES:
            number = simpledialog.askinteger("Texterkennung prüfen", "Welche Seite? (ab 1)",
                                             initialvalue=1, minvalue=1, parent=self.root)
            if number is None:
                return
        source = next(code for code, label in SOURCES.items() if label == self.import_source.get())
        options = self.service.settings()
        use_detector = options.get("comic_detector", False)
        use_koharu = options.get("koharu_detector", False)
        rtl = not self.import_ltr.get()
        self._set_ocr_preview_busy(True)
        self.status.set("Prüfe Texterkennung lokal …")

        def finished(result):
            self._set_ocr_preview_busy(False)
            self.status.set("OCR-Vorschau fertig.")
            ocr_preview.show(self.root, *result, assets=ASSETS, run_task=self._task)

        def failed(message):
            self._set_ocr_preview_busy(False)
            self._error(message)

        self._task(lambda: ocr_preview.analyze(path, number, source, ASSETS, use_detector,
                                               right_to_left=rtl,
                                               koharu_detector=use_koharu,
                                               exhaustive=options.get("ocr_exhaustive", False),
                                               use_gpu=options.get("ocr_use_gpu", True)), finished, failed)

    def _browse_import(self, directory):
        path = (filedialog.askdirectory(parent=self.root) if directory else
                filedialog.askopenfilename(parent=self.root, filetypes=[("Manga-Dateien", "*.cbz *.zip *.pdf *.png *.jpg *.jpeg *.webp *.gif"), ("Alle Dateien", "*")]))
        if path:
            self.import_path.set(path)
            if not self.import_title.get().strip():
                self.import_title.set(Path(path).parent.name or Path(path).stem)
            number, title = local_metadata(Path(path).stem)
            self.import_number.set(number)
            self.import_chapter_title.set(title)

    def _enqueue_import(self):
        path = self.import_path.get().strip()
        if not path:
            self.status.set("Wähle zuerst eine Datei oder einen Ordner.")
            return
        source = next(code for code, label in SOURCES.items() if label == self.import_source.get())
        try:
            identifier = self.service.add_local(path, self.import_title.get().strip() or Path(path).stem,
                                                source, self.local_sfx.get(), self.import_number.get(),
                                                self.import_chapter_title.get() or None,
                                                right_to_left=not self.import_ltr.get())
            self._start_staged([identifier])
            self.status.set(f"Auftrag {identifier} eingereiht.")
            self.show("Warteschlange")
        except (OSError, ValueError, sqlite3.Error) as error:
            self._error(str(error))

    def _edit_profile(self, jobs):
        if key := _selection_profile(jobs):
            title = (jobs[0]["options"].get("catalog") or {}).get("manga") or key
            ProfileDialog(self, key, title)

    def _library_tab(self):
        frame = self._tab("Bibliothek", "Bibliothek", "Heruntergeladene Bilder und exportierte PDFs verwalten.")
        library = section_card(frame, "Gespeicherte Kapitel", "Kapitel per Klick, Strg, Shift oder Auswahlrahmen markieren.",
                               expand=True)
        wrapped, self.library_tree = _tree(library, (("series", "Serie"),
                                                       ("chapter", "Kapitel"),
                                                       ("title", "Titel"),
                                                       ("files", "Dateien"),
                                                       ("cloud", "Online"),
                                                       ("status", "Status"),
                                                       ("started", "Letzter Start"),
                                                       ("src", "Quelle")), select="extended", action_menu=True)
        self._library_order = TableOrder(self.library_tree)
        _local_table_scroll(wrapped, self.library_tree)
        wrapped.pack(fill="both", expand=True)
        self.library_entries = {}
        self.library_cloud_status = {}
        self.library_uploading = frozenset()
        self.library_pending = None
        self.library_loading = False
        self.library_busy = False
        self.library_deleting = False
        self.library_checked = 0
        self.library_media_revision = 0
        self.library_inventory_hint = tk.StringVar(value="Dateien werden gesucht …")
        SelectableLabel(library, textvariable=self.library_inventory_hint, style="PanelMuted.TLabel",
                        fixed_lines=1).pack(fill="x", pady=(6, 0))

        self.library_tree.bind("<<TreeviewSelect>>", lambda _: self._library_selection_changed())
        self.library_tree.bind("<Delete>", self._delete_library_selection)
        self._library_gesture = QueueSelection(self.library_tree, self._open_library_default, self._show_library_context,
                                               self._clear_library_selection, settled=self._library_selection_settled)
        self.library_tree.bind("<Escape>", self._library_escape)
        self.root.bind("<ButtonPress-1>", self._library_background_click, add="+")

        actions = section_card(frame, "Dateien und Kapitel")
        primary = ttk.Frame(actions, style="Panel.TFrame")
        primary.pack(fill="x", pady=(1, 5))
        self.library_open_button = ttk.Button(primary, text="Öffnen", style="Accent.TButton",
                                             command=self._open_library_default)
        self.library_open_button.pack(side="left")
        self.library_folder_button = ttk.Button(primary, text="Ordner öffnen",
                                               command=lambda: self._open_library("folder"))
        self.library_folder_button.pack(side="left", padx=6)
        self.library_delete_button = ttk.Button(primary, text="Dateien löschen …", style="Danger.TButton",
                                               command=self._delete_library_selection)
        self.library_delete_button.pack(side="left")
        self.library_profile_button = ttk.Button(primary, text="Manga-Kontext",
                                                 command=lambda: self._edit_profile(self._selected_library_jobs()))
        self.library_profile_button.pack(side="left", padx=6)
        sources = ttk.Frame(actions, style="Panel.TFrame")
        sources.pack(fill="x", pady=(4, 5))
        self.library_original_button = ttk.Button(sources, text="Original öffnen",
                                                 command=lambda: self._open_library("original"))
        self.library_original_button.pack(side="left", padx=(0, 6))
        self.library_rendered_button = ttk.Button(sources, text="Gerenderte Bilder",
                                                 command=lambda: self._open_library("rendered"))
        self.library_rendered_button.pack(side="left", padx=(0, 6))
        self.library_compare_button = ttk.Button(sources, text="Seitenvergleich",
                                                command=lambda: self._open_compare(self.library_tree))
        self.library_compare_button.pack(side="left")
        replay = ttk.Frame(actions, style="Panel.TFrame")
        replay.pack(fill="x", pady=(4, 0))
        self.library_replay_button = ttk.Button(replay, text="Ab Schritt neu starten",
                                               command=lambda: self._open_replay(self.library_tree))
        self.library_replay_button.pack(side="left", padx=(0, 6))
        self.library_text_button = ttk.Button(replay, text="Textstatus ansehen",
                                             command=lambda: self._view_stage_text(self.library_tree))
        self.library_text_button.pack(side="left", padx=(0, 6))
        self.library_report_button = ttk.Button(replay, text="Bericht öffnen",
                                               command=lambda: self._open_library("report.json"))
        self.library_report_button.pack(side="left")
        online = ttk.Frame(actions, style="Panel.TFrame")
        online.pack(fill="x", pady=(8, 0))
        self.library_upload_button = ttk.Button(online, text="Online hochladen …",
                                                command=self._upload_library_selection)
        self.library_upload_button.pack(side="left", padx=(0, 6))
        self.library_cloud_hint = tk.StringVar()
        SelectableLabel(online, textvariable=self.library_cloud_hint, style="PanelMuted.TLabel",
                        wraplength=325).pack(side="left", fill="x", expand=True)
        self._library_selection_changed()

    def _refresh_library(self, *, force=False):
        if self.library_deleting or self.library_loading or (not force and monotonic() - self.library_checked < 2):
            return
        self.library_loading = True
        self.library_checked = monotonic()
        version = self.library_media_revision

        def finish(jobs):
            self.library_loading = False
            if version != self.library_media_revision:
                if self.current_tab == "Bibliothek":
                    self._refresh_library(force=True)
                return
            if self._library_gesture.dragging:
                self.library_pending = jobs
            else:
                self._apply_library_inventory(*jobs)

        def failed(message):
            self.library_loading = False
            self.library_inventory_hint.set(f"Bibliothek konnte nicht gelesen werden: {message}")

        job_snapshot = tuple(self.jobs.values())

        def inventory_and_cloud():
            inventory = self.service.library_inventory()
            try:
                status = self.service.cloud_statuses(job_snapshot)
            except (OSError, ValueError, RuntimeError, sqlite3.Error):
                # Status is advisory; it must not hide otherwise usable local files.
                status = {}
            return inventory, status

        self._task(inventory_and_cloud, finish, failed)

    def _apply_library_inventory(self, inventory, cloud_status=None):
        self.library_pending = None
        if cloud_status is not None:
            self.library_cloud_status = cloud_status
        self.library_entries = {
            identifier: dict(job, library_media=media)
            for identifier, media in inventory.items()
            if media.has_files and (job := self.jobs.get(identifier)) and media.token == job["token"]
        }
        rows = []
        for identifier, job in self.library_entries.items():
            media = job["library_media"]
            kinds = [name for item, name in ((media.pdf, "PDF"), (media.originals, "Originalbilder"),
                                            (media.rendered, "Gerenderte Bilder")) if item]
            title, series, chapter, state, started = _queue_row(job)
            provider = (job["options"].get("catalog") or {}).get("provider")
            online = ("Wird hochgeladen …" if identifier in self.library_uploading
                      else self.library_cloud_status.get(identifier, "—"))
            rows.append((str(identifier), (series, chapter, title, " + ".join(kinds), online, state, started,
                                           "MangaDex" if provider == "mangadex" else "Lokal")))
        _set_rows(self.library_tree, rows)
        self._library_order.apply(rows, self.library_entries)
        self.library_inventory_hint.set(f"{len(rows)} Kapitel mit lokalen Dateien." if rows else
                                        "Keine heruntergeladenen Bilder oder PDFs vorhanden.")
        self._library_selection_changed()

    def _selected_library_jobs(self):
        return [job for identifier in self.library_tree.selection()
                if (job := self.library_entries.get(int(identifier))) and
                self.jobs.get(job["id"], {}).get("token") == job["token"]]

    def _library_selection_changed(self):
        self._queue_selection_summary()
        if self._library_gesture.dragging:
            return
        jobs = self._selected_library_jobs()
        one = jobs[0] if len(jobs) == 1 else None
        media = one["library_media"] if one else None
        originals = media and (media.originals or media.local_source)
        can_upload = self._library_upload_candidates(jobs)
        if self.library_uploading:
            self.library_cloud_hint.set(f"{len(self.library_uploading)} PDF(s) werden hochgeladen …")
        elif not self.cloud_preferences["configured"]:
            self.library_cloud_hint.set("Cloud unter Einstellungen einrichten.")
        else:
            n = len(can_upload)
            self.library_cloud_hint.set(f"{n} fertige PDF(s) ausgewählt." if n else "Fertige PDFs auswählen.")
        for button, enabled in ((self.library_open_button, media), (self.library_folder_button, media),
                                (self.library_profile_button, _selection_profile(jobs)),
                                (self.library_upload_button, can_upload and not self.library_uploading
                                 and not self.library_busy and self.cloud_preferences["configured"]),
                                (self.library_delete_button, jobs and not self.library_busy
                                 and not self.library_uploading.intersection(job["id"] for job in jobs)),
                                (self.library_original_button, originals),
                                (self.library_rendered_button, media and media.rendered),
                                (self.library_compare_button, originals),
                                (self.library_replay_button, originals),
                                (self.library_text_button, one),
                                (self.library_report_button, media and media.pdf)):
            self._queue_control(button, state="normal" if enabled else "disabled")

    def _library_selection_settled(self):
        if self.library_pending is not None:
            self._apply_library_inventory(*self.library_pending)
        else:
            self._library_selection_changed()

    def _clear_library_selection(self):
        if selection := self.library_tree.selection():
            self.library_tree.selection_remove(*selection)
        self._library_selection_changed()

    def _library_escape(self, _event):
        self._library_gesture.cancel()
        self._clear_library_selection()
        self._library_selection_settled()
        return "break"

    def _library_background_click(self, event):
        if self.current_tab == "Bibliothek" and isinstance(
                event.widget, (ttk.Frame, ttk.Separator, ttk.Label, tk.Frame, tk.Canvas)):
            self._clear_library_selection()

    def _show_library_context(self, x, y):
        scope = self.library_tree.selection()
        jobs = self._selected_library_jobs()
        menu = popup_menu(self.library_tree)

        def scoped(command):
            return lambda: command() if self.library_tree.selection() == scope else None

        menu.add_command(label="Kapitel öffnen", state="normal" if len(jobs) == 1 else "disabled",
                         command=scoped(self._open_library_default))
        menu.add_command(label="Ordner öffnen", state="normal" if len(jobs) == 1 else "disabled",
                         command=scoped(lambda: self._open_library("folder")))
        menu.add_command(label="Markierte Zeilen kopieren", state="normal" if jobs else "disabled",
                         command=scoped(lambda: self.library_tree.event_generate("<<Copy>>")))
        menu.add_command(label="Manga-Kontext", state="normal" if _selection_profile(jobs) else "disabled",
                         command=scoped(lambda: self._edit_profile(jobs)))
        menu.add_command(label="Online hochladen …", state=str(self.library_upload_button.cget("state")),
                         command=scoped(self._upload_library_selection))
        menu.add_separator()
        menu.add_command(label="Dateien vom Datenträger löschen …", accelerator="Entf",
                         state=str(self.library_delete_button.cget("state")),
                         command=scoped(self._delete_library_selection))
        post_popup(menu, x, y)

    @staticmethod
    def _library_upload_candidates(jobs):
        return [job for job in jobs if job["library_media"].pdf and job["status"] in FINISHED
                and job["options"].get("replay_origin") is None]

    def _upload_library_selection(self):
        if self.current_tab != "Bibliothek" or self.library_uploading or self.library_busy:
            return
        jobs = self._selected_library_jobs()
        candidates = self._library_upload_candidates(jobs)
        if not candidates or not self.cloud_preferences["configured"]:
            return
        count = len(candidates)
        selected = tuple((job["id"], job["token"]) for job in candidates)
        title = "1 fertige PDF" if count == 1 else f"{count} fertige PDFs"
        excluded = len(jobs) - count
        notice = f"\n\n{excluded} ausgewählte Kapitel ohne fertige PDF bleiben unverändert." if excluded else ""
        if not messagebox.askyesno("Online hochladen",
                                   f"{title} in deinen privaten Backblaze-Speicher hochladen? "
                                   "Titel und Kapitelnummer werden im privaten Supabase-Katalog gespeichert. "
                                   "Die lokalen Dateien bleiben erhalten." + notice, parent=self.root):
            return
        latest = tuple((job["id"], job["token"]) for job in
                       self._library_upload_candidates(self._selected_library_jobs()))
        if (latest != selected or self.current_tab != "Bibliothek" or self.library_busy
                or self.library_uploading or self.cloud_setup_busy):
            self.status.set("Auswahl wurde geändert. Starte den Upload erneut.")
            return
        identifiers = tuple(identifier for identifier, _ in selected)
        names = {job["id"]: _queue_title(job) for job in candidates}
        self.library_uploading = frozenset(identifiers)
        self._apply_library_inventory({identifier: job["library_media"]
                                       for identifier, job in self.library_entries.items()})

        def reset():
            self.library_uploading = frozenset()
            self.library_media_revision += 1
            self.library_pending = None
            self._apply_library_inventory({identifier: job["library_media"]
                                           for identifier, job in self.library_entries.items()})
            if self.current_tab == "Bibliothek":
                self._refresh_library(force=True)

        def finish(result):
            uploaded, already, failed = result
            reset()
            self.status.set(f"Online: {uploaded} hochgeladen, {already} bereits vorhanden, {len(failed)} fehlgeschlagen.")
            if failed:
                show_message(self.root, "Upload nicht vollständig",
                             "\n".join(f"{names.get(identifier, identifier)}: {message}" for identifier, message in failed))

        def failure(message):
            reset()
            self._error(f"Upload fehlgeschlagen: {message}")

        self._task(lambda: self.service.upload_cloud(identifiers), finish, failure)

    def _open_library_default(self):
        self._open_library(None)

    def _open_library(self, item):
        jobs = self._selected_library_jobs()
        if len(jobs) != 1:
            self.status.set("Wähle genau ein Kapitel aus.")
            return
        job = jobs[0]
        media = job["library_media"]
        if item is None:
            location = media.pdf or media.originals or media.rendered
        elif item == "folder":
            location = media.pdf.parent if media.pdf else media.originals or media.rendered
        elif item == "original":
            location = media.originals or media.local_source
        elif item == "rendered":
            location = media.rendered
        else:
            location = Path(job["output"]) / item
        if location:
            self._open(location)
        else:
            self.status.set("Für dieses Kapitel sind keine passenden Dateien vorhanden.")
            self._refresh_library(force=True)

    def _delete_library_selection(self, event=None):
        if self.current_tab != "Bibliothek" or self.library_busy or (
                event is not None and event.widget is not self.library_tree):
            return "break"
        jobs = self._selected_library_jobs()
        if not jobs:
            return "break"
        if self.library_uploading.intersection(job["id"] for job in jobs):
            self.status.set("Warte, bis der Upload der ausgewählten Dateien beendet ist.")
            return "break"
        scope = self.library_tree.selection()
        identifiers = tuple(job["id"] for job in jobs)
        tokens = {job["id"]: job["token"] for job in jobs}
        names = {job["id"]: _queue_title(job) for job in jobs}
        self.library_busy = True
        self._library_selection_changed()
        self.status.set("Prüfe, welche Dateien gelöscht werden können …")

        def unlock():
            self.library_busy = self.library_deleting = False
            self._library_selection_changed()

        def failure(message):
            unlock()
            self.status.set(f"Dateien konnten nicht gelöscht werden: {message}")
            if self.current_tab == "Bibliothek":
                self._refresh_library(force=True)

        already_noted = set()

        def planned(plan):
            if self.current_tab != "Bibliothek" or self.library_tree.selection() != scope:
                unlock()
                self.status.set("Auswahl geändert. Es wurde nichts gelöscht.")
                return
            notes = self._library_delete_details(plan.skipped, names)
            already_noted.update(plan.skipped)
            if not plan.files:
                unlock()
                self.status.set("Keine löschbaren Dateien in der Auswahl.")
                if notes:
                    show_message(self.root, "Keine Dateien gelöscht", notes)
                return
            impacted = tuple(dict.fromkeys(item.job_id for item in plan.files))
            label = "\n".join(f"• {names[identifier]}" for identifier in impacted[:6])
            if len(impacted) > 6:
                label += f"\n• und {len(impacted) - 6} weitere Kapitel"
            pdfs = sum(item.kind == "pdf" for item in plan.files)
            images = len(plan.files) - pdfs
            kinds = [f"{number} {singular if number == 1 else plural}"
                     for number, singular, plural in ((pdfs, "PDF-Datei", "PDF-Dateien"),
                                                       (images, "Bilddatei", "Bilddateien")) if number]
            details = " und ".join(kinds)
            prompt = (f"{details} dauerhaft vom Datenträger löschen? "
                      "Das lässt sich nicht rückgängig machen. Lokale Importquellen bleiben unangetastet."
                      + (" App-eigene Begleitdateien und danach leere Kapitelordner werden mit entfernt."
                         if plan.folders else "")
                      + f"\n\nBetroffene Kapitel ({len(impacted)}):\n" + label)
            if notes:
                prompt += "\n\nNicht enthalten:\n" + notes
            if not messagebox.askyesno("Dateien dauerhaft löschen?", prompt, parent=self.root, default="no"):
                unlock()
                self.status.set("Abgebrochen. Es wurde nichts gelöscht.")
                return
            self.status.set("Lösche die bestätigten Dateien …")
            self.library_deleting = True
            self._task(lambda: self.service.delete_library_files(plan), finished, failure)

        def finished(result):
            unlock()
            self.library_media_revision += 1
            self.library_pending = None
            if self.current_tab == "Bibliothek":
                self._refresh_library(force=True)
            count = len(result.deleted)
            remaining = tuple(result.failed) + tuple(issue for issue in result.skipped if issue not in already_noted)
            folders = len(result.folders)
            summary = f"{count} {'Datei' if count == 1 else 'Dateien'}"
            if folders:
                summary += f" und {folders} Ordner"
            self.status.set((summary + " gelöscht." if count else "Es wurde keine Datei gelöscht.")
                            + (" Nicht alles konnte gelöscht werden." if remaining and count else ""))
            if remaining:
                show_message(self.root, "Ergebnis der Dateilöschung", self._library_delete_details(remaining, names))

        self._task(lambda: self.service.plan_library_deletion(identifiers, expected_tokens=tokens), planned, failure)
        return "break"

    @staticmethod
    def _library_delete_details(issues, names):
        lines = list(dict.fromkeys(
            ": ".join(part for part in (names.get(issue.job_id), issue.path.name if issue.path else None,
                                       issue.reason) if part)
            for issue in issues))
        return "\n".join(lines[:6] + ([f"Weitere Hinweise: {len(lines) - 6}"] if len(lines) > 6 else []))

    def _open(self, location):
        try:
            if not location.exists():
                raise ValueError(f"Datei oder Ordner fehlt: {location}")
            if os.name == "nt":
                os.startfile(location)
            else:
                subprocess.Popen(["xdg-open", str(location)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, ValueError) as error:
            self._error(str(error))

    def _queue_tab(self):
        frame = self._tab("Warteschlange", None)
        self._queue_selection_seen = ()
        self._queue_selection_revision = 0
        self._queue_follow_replay = None
        self._queue_artwork = {}
        self._queue_art_busy = False
        self._queue_art_try = {}
        self._queue_art_default = ImageTk.PhotoImage(thumbnail_placeholder(), master=self.root)
        self._queue_page_job = None
        self._queue_preview = None
        self._queue_refresh_deferred = False
        self.queue_columns = ttk.Frame(frame)
        self.queue_columns.pack(fill="both", expand=True)
        self.queue_list = ttk.Frame(self.queue_columns)
        self.queue_card = ttk.Frame(self.queue_columns, style="Card.TFrame", padding=(18, 16))
        self.queue_divider = tk.Frame(self.queue_columns, background=EDGE, width=1)
        self._queue_wide = None

        SelectableLabel(self.queue_list, text="Warteschlange", style="Title.TLabel").pack(anchor="w")
        self.queue_global = ttk.Button(self.queue_list, text="Warteschlange starten", style="Accent.TButton",
                                       command=self._activate_queue_global)
        self.queue_global.pack(anchor="w", pady=(8, 0))
        toolbar = ttk.Frame(self.queue_list)
        toolbar.pack(fill="x", pady=(12, 14))
        self.queue_filter = tk.StringVar(value="Alle Aufträge")
        filters = Choice(toolbar, variable=self.queue_filter,
                         values=("Alle Aufträge", "Offene Aufträge", "Pausiert", "Fehlgeschlagen", "Fertig"),
                         on_select=self._queue_filter_changed)
        filters.pack(side="left")
        ttk.Button(toolbar, text="+  Neuer Auftrag", style="Accent.TButton",
                   command=lambda: self.show("Dateiimport")).pack(side="left", padx=(9, 0))
        ttk.Separator(self.queue_list).pack(fill="x", pady=(0, 4))
        px = self.root._manga_theme.px
        columns = (
            ("title", "Titel"),
            ("series", "Serie"),
            ("chapter", "Kapitel"),
            ("status", "Status"),
            ("started", "Letzter Start"),
        )
        self.queue_table, self.queue_tree = _tree(self.queue_list, columns, select="extended", action_menu=True)
        self.queue_tree.configure(show="tree headings", height=5, style="Queue.Treeview")
        self.queue_tree.tag_configure("running", background="#213b32", foreground=GREEN)
        self.queue_tree.heading("#0", text="Bild", anchor="w")
        self.queue_tree.column("#0", width=px(91), minwidth=px(70), stretch=False)
        self.queue_tree.column_widths.image_column = (self._queue_art_default.width() + px(15), "#0")
        self._queue_order = TableOrder(self.queue_tree, on_change=self._queue_refresh_thumbnails)
        # Scroll widened columns inside the table instead of letting their requested
        # widths widen the whole Scrollable page and shove the preview aside.
        self.queue_table.configure(width=1)
        self.queue_table.grid_propagate(False)
        self.queue_table.pack(fill="both", expand=True)
        self.queue_tree.bind("<Shift-MouseWheel>", self._queue_scroll_columns)
        self.queue_tree.bind("<Shift-Button-4>", self._queue_scroll_columns)
        self.queue_tree.bind("<Shift-Button-5>", self._queue_scroll_columns)
        self.queue_tree.bind("<<TreeviewSelect>>", self._queue_selection_changed)
        self.queue_tree.bind("<Escape>", self._queue_escape)
        self.queue_tree.bind("<Delete>", self._remove_selected_queue_jobs)
        self.queue_tree.bind("<Configure>", lambda _: self.root.after_idle(self._queue_refresh_thumbnails), add="+")
        self._queue_gesture = QueueSelection(self.queue_tree, self._open_compare,
                                             self._show_queue_context, self._clear_queue_selection,
                                             preview=self._queue_show_job, settled=self._queue_drag_settled)
        for key in ("Up", "Down", "Home", "End", "Prior", "Next"):
            self.queue_tree.bind(f"<KeyRelease-{key}>", self._queue_keyboard_preview, add="+")
        self.root.bind("<ButtonPress-1>", self._queue_background_click, add="+")
        self.queue_list_empty = tk.StringVar(value="")
        SelectableLabel(self.queue_list, textvariable=self.queue_list_empty,
                        style="Muted.TLabel").pack(anchor="w", pady=(6, 0))

        batch = ttk.Frame(self.queue_list)
        batch.pack(fill="x", pady=(8, 0))
        self.queue_primary = ttk.Button(batch, command=self._activate_queue_primary)
        self.queue_primary.pack(side="left", fill="x", expand=True)
        self.queue_details = ttk.Button(batch, text="Weitere Aktionen  ▾", command=self._open_queue_actions)
        self.queue_details.pack(side="left", padx=(8, 0))

        self.queue_title = tk.StringVar(value="Keine Auftragsvorschau")
        self.queue_detail = tk.StringVar(value="")
        self.queue_scope = tk.StringVar(value="")
        self.queue_gpu = tk.StringVar(value="")
        self.queue_count = tk.StringVar(value="")
        SelectableLabel(self.queue_card, textvariable=self.queue_title, style="Panel.TLabel",
                        font=(UI_FONT, 20, "bold"), fixed_lines=2).pack(fill="x")
        metadata = ttk.Frame(self.queue_card, style="Panel.TFrame")
        metadata.pack(fill="x", pady=(7, 0))
        SelectableLabel(metadata, textvariable=self.queue_detail, style="Panel.TLabel",
                        fixed_lines=2).pack(side="left", fill="x", expand=True)
        self.queue_gpu_label = SelectableLabel(metadata, textvariable=self.queue_gpu, style="Gpu.TLabel",
                                               fixed_lines=1, columns=13)
        self.queue_gpu_label.pack(side="right", padx=(7, 0))
        SelectableLabel(self.queue_card, textvariable=self.queue_scope,
                        style="PanelMuted.TLabel", fixed_lines=1).pack(fill="x", pady=(5, 0))
        ttk.Separator(self.queue_card).pack(fill="x", pady=(12, 8))
        self.queue_rail = StageRail(self.queue_card)
        self.queue_rail.pack(fill="x")
        self.queue_progress = ttk.Frame(self.queue_card, style="Panel.TFrame", height=24)
        self.queue_progress.pack(fill="x", pady=(4, 0))
        self.queue_progress.pack_propagate(False)
        self.bar = ttk.Progressbar(self.queue_progress, mode="determinate", maximum=100)
        self.queue_progress_label = SelectableLabel(self.queue_progress, textvariable=self.queue_count,
                                                   style="PanelMuted.TLabel", fixed_lines=1, columns=18)
        self.queue_actions = ttk.Frame(self.queue_card, style="Panel.TFrame")
        self.queue_actions.pack(fill="x", pady=(12, 0))
        self.queue_compare = ttk.Button(self.queue_actions, text="Seiten prüfen",
                                        command=self._queue_open_preview_compare)
        self.queue_compare.pack(side="left", fill="x", expand=True)
        self.queue_profile = ttk.Button(self.queue_actions, text="Manga-Kontext",
                                        command=lambda: self._edit_profile(self._selected_queue_jobs()))
        self.queue_profile.pack(side="left", padx=(6, 0))
        ttk.Separator(self.queue_card).pack(fill="x", pady=(13, 9))
        self.queue_replay = ttk.Frame(self.queue_card, style="Panel.TFrame")
        self.queue_replay.pack(fill="x")
        self._replay_submission = False
        self.queue_pages = tk.StringVar()
        self.queue_replay_step = tk.StringVar()
        SelectableLabel(self.queue_replay, text="Seiten", style="Panel.TLabel").pack(side="left", padx=(0, 7))
        self.queue_pages_entry = ttk.Entry(self.queue_replay, textvariable=self.queue_pages, width=8)
        self.queue_pages_entry.pack(side="left")
        self.queue_replay_choice = Choice(self.queue_replay, variable=self.queue_replay_step, placeholder="Schritt")
        self.queue_replay_choice.pack(side="left", padx=8)
        self.queue_replay_button = ttk.Button(self.queue_replay, text="Wiederholen",
                                               command=self._queue_open_preview_replay)
        self.queue_replay_button.pack(side="left")
        self.queue_pages_entry.bind("<Return>", lambda _: self.queue_replay_button.invoke())
        SelectableLabel(self.queue_card, text="z. B. 7-9 oder 8-. Leer: alle Seiten.",
                        style="PanelMuted.TLabel").pack(anchor="w", pady=(5, 0))
        canvas = self.tabs["Warteschlange"].canvas
        canvas.bind("<Configure>", self._layout_queue, add="+")
        self._layout_queue()

    def _layout_queue(self, _event=None):
        canvas = self.tabs["Warteschlange"].canvas
        # Desktop and compact stacked layouts use the same persistent controls.
        wide = canvas.winfo_width() >= self.root._manga_theme.px(770)
        if wide == self._queue_wide:
            return
        self._queue_wide = wide
        for widget in (self.queue_list, self.queue_card, self.queue_divider):
            widget.grid_forget()
        for index in range(3):
            self.queue_columns.columnconfigure(index, weight=0, minsize=0, uniform="")
        self.queue_columns.columnconfigure(0, weight=1, uniform="queue-panes" if wide else "")
        self.queue_columns.rowconfigure(0, weight=int(wide))
        self.queue_columns.rowconfigure(1, weight=int(not wide))
        self.queue_list.grid(row=0, column=0, sticky="nsew", padx=(0, 16 if wide else 0))
        if wide:
            self.queue_columns.columnconfigure(2, weight=1, uniform="queue-panes")
            self.queue_divider.grid(row=0, column=1, sticky="ns")
            self.queue_card.grid(row=0, column=2, sticky="nsew", padx=(14, 0))
            rows = 5
        else:
            self.queue_card.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
            rows = 3
        self.queue_tree.configure(height=rows)
        row_height = int(ttk.Style(self.root).lookup("Queue.Treeview", "rowheight"))
        self.queue_table.configure(height=rows * row_height + self.root._manga_theme.px(48))

    def _queue_scroll_columns(self, event):
        if event.num == 4 or event.delta > 0:
            self.queue_tree.xview_scroll(-2, "units")
        elif event.num == 5 or event.delta < 0:
            self.queue_tree.xview_scroll(2, "units")
        return "break"

    def _queue_filter_changed(self, _event=None):
        self._queue_selection_revision += 1
        self._queue_follow_replay = None
        self._refresh_queue_rows()
        self._queue_detail()

    def _build_queue_menu(self, *, anchor=None):
        # Build a fresh, final snapshot before Windows displays it. No entry
        # labels, styles or states are modified while native paint is running.
        scope = self.queue_tree.selection()
        selected = self._selected_queue_jobs()
        available = self._visible_queue_jobs()
        statuses = {job["status"] for job in selected or available}
        one = selected[0] if len(selected) == 1 else None
        schedulable = [job for job in selected if job["status"] in {"waiting", "queued", "paused", "failed"}]
        menu = popup_menu(self.queue_details)

        def guarded(action):
            def run():
                if self.queue_tree.selection() == scope:
                    action()
                else:
                    self.status.set("Die Auswahl hat sich geändert. Öffne das Menü erneut.")
            return run

        def add(label, action, enabled=True, *, target=menu, accelerator=""):
            target.add_command(label=label, command=guarded(action), accelerator=accelerator,
                               state="normal" if enabled else "disabled")

        label, action = _queue_primary_action(selected)
        actionable = action in {"next", "start"}
        add(label if actionable else "Weiter: Nächster Schritt", self._activate_queue_primary, actionable and selected)
        add("Seiten nebeneinander prüfen", self._open_compare, one)
        add("Manga-Kontext", lambda: self._edit_profile(selected), _selection_profile(selected))
        add("Schritt wiederholen …", lambda: self._open_replay(
            pages_spec=self.queue_pages.get() if one and one["id"] == self._queue_preview else "",
            anchor=anchor), one)
        menu.add_separator()
        stages = popup_menu(menu)
        for step, title in STAGE_LABELS.items():
            add(title, lambda step=step: self._run_selected_stage(step),
                any(job["next_stage"] == step for job in schedulable), target=stages)
        menu.add_cascade(label="Einzelschritte", menu=stages, state="normal" if schedulable else "disabled")
        add("Nach Einstellungen weiter", lambda: self._run_selected_stage("continue"), schedulable)
        add("Alles bis zum PDF", lambda: self._run_selected_stage("full"), schedulable)
        menu.add_separator()
        add("Original öffnen", self._open_stage_original, one)
        add("OCR / Übersetzung ansehen", self._view_stage_text, one)
        add("Gerenderte Seiten", self._open_rendered, one)
        add("Fertiges PDF öffnen", self._open_queue_pdf,
            one and one["status"] in FINISHED and published_pdf(Path(one["output"])))
        add("Kapitelnamen kopieren", self._copy_queue_titles, selected)
        menu.add_command(label="Protokoll öffnen", command=lambda: self._open(self.service.log))
        menu.add_separator()
        if selected:
            add("Pausieren", lambda: self._change("pause"), statuses & QUEUE_PAUSABLE)
            add("Fortsetzen", lambda: self._change("resume"), statuses & QUEUE_RESUMABLE)
        add("Auswahl abbrechen" if selected else "Alle offenen Aufträge abbrechen …",
            lambda: self._change("cancel"), statuses & QUEUE_VISIBLE)
        add("Aus Warteschlange entfernen", self._remove_selected_queue_jobs, selected, accelerator="Entf")
        menu.add_command(label="Auswahl aufheben", command=self._clear_queue_selection,
                         state="normal" if selected else "disabled")
        return menu

    def _open_queue_actions(self):
        button = self.queue_details
        self._show_queue_context(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _show_queue_context(self, x, y):
        self._queue_selection_changed()
        post_popup(self._build_queue_menu(anchor=(x, y)), x, y)

    def _queue_background_click(self, event):
        # Leave focus/selection intact when using controls or copying a text field.
        if self.current_tab == "Warteschlange" and isinstance(
                event.widget, (ttk.Frame, ttk.Separator, ttk.Label, tk.Frame, tk.Canvas)):
            self._clear_queue_selection()

    def _queue_escape(self, _event):
        was_dragging = self._queue_gesture.dragging
        self._queue_gesture.cancel()
        self._clear_queue_selection()
        if was_dragging:
            self._queue_drag_settled()
        return "break"

    def _clear_queue_selection(self):
        self._queue_follow_replay = None
        if selection := self.queue_tree.selection():
            self.queue_tree.selection_remove(*selection)
            self._queue_selection_changed()

    def _copy_queue_titles(self):
        if names := [_queue_title(job) for job in self._selected_queue_jobs()]:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(names))
            self.status.set("Kapitelnamen kopiert.")

    def _open_queue_pdf(self):
        if (job := self._selected_stage_job()) and (path := published_pdf(Path(job["output"]))):
            self._open(path)
        else:
            self.status.set("Für dieses Kapitel gibt es noch kein fertiges PDF.")

    def _queue_selection_summary(self):
        if self.current_tab == "Warteschlange":
            count = len(self.queue_tree.selection())
        elif self.current_tab == "Bibliothek":
            count = len(self.library_tree.selection())
        else:
            count = 0
        text = f"{count} markiert" if count else ""
        if self.queue_marked.get() != text:
            self.queue_marked.set(text)

    def _queue_selection_changed(self, _event=None):
        selection = self.queue_tree.selection()
        if selection != self._queue_selection_seen:
            self._queue_selection_seen = selection
            self._queue_selection_revision += 1
            self._queue_follow_replay = None
        self._queue_selection_summary()
        if not self._queue_gesture.dragging:
            self._queue_detail()

    def _queue_drag_settled(self):
        if self._queue_refresh_deferred:
            self._refresh_queue_rows()
        self._queue_detail()

    def _queue_show_job(self, item):
        if self._queue_preview != int(item):
            self._queue_preview = int(item)
            self._queue_selection_revision += 1
            self._queue_follow_replay = None
        self._queue_detail()

    def _queue_keyboard_preview(self, event):
        selected = self.queue_tree.selection()
        if not self._queue_gesture.dragging and not (event.state & 5) and len(selected) == 1:
            self._queue_show_job(selected[0])

    def _queue_open_preview_compare(self):
        if self._queue_preview is not None:
            self._open_compare(identifier=self._queue_preview)

    def _queue_open_preview_replay(self):
        if self._queue_preview is not None:
            if job := self._selected_stage_job(identifier=self._queue_preview):
                self._submit_replay(job, self.queue_replay_step.get(), self.queue_pages.get())

    def _selected_queue_jobs(self):
        return [self.jobs[int(identifier)] for identifier in self.queue_tree.selection() if int(identifier) in self.jobs]

    def _visible_queue_jobs(self):
        return [job for job in self.jobs.values() if not job["archived"] and job["status"] in QUEUE_VISIBLE]

    def _activate_queue_global(self):
        try:
            paused = self.service.queue_paused()
            jobs = self.service.jobs()
            label, action = _queue_global_action(paused, [job for job in jobs if not job["archived"]])
            if label != str(self.queue_global.cget("text")):
                # The worker may advance just before the click; don't perform
                # a different operation than the button advertised.
                self.queue_globally_paused = paused
                self.jobs = {job["id"]: job for job in jobs}
                self._refresh_queue_rows()
                self._queue_detail()
                return
            if action is None:
                return
            if action in {"start", "resume"} and self.model_removal_busy:
                self.status.set("Warte, bis das Modell entfernt ist.")
                return
            if action == "start":
                started = self.service.start_queue()
                self.status.set("Warteschlange gestartet." if started else "Die Warteschlange wird bereits verarbeitet.")
                return
            paused = action == "pause"
            self.service.set_queue_paused(paused)
            self.queue_globally_paused = paused
            self.jobs = {job["id"]: job for job in self.service.jobs()}
            self._refresh_queue_rows()
            self._queue_detail()
            if paused:
                self.status.set("Warteschlange pausiert. Die laufende Seite oder Anfrage darf noch fertig werden.")
            else:
                pending = [job["id"] for job in self._visible_queue_jobs() if job["status"] in {"queued", "running"}]
                if pending:
                    self._start_staged(pending)
                self.status.set("Warteschlange fortgesetzt.")
        except (OSError, ValueError, sqlite3.Error) as error:
            self._error(str(error))

    def _activate_queue_primary(self):
        selected = self._selected_queue_jobs()
        _, action = _queue_primary_action(selected)
        if action == "next":
            waiting = tuple(job["id"] for job in selected if job["status"] == "waiting")
            if len(waiting) == len(selected):
                self._run_selected_stage("next")
            else:
                self._run_selected_stage("next", identifiers=waiting)
        elif action == "start":
            self._start_queue()
        elif action in {"pause", "resume"}:
            self._change(action)

    def _follow_test_copy(self, identifier, revision, tab):
        self._queue_selection_changed()
        if (self._queue_selection_revision == revision and self.current_tab == tab
                and self._queue_follow_replay is None):
            self._queue_follow_replay = str(identifier)
            if self.queue_filter.get() != "Alle Aufträge":
                self.queue_filter.set("Alle Aufträge")
            self.show("Warteschlange")

    def _run_selected_stage(self, action=None, *, identifiers=None):
        if self.model_removal_busy:
            self.status.set("Warte, bis das Modell entfernt ist.")
            return
        selected = tuple(map(int, self.queue_tree.selection())) if identifiers is None else identifiers
        if not selected:
            self.status.set("Wähle die Kapitel für diesen Schritt aus.")
            return
        action = action or "next"
        try:
            accepted, skipped = self.service.schedule_stage(selected, action)
            if accepted:
                self._start_staged(accepted)
            text = f"{len(accepted)} Kapitel für den Schritt eingereiht."
            if skipped:
                text += f" {len(skipped)} übersprungen (nicht bereit oder bereits aktiv)."
            self.status.set(text)
        except (OSError, ValueError, sqlite3.Error) as error:
            self._error(str(error))

    def _start_staged(self, identifiers):
        if getattr(self, "queue_globally_paused", False):
            return
        if not self.model_removal_busy and self.service.start_queue():
            return

        def retry():
            try:
                if self.queue_globally_paused:
                    return
                if any(row["id"] in identifiers and row["status"] == "queued" for row in self.service.jobs()):
                    if self.model_removal_busy or not self.service.start_queue():
                        self.root.after(500, retry)
            except (OSError, ValueError, sqlite3.Error) as error:
                self._error(str(error))
        self.root.after(500, retry)

    def _selected_stage_job(self, tree=None, *, identifier=None):
        if identifier is not None:
            job = self.jobs.get(identifier)
            if job and not job["archived"]:
                return job
            self.status.set("Der Vorschauauftrag ist nicht mehr in der Warteschlange.")
            return None
        if tree is not None and tree is self.library_tree:
            jobs = self._selected_library_jobs()
            if len(jobs) == 1:
                return jobs[0]
            self.status.set("Wähle genau ein Kapitel aus.")
            return None
        selection = (self.queue_tree if tree is None else tree).selection()
        if len(selection) == 1 and int(selection[0]) in self.jobs:
            return self.jobs[int(selection[0])]
        self.status.set("Wähle genau ein Kapitel aus.")
        return None

    def _open_compare(self, tree=None, *, identifier=None):
        if not (job := self._selected_stage_job(tree, identifier=identifier)):
            return
        self._comparison_back = "Bibliothek" if tree is self.library_tree else "Warteschlange"
        if "Seitenvergleich" not in self.tabs:
            view = ComparisonView(self.body, self.service.queue, self._task,
                                  lambda: self.show(self._comparison_back), self._replay_comparison)
            view.grid(row=0, column=0, sticky="nsew")
            view.grid_remove()
            self.tabs["Seitenvergleich"] = view
        view = self.tabs["Seitenvergleich"]
        view.open(job["id"], _queue_title(job), passthrough=job["options"].get("passthrough", False))
        self.show("Seitenvergleich")

    def _confirm_restart(self, job, step, pages, parent=None):
        scope = f"Seiten: {pages.strip()}." if pages.strip() else "Alle Seiten des Auftrags."
        data = {"ocr": "Texterkennung, Übersetzungen und deutsche Seitenbilder",
                "translate": "Übersetzungen und deutsche Seitenbilder", "render": "deutsche Seitenbilder"}.get(step)
        impact = (f"Ab „{STAGE_LABELS[step]}“ werden {data} ersetzt. " if data else "")
        return messagebox.askyesno(
            "Diesen Auftrag neu starten?",
            f"{_queue_title(job)}\n{scope} {impact}Eine vorhandene Kapitel-PDF wird neu erstellt.\n\n"
            "Die Originalbilder bleiben erhalten. Danach laufen die folgenden Schritte automatisch.",
            parent=parent or self.root, default="no")

    def _replay_comparison(self, identifier, step, number, correction=None):
        job = self.jobs.get(identifier)
        if not job or not self._confirm_restart(job, step, str(number)):
            return False
        view = self.tabs["Seitenvergleich"]
        revision = view.generation
        view.begin_replay(step, number)

        def current():
            return view.identifier == identifier and view.generation == revision

        def failed(message):
            self.status.set(message)
            if current():
                view.replay_failed(message)
            else:
                self._error(message)

        def queued(same_id):
            if current():
                view.watch_replay(same_id, step, number)
            try:
                self._start_staged([same_id])
                self.status.set(f"Seite {number}: Neustart ab {STAGE_LABELS[step]} eingereiht.")
            except (OSError, ValueError, sqlite3.Error) as error:
                failed(str(error))

        self._task(lambda: self.service.restart_stage(identifier, step, str(number), correction), queued, failed)
        return True

    def _submit_replay(self, job, step, pages, parent=None):
        if self._replay_submission:
            return False
        if step not in dict(_replay_choices(job)):
            self.status.set("Der gewählte Schritt ist für diesen Auftrag gerade nicht verfügbar.")
            return False
        if not self._confirm_restart(job, step, pages, parent):
            return False
        self._replay_submission = True
        self.status.set("Bereite Neustart vor …")
        self._queue_detail()

        def failed(message):
            self._replay_submission = False
            self._queue_detail()
            self._error(message)

        def queued(identifier):
            self._replay_submission = False
            try:
                self._start_staged([identifier])
                self.status.set(f"Auftrag {identifier}: Neustart ab {STAGE_LABELS[step]} eingereiht.")
                self._queue_detail()
            except (OSError, ValueError, sqlite3.Error) as error:
                failed(str(error))

        self._task(lambda: self.service.restart_stage(job["id"], step, pages), queued, failed)
        return True

    def _open_replay(self, tree=None, *, pages_spec="", identifier=None, anchor=None):
        if not (job := self._selected_stage_job(tree, identifier=identifier)):
            return
        if self._replay_submission:
            self.status.set("Ein Neustart wird bereits eingereiht.")
            return
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("Schritt wiederholen")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        px = self.root._manga_theme.px
        form = ttk.Frame(dialog, padding=px(14))
        form.pack(fill="both", expand=True)
        choices = _replay_choices(job)
        pinned = tree is not self.library_tree and job["id"] == self._queue_preview
        step = self.queue_replay_step.get() if pinned else ""
        selected = tk.StringVar(dialog, value=step if step in dict(choices) else _replay_default(job, choices))
        pages = tk.StringVar(dialog, value=pages_spec)
        options = self.service.settings()
        model = options["model"] or "Bergamot"
        if model == chatgpt.LABEL:
            model = f"ChatGPT · {options['chatgpt_model']}"
        controls = ttk.Frame(form)
        controls.pack(anchor="w")
        fitted_label(controls, "Seiten").grid(row=0, column=0, sticky="w")
        fitted_label(controls, "Schritt").grid(row=0, column=1, padx=(px(12), 0), sticky="w")
        entry = ttk.Entry(controls, textvariable=pages, width=11)
        entry.grid(row=1, column=0, sticky="w", pady=(px(4), 0))
        Choice(controls, variable=selected, values=choices).grid(row=1, column=1,
                                                                  padx=(px(12), 0), sticky="w", pady=(px(4), 0))
        fitted_label(form, "z. B. 2, 4–6 oder 8–. Leer: alle Seiten.",
                     style="Muted.TLabel", limit=px(375)).pack(anchor="w", pady=(px(7), px(12)))
        fitted_label(form, f"Übersetzungsmodell: {model}. Der Auftrag läuft ab dem gewählten Schritt automatisch weiter.",
                     style="Muted.TLabel", limit=px(375)).pack(anchor="w", pady=(0, px(12)))

        def start(_event=None):
            if self._submit_replay(job, selected.get(), pages.get(), parent=dialog):
                dialog.destroy()
            return "break"

        ttk.Button(form, text="Neu starten", style="Accent.TButton", command=start).pack(anchor="w")
        entry.bind("<Return>", start)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.update_idletasks()
        point = anchor or self.root.winfo_pointerxy()
        size = form.winfo_reqwidth(), form.winfo_reqheight()
        x, y = dialog_origin(point, size, work_areas(self.root), gap=px(14), border=px(10), titlebar=px(34))
        dialog.geometry(f"{size[0]}x{size[1]}+{x}+{y}")

        # Defer the modal grab until the window is mapped, keeping the menu's
        # own native dismissal/grab lifecycle separate from the dialog.
        def focus(_event):
            if dialog.winfo_viewable():
                dialog.unbind("<Visibility>")
                dialog.grab_set()
                entry.focus_set()
                entry.selection_range(0, "end")

        dialog.bind("<Visibility>", focus)
        dialog.deiconify()
        return dialog

    def _open_rendered(self, tree=None):
        if job := self._selected_stage_job(tree):
            folder = rendered_directory(job, job["options"])
            if folder.is_dir() and any(folder.glob("*.png")):
                self._open(folder)
            else:
                self.status.set("Keine einzelnen gerenderten Seiten gespeichert. Starte zuerst „Text ersetzen“.")

    def _open_stage_original(self, tree=None):
        if job := self._selected_stage_job(tree):
            path = original_location(job, job["options"])
            if job["options"].get("remote") and not path.is_dir():
                self.status.set("Für dieses Kapitel sind noch keine Originalseiten gespeichert.")
            else:
                self._open(path)

    def _view_stage_text(self, tree=None):
        if not (job := self._selected_stage_job(tree)):
            return
        def display(pages):
            if not pages:
                self.status.set("Noch kein erkannter Text gespeichert.")
                return
            numbers = {number: (name, lines) for number, name, lines in pages}
            number = next(iter(numbers))
            if len(numbers) > 1:
                number = simpledialog.askinteger("Textstatus", "Welche Originalseite anzeigen?",
                                                 minvalue=min(numbers), maxvalue=max(numbers),
                                                 initialvalue=number, parent=self.root)
            if number is None:
                return
            if number not in numbers:
                self.status.set(f"Seite {number} ist nicht in dieser Auswahl oder hat keinen gespeicherten Text.")
                return
            title, lines = numbers[number]
            paragraph = "\n\n".join(f"{i}. {status}\n{source}" + (f"\nDE: {german}" if german else "")
                                      for i, (source, german, status) in enumerate(lines, 1))
            show_message(self.root, f"Seite {number} · {title}", paragraph)
        self._task(lambda: self.service.chapter_text(job["id"], details=True), display)

    def _queue_detail(self):
        if self._queue_gesture.dragging:
            return
        selected = self._selected_queue_jobs()
        label, action = _queue_primary_action(selected)
        self._queue_control(self.queue_profile, state="normal" if _selection_profile(selected) else "disabled")
        paused = self.queue_globally_paused
        queue_label, queue_action = _queue_global_action(paused, self._visible_queue_jobs())
        self._queue_control(self.queue_global, text=queue_label, state="normal" if queue_action else "disabled")
        self._queue_control(self.queue_primary, text=label,
                            state="normal" if action and not (paused and action == "start") else "disabled")
        active_job = self.jobs.get(self._queue_preview)
        if active_job is None or active_job["archived"]:
            active_job = None
            self._queue_preview = None
        step = active_job.get("activity") if active_job and active_job["status"] == "running" else None
        if active_job:
            title = _queue_title(active_job)
            current = STAGE_LABELS.get(step["phase"], _queue_next(active_job)) if step else _queue_next(active_job)
            state = _queue_status(active_job)
            detail = (current if active_job["status"] == "running" else
                      f"{state} · Weiter: {current}" if active_job["status"] in QUEUE_VISIBLE else state)
            if active_job["error"]:
                detail += "\n" + active_job["error"]
            scope_label = _queue_scope(active_job)
        else:
            title, detail, scope_label = "Keine Auftragsvorschau", "Klicke links auf einen Auftrag.", ""
        self.queue_title.set(title)
        self.queue_detail.set(detail)
        self.queue_scope.set(scope_label)
        self.queue_rail.set_job(active_job)
        backend = active_ocr_backend(active_job)
        self.queue_gpu.set(f"Koharu · {backend.upper()}" if backend in {"cuda", "cpu"} else backend or "")

        if step and step["total"]:
            self._queue_control(self.bar, value=100 * step["done"] / step["total"])
            self.queue_count.set(f"{step['done']} von {step['total']} Seiten")
            if not self.bar.winfo_manager():
                self.queue_progress_label.pack(side="right")
                self.bar.pack(side="left", fill="x", expand=True, padx=(0, 10))
        elif self.bar.winfo_manager():
            self.bar.pack_forget()
            self.queue_progress_label.pack_forget()

        self._queue_control(self.queue_compare, state="normal" if active_job else "disabled")
        can_replay = bool(active_job and not self._replay_submission)
        self._queue_control(self.queue_pages_entry, state="normal" if can_replay else "disabled")
        self._queue_control(self.queue_replay_choice, state="normal" if can_replay else "disabled")
        self._queue_control(self.queue_replay_button, state="normal" if can_replay else "disabled")
        identifier = active_job["id"] if active_job else None
        if self._queue_page_job != identifier:
            self._queue_page_job = identifier
            self.queue_pages.set(_queue_page_spec(active_job["options"].get("replay_pages")) if active_job else "")
            choices = _replay_choices(active_job) if active_job else ()
            self.queue_replay_choice.set_values(choices)
            self.queue_replay_step.set(_replay_default(active_job, choices) if choices else "")

    @staticmethod
    def _queue_control(widget, **options):
        changed = {key: value for key, value in options.items()
                   if str(widget.cget(key)) != str(value)}
        if changed:
            widget.configure(**changed)

    def _start_queue(self):
        if self.queue_globally_paused:
            self.status.set("Die Warteschlange ist pausiert. Wähle „Warteschlange fortsetzen“.")
            return
        if self.model_removal_busy:
            self.status.set("Warte, bis das Modell entfernt ist.")
            return
        selected = self.queue_tree.selection()
        try:
            if len(selected) > 1:
                identifiers = tuple(map(int, selected))
                if any(self.jobs.get(key, {}).get("status") == "queued" for key in identifiers):
                    self._start_staged(identifiers)
                    self.status.set("Eingereihte Aufträge werden verarbeitet.")
                else:
                    self.status.set("Wähle „Weiter“, um die nächsten Schritte der wartenden Kapitel zu starten.")
                return
            if len(selected) == 1 and self.jobs.get(int(selected[0]), {}).get("status") == "waiting":
                self._run_selected_stage("next")
                return
            started = self.service.start_queue(int(selected[0]) if selected else None)
            self.status.set(("Ausgewählten Auftrag gestartet." if selected else "Warteschlange gestartet.")
                            if started else "Die Warteschlange wird bereits verarbeitet.")
        except (OSError, ValueError, sqlite3.Error) as error:
            self._error(str(error))

    def _change(self, action):
        if action == "resume" and self.model_removal_busy:
            self.status.set("Warte, bis das Modell entfernt ist.")
            return
        selected = self.queue_tree.selection()
        identifier = (int(selected[0]) if len(selected) == 1 else
                      tuple(map(int, selected)) if selected else None)
        if action == "cancel" and identifier is None and not messagebox.askyesno(
                "Warteschlange abbrechen", "Alle offenen Aufträge abbrechen? Fertige PDFs bleiben erhalten.",
                parent=self.root):
            return
        try:
            changed = self.service.change(identifier, action)
            if not changed:
                self.status.set("Kein passender Auftrag.")
                return
            if action == "resume":
                if self.queue_globally_paused:
                    self.status.set("Aufträge eingereiht. Die Warteschlange bleibt pausiert.")
                    return
                # When a worker is winding down, it may consume the queued job itself.
                # If it exits instead, restart this job only after it has actually exited.
                if len(changed) == 1:
                    self._start_resumed(changed[0])
                else:
                    self._start_staged(changed)
            else:
                verb = "pausiert" if action == "pause" else "abgebrochen"
                self.status.set(f"{len(changed)} Aufträge {verb}. Ein laufender Schritt darf noch fertig werden.")
        except (OSError, ValueError, sqlite3.Error) as error:
            self._error(str(error))

    def _remove_selected_queue_jobs(self, event=None):
        if event is not None and (event.widget is not self.queue_tree or self.current_tab != "Warteschlange"):
            return
        selected = tuple(map(int, self.queue_tree.selection()))
        if not selected:
            return "break"
        try:
            removed, active = self.service.remove_from_queue(selected)
            if active:
                confirmed = messagebox.askyesno(
                    "Aufträge aus der Warteschlange entfernen?",
                    "Aktive Aufträge in dieser Auswahl werden pausiert; ein bereits laufender Teilschritt "
                    "kann noch fertig werden. Dateien bleiben erhalten. Die Aufträge lassen sich im Verlauf "
                    "unter „Ausgeblendete Einträge“ wiederherstellen.",
                    parent=self.root,
                )
                if not confirmed:
                    return "break"
                # Use the exact selection captured before opening the dialog.
                removed, _ = self.service.remove_from_queue(selected, pause_active=True)
            if removed:
                self.jobs = {job["id"]: job for job in self.service.jobs()}
                self._refresh_queue_rows()
                self._queue_detail()
                count = "Auftrag" if len(removed) == 1 else f"{len(removed)} Aufträge"
                self.status.set(f"{count} entfernt. Wiederherstellen: Verlauf → Ausgeblendete Einträge.")
        except (OSError, ValueError, sqlite3.Error) as error:
            self._error(str(error))
        return "break"

    def _start_resumed(self, identifier):
        def start_if_queued():
            try:
                if self.queue_globally_paused:
                    return
                job = next((row for row in self.service.jobs() if row["id"] == identifier), None)
                if job and job["status"] == "queued":
                    if not self.model_removal_busy and self.service.start_queue(identifier):
                        self.status.set(f"Auftrag {identifier} wird fortgesetzt.")
                    else:
                        self.root.after(500, start_if_queued)
            except (OSError, ValueError, sqlite3.Error) as error:
                self._error(str(error))
        start_if_queued()

    def _refresh_queue_rows(self):
        if self._queue_gesture.dragging:
            self._queue_refresh_deferred = True
            return
        self._queue_refresh_deferred = False
        keep_visible = {*self.queue_tree.selection(), self._queue_follow_replay}
        mode = self.queue_filter.get()
        active = []
        finished = []
        for job in self.jobs.values():
            if job["archived"]:
                continue
            identifier = str(job["id"])
            status = job["status"]
            is_test = bool(job["options"].get("replay_step"))
            accepted = (
                status in QUEUE_VISIBLE or status in FINISHED if mode == "Alle Aufträge" else
                status in QUEUE_VISIBLE if mode == "Offene Aufträge" else
                status in FINISHED if mode == "Fertig" else
                status == "paused" if mode == "Pausiert" else status == "failed"
            )
            if not accepted and not (is_test and identifier in keep_visible and mode == "Alle Aufträge"):
                if identifier != self._queue_follow_replay:
                    continue
            row = _queue_row(job)
            if status == "running":
                row = (*row[:3], "● " + row[3], row[4])
            entry = (identifier, row)
            (finished if status in FINISHED else active).append(entry)
        rows = active + finished
        _set_rows(self.queue_tree, rows)
        for identifier, _ in rows:
            tags = ("running",) if self.jobs[int(identifier)]["status"] == "running" else ()
            if tuple(self.queue_tree.item(identifier, "tags")) != tags:
                self.queue_tree.item(identifier, tags=tags)
        # Until the user clicks a header, keep active rows above finished rows.
        self._queue_order.apply(rows, self.jobs)
        self.queue_list_empty.set("" if rows else "Keine Aufträge in dieser Ansicht.")
        follow = self._queue_follow_replay
        if follow and self.queue_tree.exists(follow):
            self.queue_tree.selection_set(follow)
            self.queue_tree.focus(follow)
            self.queue_tree.see(follow)
            self._queue_preview = int(follow)
            self._queue_follow_replay = None
        self._queue_selection_seen = self.queue_tree.selection()
        self._queue_selection_summary()
        self._queue_refresh_thumbnails()

    def _queue_refresh_thumbnails(self):
        if self.current_tab != "Warteschlange" or self._queue_art_busy:
            return
        now = monotonic()
        to_read = []
        for identifier in self.queue_tree.get_children():
            if not self.queue_tree.bbox(identifier):
                continue
            job = self.jobs.get(int(identifier))
            if not job:
                continue
            # A number can be recycled after the previous job is removed.
            key = job.get("token", identifier)
            image = self._queue_artwork.get(key, self._queue_art_default)
            if tuple(self.queue_tree.item(identifier, "image")) != (str(image),):
                self.queue_tree.item(identifier, image=image)
            if key not in self._queue_artwork and now >= self._queue_art_try.get(key, 0):
                self._queue_art_try[key] = now + 30
                to_read.append((identifier, key, job))
        if not to_read:
            return
        self._queue_art_busy = True

        def load():
            return [(identifier, key, read_thumbnail(job)) for identifier, key, job in to_read]

        def apply(art):
            self._queue_art_busy = False
            for identifier, key, image in art:
                if image is None:
                    continue
                self._queue_artwork[key] = ImageTk.PhotoImage(image, master=self.root)
                current = self.jobs.get(int(identifier))
                if (current and current.get("token", identifier) == key and self.queue_tree.exists(identifier)):
                    self.queue_tree.item(identifier, image=self._queue_artwork[key])

        def failed(_):
            self._queue_art_busy = False

        self._task(load, apply, failed)

    def _refresh(self):
        # The delete worker briefly holds the queue's write lock; don't wait
        # for it on the Tk thread while removing a large selection.
        if getattr(self, "library_deleting", False):
            self.root.after(1100, self._refresh)
            return
        try:
            was_paused = getattr(self, "queue_globally_paused", False)
            self.queue_globally_paused = self.service.queue_paused() is True
            if self.queue_globally_paused and not was_paused:
                if reason := self.service.queue_pause_reason():
                    self.status.set(f"Warteschlange pausiert · {reason}")
            self.jobs = {job["id"]: job for job in self.service.jobs()}
            if self.current_tab == "Entdecken" and self.manga:
                self._show_chapters()
            if self.queue_tree.selection() != self._queue_selection_seen:
                self._queue_selection_changed()
            self._refresh_queue_rows()
            if self.current_tab == "Bibliothek":
                self._refresh_library()
            self._queue_detail()
            if self.current_tab == "Verlauf":
                self._refresh_history()
            elif self.current_tab == "Seitenvergleich":
                self.tabs["Seitenvergleich"].update_replay(self.jobs)
        except (OSError, ValueError, sqlite3.Error) as error:
            self.status.set(f"Warteschlange: {error}")
        self.root.after(1100, self._refresh)

    def _history_tab(self):
        frame = self._tab("Verlauf", "Verlauf", "Abgeschlossene, fehlgeschlagene und abgebrochene Aufträge.")
        history = section_card(frame, "Auftragsverlauf", expand=True)
        controls = ttk.Frame(history, style="Panel.TFrame")
        controls.pack(fill="x", pady=(0, 9))
        self.history_search = tk.StringVar()
        self.history_archived = tk.BooleanVar()
        SelectableLabel(controls, text="Suchen", style="Panel.TLabel").pack(side="left", padx=(0, 8))
        ttk.Entry(controls, textvariable=self.history_search, width=22).pack(side="left", fill="x", expand=True)
        ttk.Checkbutton(controls, text="Ausgeblendete Einträge", variable=self.history_archived,
                        command=self._refresh_history, style="Switch.TCheckbutton").pack(side="left", padx=(12, 0))
        wrapped, self.history_tree = _tree(history, (("series", "Serie"),
                                                       ("chapter", "Kapitel"),
                                                       ("title", "Titel"),
                                                       ("status", "Status"),
                                                       ("started", "Letzter Start"),
                                                       ("detail", "Hinweis")), select="extended")
        _local_table_scroll(wrapped, self.history_tree)
        wrapped.pack(fill="both", expand=True)
        self.history_tree.bind("<Double-1>", lambda event: self._open_history_pdf()
                               if self.history_tree.identify_region(event.x, event.y) == "cell" else None, add="+")
        actions = ttk.Frame(history, style="Panel.TFrame")
        actions.pack(fill="x", pady=(9, 0))
        ttk.Button(actions, text="PDF öffnen", command=self._open_history_pdf,
                   style="Accent.TButton").pack(side="left")
        self.history_action = ttk.Button(actions, command=lambda: self._change_history(False))
        self.history_action.pack(side="left", padx=6)
        self.history_clear = ttk.Button(actions, text="Verlauf bereinigen …",
                                        command=lambda: self._change_history(True))
        self.history_clear.pack(side="left")
        self.history_hint = tk.StringVar()
        SelectableLabel(history, textvariable=self.history_hint, wraplength=480,
                        style="PanelMuted.TLabel").pack(anchor="w", pady=6)
        self.history_search.trace_add("write", lambda *_: self._refresh_history())

    def _refresh_history(self):
        archived = self.history_archived.get()
        needle = self.history_search.get().strip().casefold()
        rows = []
        for identifier, job in reversed(tuple(self.jobs.items())):
            if bool(job["archived"]) != archived or (not archived and job["status"] in
                                                      {"queued", "running", "paused", "waiting"}):
                continue
            title, series, chapter, _, started = _queue_row(job)
            status = f"Test: {STATUSES[job['status']]}" if job["options"].get("replay_step") else STATUSES[job["status"]]
            note = job["error"] or ""
            cells = (series, chapter, title, status, started, note)
            if needle in " ".join(cells).casefold():
                rows.append((str(identifier), cells))
        _set_rows(self.history_tree, rows)
        # New entries are inserted in chronological order by the DB, newest first here.
        for index, (identifier, _) in enumerate(rows):
            if self.history_tree.index(identifier) != index:
                self.history_tree.move(identifier, "", index)
        self.history_action.configure(text="Wiederherstellen" if archived else "Auswahl ausblenden")
        self.history_clear.configure(state="normal" if rows and not archived else "disabled")
        self.history_hint.set(f"{len(rows)} Einträge · PDFs und Originale bleiben beim Bereinigen erhalten.")

    def _open_history_pdf(self):
        selected = self.history_tree.selection()
        if len(selected) != 1:
            self.status.set("Wähle genau einen Verlaufseintrag.")
            return
        job = self.jobs.get(int(selected[0]))
        location = published_pdf(Path(job["output"])) if job else None
        if not location:
            self.status.set("Für diesen Eintrag ist keine PDF vorhanden.")
        else:
            self._open(location)

    def _change_history(self, all_visible):
        selected = self.history_tree.get_children() if all_visible else self.history_tree.selection()
        archive = not self.history_archived.get()
        if not selected or (all_visible and not archive):
            self.status.set("Keine passenden Verlaufseinträge ausgewählt.")
            return
        if all_visible and not messagebox.askyesno(
                "Verlauf bereinigen", f"Alle {len(selected)} angezeigten Einträge ausblenden? "
                "Sie lassen sich wiederherstellen. PDFs und Originale bleiben erhalten.", parent=self.root):
            return
        try:
            self.service.archive_history([int(identifier) for identifier in selected], archive)
            self.jobs = {job["id"]: job for job in self.service.jobs()}
            self._refresh_history()
        except (OSError, ValueError, sqlite3.Error) as error:
            self._error(str(error))
        else:
            self.status.set(f"{len(selected)} Einträge " + ("ausgeblendet." if archive else "wiederhergestellt."))

    def _models_tab(self):
        frame = self._tab("Modelle", "Heruntergeladene Modelle", "Lokale OCR-, Detektor- und Übersetzungsmodelle.")
        model_card = section_card(frame, "Modelle auf diesem PC", expand=True)
        wrapped, self.models_tree = _tree(model_card, (("model", "Modell"), ("kind", "Verwendung"),
                                                 ("size", "Größe")))
        _local_table_scroll(wrapped, self.models_tree)
        wrapped.pack(fill="both", expand=True)
        actions = ttk.Frame(model_card, style="Panel.TFrame")
        actions.pack(fill="x", pady=(9, 0))
        self.models_refresh_button = ttk.Button(actions, text="Aktualisieren", command=self._refresh_models,
                                                  style="Accent.TButton")
        self.models_refresh_button.pack(side="left")
        self.models_delete_button = ttk.Button(actions, text="Modell löschen", state="disabled", style="Danger.TButton",
                                               command=self._delete_model)
        self.models_delete_button.pack(side="left", padx=6)
        ttk.Button(actions, text="Zu Einstellungen", command=lambda: self.show("Einstellungen")).pack(side="left")
        self.models_hint = tk.StringVar(value="Öffne diese Ansicht, um vorhandene Modelle zu prüfen.")
        SelectableLabel(model_card, textvariable=self.models_hint, wraplength=480,
                        style="PanelMuted.TLabel").pack(anchor="w", pady=6)
        self.downloads = {}
        self.models_scanning = self.model_removal_busy = False
        self.models_tree.bind("<<TreeviewSelect>>", lambda _: self._model_buttons())

    def _model_buttons(self):
        busy = self.models_scanning or self.model_removal_busy
        selected = self.models_tree.selection()
        self.models_refresh_button.configure(state="disabled" if busy else "normal")
        self.models_delete_button.configure(state="normal" if not busy and selected else "disabled")

    def _refresh_models(self):
        if self.models_scanning or self.model_removal_busy:
            return
        self.models_scanning = True
        self.models_hint.set("Prüfe vorhandene Modelldateien …")
        self._model_buttons()

        def done(result):
            items, message = result
            self.models_scanning = False
            self.downloads = {item.key: item for item in items}
            _set_rows(self.models_tree, [(item.key, (item.name, item.kind, f"{item.size / 1e6:,.1f} MB"))
                                         for item in items])
            self.models_hint.set(f"{len(items)} Modelle gefunden. " + message)
            self._model_buttons()
        self._task(lambda: model_inventory.list_downloads(ASSETS), done, lambda error: done(([], error)))

    def _delete_model(self):
        selected = self.models_tree.selection()
        if not selected or self.models_scanning or self.model_removal_busy:
            return
        if (self.ocr_preview_busy or self._ocr_check_installing or self.detector_installing
                or self.ocr_baberu_install.instate(["disabled"]) or self.model_install.instate(["disabled"])
                or any(isinstance(widget, tk.Toplevel) for widget in self.root.winfo_children())):
            self.status.set("Schließe offene Vorschauen und warte, bis laufende Einrichtungen fertig sind.")
            return
        item = self.downloads.get(selected[0])
        if not item:
            return
        shared = (" Auch andere Apps, die dieses lokale Ollama-Modell verwenden, verlieren den Zugriff."
                  if item.key.startswith("ollama:") else "")
        if not messagebox.askyesno("Modell löschen", f"{item.name} von diesem PC entfernen?{shared}\n\n"
                                    f"Erneut einrichten: {item.restore}.", parent=self.root):
            return
        self.model_removal_busy = True
        self._model_buttons()
        self.models_hint.set(f"Entferne {item.name} …")

        def remove():
            with worker_lock(self.service.queue):
                model_inventory.remove_download(ASSETS, item.key)

        def finish(error):
            self.model_removal_busy = False
            if error:
                self._error(error)
            else:
                self.status.set(f"{item.name} entfernt.")
            self.ocr_baberu_hint.set("Baberu lokal verfügbar." if baberu.ready(ASSETS) else
                                    "Baberu fehlt (ca. 122 MB).")
            self._update_detector_hint()
            self._update_ocr_check_hint()
            self._queue_model_availability()
            self._refresh_models()

        self._task(remove, lambda _: finish(""), finish)

    def _settings_tab(self):
        frame = self._tab("Einstellungen", "Einstellungen", "Passe Speicherort, Modelle und Verarbeitung an.")
        self.library_path = tk.StringVar(value=self.preferences["library"])
        self.german = tk.BooleanVar(value=self.preferences["keep_german"])
        self.keep_pages = tk.BooleanVar(value=self.preferences["keep_pages"])
        self.auto_steps = {stage: tk.BooleanVar(value=stage in self.preferences.get("auto_steps", STAGES))
                           for stage in STAGES}
        self.text_detector = tk.StringVar(value=koharu.LABEL if self.preferences.get("koharu_detector")
                                              else "Comic-Textdetektor" if self.preferences["comic_detector"]
                                              else "Aus")
        langs = {code: LANGUAGES[code] for code in ("en", "ja", "zh")}
        self.preferred_lang = tk.StringVar(value=langs.get(self.preferences["preferred_language"], "Englisch"))

        library = section_card(frame, "Bibliothek", "Speicherort und Sprache für neue Kapitel.")
        SelectableLabel(library, text="Bibliotheksordner", style="Panel.TLabel").pack(anchor="w", pady=(1, 4))
        location = ttk.Frame(library, style="Panel.TFrame")
        location.pack(fill="x", pady=(0, 11))
        ttk.Entry(location, textvariable=self.library_path, width=20).pack(
            side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(location, text="Ordner ändern", command=self._browse_library).pack(side="right")
        SelectableLabel(library, text="Bevorzugte MangaDex-Sprache", style="Panel.TLabel").pack(
            anchor="w", pady=(0, 4))
        Choice(library, variable=self.preferred_lang, values=langs.values()).pack(anchor="w", pady=(0, 4))
        ttk.Checkbutton(library, text="Vorhandene deutsche Kapitel direkt übernehmen", variable=self.german,
                        style="Switch.TCheckbutton").pack(anchor="w")
        ttk.Checkbutton(library, text="Einzelne Seitenbilder zusätzlich zum PDF behalten",
                        variable=self.keep_pages, style="Switch.TCheckbutton").pack(anchor="w")

        translation = section_card(frame, "Übersetzung", "Wähle die Übersetzung für neue Aufträge.")
        self.model = tk.StringVar(value=self.preferences["model"] or "Bergamot")
        line = ttk.Frame(translation, style="Panel.TFrame")
        line.pack(fill="x", pady=(0, 6))
        self.model_picker = Choice(line, variable=self.model,
                                   values=(chatgpt.LABEL, "Bergamot", *LOCAL_MODEL_CHOICES),
                                   extra=(("Anderes lokales Modell …", self._choose_other_local_model),))
        self.model_picker.pack(side="left", padx=(0, 8))
        self.model_install = ttk.Button(line, text="Modell einrichten", command=self._install_model)
        self.model_install.pack(side="left", padx=(0, 6))
        ttk.Button(line, text="Modell testen", command=self._test_model).pack(side="left")
        self.model_hint = tk.StringVar()
        self.model_availability = tk.StringVar()
        for value in (self.model_availability, self.model_hint):
            SelectableLabel(translation, textvariable=value, style="PanelMuted.TLabel",
                            wraplength=480).pack(fill="x")
        self.model_check_pending = None
        self.model_check_generation = 0

        ttk.Separator(translation).pack(fill="x", pady=11)
        SelectableLabel(translation, text="ChatGPT-Modell", style="PanelTitle.TLabel").pack(anchor="w", pady=(0, 6))
        cloud = ttk.Frame(translation, style="Panel.TFrame")
        cloud.pack(fill="x", pady=(0, 5))
        saved_model = self.preferences["chatgpt_model"]
        self.chatgpt_model = tk.StringVar(value=saved_model)
        self.chatgpt_catalog_loaded = False
        self.chatgpt_catalog_loading = False
        self.chatgpt_model_picker = Choice(cloud, variable=self.chatgpt_model, values=(saved_model,),
                                           on_select=self._chatgpt_model_selected)
        self.chatgpt_model_picker.pack(side="left", padx=(0, 8))
        self.chatgpt_catalog_button = ttk.Button(cloud, text="Liste laden", command=self._load_chatgpt_models)
        self.chatgpt_catalog_button.pack(side="left")
        self.chatgpt_catalog_hint = tk.StringVar()
        SelectableLabel(translation, textvariable=self.chatgpt_catalog_hint, style="PanelMuted.TLabel",
                        wraplength=480).pack(fill="x")
        self.chatgpt_login = ttk.Button(translation, text="Mit ChatGPT anmelden", command=self._sign_in_chatgpt)
        self.chatgpt_login.pack(anchor="w", pady=(5, 0))

        ocr = section_card(frame, "Texterkennung", "Text lesen, zusätzliche Bereiche finden und optional die GPU nutzen.")
        SelectableLabel(ocr, text="Lesemodell · Baberu", style="PanelTitle.TLabel").pack(anchor="w", pady=(1, 5))
        reader_row = ttk.Frame(ocr, style="Panel.TFrame")
        reader_row.pack(fill="x", pady=(0, 5))
        self.ocr_baberu_install = ttk.Button(reader_row, text="Baberu einrichten", command=self._install_baberu)
        self.ocr_baberu_install.pack(side="left", padx=(0, 7))
        self.ocr_baberu_hint = tk.StringVar(value="Baberu lokal verfügbar." if baberu.ready(ASSETS) else
                                            "Baberu fehlt (ca. 122 MB).")
        self.ocr_check_install = ttk.Button(reader_row, text="OCR-Check einrichten",
                                            command=self._install_ocr_check)
        self.ocr_check_install.pack(side="left")
        self.ocr_check_hint = tk.StringVar()
        for value in (self.ocr_baberu_hint, self.ocr_check_hint):
            SelectableLabel(ocr, textvariable=value, style="PanelMuted.TLabel", wraplength=480).pack(fill="x")
        self._ocr_check_installing = False
        self._update_ocr_check_hint()
        self.ocr_exhaustive = tk.BooleanVar(value=self.preferences.get("ocr_exhaustive", False))
        ttk.Checkbutton(ocr, text="Baberu: immer nachprüfen (langsamer)", variable=self.ocr_exhaustive,
                        style="Switch.TCheckbutton").pack(anchor="w")

        ttk.Separator(ocr).pack(fill="x", pady=9)
        SelectableLabel(ocr, text="Zusatzdetektor", style="PanelTitle.TLabel").pack(anchor="w", pady=(0, 5))
        detector_row = ttk.Frame(ocr, style="Panel.TFrame")
        detector_row.pack(fill="x", pady=(0, 5))
        self.detector_picker = Choice(detector_row, variable=self.text_detector,
                                      values=("Aus", "Comic-Textdetektor", koharu.LABEL))
        self.detector_picker.pack(side="left", padx=(0, 8))
        self.install_detector = ttk.Button(detector_row, text="Detektor einrichten",
                                           command=self._install_comic_detector)
        self.install_detector.pack(side="left")
        self.detector_hint = tk.StringVar()
        SelectableLabel(ocr, textvariable=self.detector_hint, style="PanelMuted.TLabel",
                        wraplength=480).pack(fill="x")

        self.ocr_use_gpu = tk.BooleanVar(value=self.preferences.get("ocr_use_gpu", True))
        ttk.Checkbutton(ocr, text="NVIDIA-GPU für Koharu und Baberu verwenden", variable=self.ocr_use_gpu,
                        style="Switch.TCheckbutton").pack(anchor="w", pady=(6, 0))
        self.ocr_gpu_hint = tk.StringVar()
        SelectableLabel(ocr, textvariable=self.ocr_gpu_hint, style="PanelMuted.TLabel",
                        wraplength=480).pack(fill="x")
        self.ocr_gpu_hint.set("Koharu und Baberu nutzen CUDA für die Bildverarbeitung, sofern verfügbar. "
                              "Baberu dekodiert die Buchstaben auf der CPU."
                              if ocr_runtime.installed() else
                              "Ohne passende NVIDIA-Laufzeit laufen beide Modelle auf der CPU.")
        if ocr_runtime.supported():
            self.ocr_gpu_install = ttk.Button(ocr, text="NVIDIA-GPU einrichten", command=self._install_ocr_gpu)
            self.ocr_gpu_install.pack(anchor="w", pady=(5, 0))
            if ocr_runtime.installed():
                self.ocr_gpu_install.configure(state="disabled")

        render = section_card(frame, "Text ersetzen", "Bestimmt, wie Übersetzungen am Rand eingesetzt werden.")
        self.force_text_at_edge = tk.BooleanVar(value=self.preferences.get("force_text_at_edge", False))
        ttk.Checkbutton(render, text="Text am Rand und bei Platzmangel trotzdem einsetzen", variable=self.force_text_at_edge,
                        style="Switch.TCheckbutton").pack(anchor="w")
        SelectableLabel(render, text="Versucht engeren Satz und kleine Übermalungen am Rand. "
                                    "Unbestätigte Lesungen und nicht trennbare Zeichnungen bleiben erhalten. "
                                    "Gilt für neue Aufträge und Neustarts ab Texterkennung, Übersetzung oder "
                                    "„Text ersetzen“. Fortsetzen behält die Auftragswerte.",
                        style="PanelMuted.TLabel", wraplength=480).pack(fill="x")

        online = section_card(frame, "Privater Cloud-Speicher",
                              "Fertige PDFs privat in Backblaze ablegen und in Supabase für den Reader eintragen.")
        self.cloud_setup_button = ttk.Button(online, text="Cloud einrichten …", command=self._open_cloud_setup)
        self.cloud_setup_button.pack(anchor="w", pady=(1, 4))
        self.cloud_auto = tk.BooleanVar()
        self.cloud_auto_switch = ttk.Checkbutton(online, text="Fertige PDFs automatisch hochladen",
                                                 variable=self.cloud_auto, style="Switch.TCheckbutton",
                                                 command=self._change_cloud_auto)
        self.cloud_auto_switch.pack(anchor="w")
        self.cloud_settings_hint = tk.StringVar()
        SelectableLabel(online, textvariable=self.cloud_settings_hint, style="PanelMuted.TLabel",
                        wraplength=480).pack(fill="x")
        self._refresh_cloud_controls()

        workflow = section_card(frame, "Automatische Schritte",
                                "Neue Aufträge stoppen vor dem ersten ausgeschalteten Schritt.")
        for stage, variable in self.auto_steps.items():
            ttk.Checkbutton(workflow, text=STAGE_LABELS[stage], variable=variable,
                            style="Switch.TCheckbutton").pack(anchor="w")
            variable.trace_add("write", self._settings_edited)

        footer = ttk.Frame(self.tabs["Einstellungen"], style="Card.TFrame", padding=(12, 8))
        footer.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        ttk.Button(footer, text="Speichern", style="Accent.TButton", command=self._save_settings).pack(side="right")
        self.save_hint = tk.StringVar(value="Keine ungespeicherten Änderungen.")
        SelectableLabel(footer, textvariable=self.save_hint, style="PanelMuted.TLabel",
                        wraplength=355).pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.detector_installing = False
        for variable in (self.library_path, self.german, self.keep_pages, self.preferred_lang,
                         self.model, self.text_detector, self.ocr_exhaustive, self.ocr_use_gpu, self.force_text_at_edge):
            variable.trace_add("write", self._settings_edited)
        self.text_detector.trace_add("write", lambda *_: self._update_detector_hint())
        self._update_detector_hint()
        self.model.trace_add("write", self._queue_model_availability)
        self._queue_model_availability()

    def _refresh_cloud_controls(self):
        configured = self.cloud_preferences["configured"]
        self.cloud_auto.set(bool(configured and self.cloud_preferences["auto_upload"]))
        self.cloud_auto_switch.configure(state="normal" if configured and not self.cloud_setup_busy else "disabled")
        self.cloud_setup_button.configure(text="Cloud-Zugang bearbeiten …" if configured else "Cloud einrichten …",
                                          state="disabled" if self.cloud_setup_busy else "normal")
        if not configured:
            self.cloud_settings_hint.set("Nicht verbunden. Es wird nichts hochgeladen.")
        elif self.cloud_auto.get():
            self.cloud_settings_hint.set("Automatisch nach dem PDF-Export. Lokale Dateien bleiben erhalten.")
        else:
            self.cloud_settings_hint.set("Nur manuell über „Online hochladen“ in der Bibliothek.")
        self._library_selection_changed()

    def _change_cloud_auto(self):
        enabled = self.cloud_auto.get()
        try:
            self.service.set_cloud_auto(enabled)
            self.cloud_preferences = self.service.cloud_settings()
        except (OSError, ValueError, RuntimeError) as error:
            self._error(str(error))
        else:
            self.status.set("Automatische Uploads aktiviert." if enabled else "Automatische Uploads ausgeschaltet.")
        finally:
            self._refresh_cloud_controls()

    def _open_cloud_setup(self):
        if self.cloud_setup_busy or self.library_uploading:
            self.status.set("Warte, bis der Upload oder die Einrichtung beendet ist.")
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Privaten Cloud-Speicher einrichten")
        dialog.transient(self.root)
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)
        scroll = Scrollable(dialog, padding=16)
        scroll.grid(sticky="nsew")
        form = scroll.content
        section_heading(form, "Cloud-Zugang", "Nur privater Backblaze-Bucket und Supabase-Publishable-Key "
                        "(kein Admin-Schlüssel). Passwörter werden nicht in den App-Einstellungen gespeichert.")
        fields = {}
        definitions = (
            ("supabase_url", "Supabase-Projekt-URL", False),
            ("supabase_key", "Supabase Publishable Key", False),
            ("email", "Supabase-E-Mail", False),
            ("password", "Supabase-Passwort", True),
            ("bucket", "Name des privaten Backblaze-Buckets", False),
            ("key_id", "Backblaze Application Key ID", False),
            ("app_key", "Backblaze Application Key", True),
        )
        for key, label, secret in definitions:
            SelectableLabel(form, text=label).pack(anchor="w")
            entry = ttk.Entry(form, width=38, show="•" if secret else "")
            if not secret:
                entry.insert(0, self.cloud_preferences.get(key, ""))
            fields[key] = entry
            entry.pack(fill="x", pady=(0, 5))
        hint = tk.StringVar(value="Bei unverändertem Zugang können gespeicherte Passwörter und Schlüssel leer bleiben."
                           if self.cloud_preferences["configured"] else
                           "Der Zugang wird beim Speichern geprüft. Dabei werden keine PDFs hochgeladen.")
        SelectableLabel(form, textvariable=hint, style="Muted.TLabel", wraplength=410).pack(fill="x", pady=(4, 0))

        def close():
            if not self.cloud_setup_busy:
                for key in ("password", "app_key"):
                    fields[key].delete(0, "end")
                dialog.destroy()

        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.bind("<Escape>", lambda _: close())
        footer = ttk.Frame(dialog, padding=(12, 8))
        footer.grid(row=1, column=0, sticky="ew")

        def save():
            if self.cloud_setup_busy:
                return
            values = {key: fields[key].get().strip() for key, _, secret in definitions if not secret}
            password, app_key = fields["password"].get(), fields["app_key"].get()
            self.cloud_setup_busy = True
            self._refresh_cloud_controls()
            self._queue_control(save_button, state="disabled")
            self._queue_control(cancel, state="disabled")
            hint.set("Prüfe Supabase und Backblaze …")

            def succeeded(_):
                self.cloud_setup_busy = False
                close()
                self.cloud_preferences = self.service.cloud_settings()
                self._refresh_cloud_controls()
                self.library_media_revision += 1
                self.library_pending = None
                if self.current_tab == "Bibliothek":
                    self._refresh_library(force=True)
                self.status.set("Privater Cloud-Zugang gespeichert.")

            def failed(message):
                self.cloud_setup_busy = False
                hint.set(message)
                self._queue_control(save_button, state="normal")
                self._queue_control(cancel, state="normal")
                self._refresh_cloud_controls()

            self._task(lambda: self.service.save_cloud_settings(values, password, app_key), succeeded, failed)

        save_button = ttk.Button(footer, text="Prüfen und speichern", style="Accent.TButton", command=save)
        save_button.pack(side="right")
        cancel = ttk.Button(footer, text="Abbrechen", command=close)
        cancel.pack(side="right", padx=(0, 6))
        anchor = self.root.winfo_pointerxy()
        areas = work_areas(self.root)
        area = next((area for area in areas if area[0] <= anchor[0] < area[2]
                     and area[1] <= anchor[1] < area[3]), areas[0])
        px = self.root._manga_theme.px
        width = max(1, min(px(480), area[2] - area[0] - 20))
        height = max(1, min(px(600), area[3] - area[1] - 44))
        left, top = dialog_origin(anchor, (width, height), areas)
        dialog.geometry(f"{width}x{height}+{left}+{top}")
        dialog.minsize(min(360, width), min(300, height))
        dialog.grab_set()
        fields["supabase_url"].focus_set()

    def _settings_edited(self, *_):
        self.save_hint.set("Änderungen noch nicht gespeichert.")

    def _chatgpt_model_selected(self, _choice):
        self._settings_edited()

    def _queue_model_availability(self, *_):
        self.model_check_generation += 1
        generation = self.model_check_generation
        if self.model_check_pending is not None:
            self.root.after_cancel(self.model_check_pending)
            self.model_check_pending = None
        model = self._selected_model()
        if not model:
            paths = [ASSETS / "bergamot" / item for item in ("runtime.js", "runtime.wasm")]
            paths.append(ASSETS.parent / "node_modules" / "@langle" / "mt-en-de" / "manifest.json")
            message = "Basisdateien vorhanden." if all(path.is_file() for path in paths) else "Basisdateien fehlen. Setup ausführen."
            self.model_availability.set(f"Bergamot: {message}")
        elif model == chatgpt.LABEL:
            self.model_availability.set("ChatGPT: Zugang und Kontingent über „Modell testen“ prüfen.")
            if not self.chatgpt_catalog_loaded and not self.chatgpt_catalog_loading:
                self._load_chatgpt_models()
        else:
            self.model_availability.set(f"{model}: prüfe lokale Installation …")

            def check():
                self.model_check_pending = None

                def finish(installed):
                    if generation != self.model_check_generation:
                        return
                    self._update_local_model_choices(installed)
                    normalized = model if ":" in model.rsplit("/", 1)[-1] else f"{model}:latest"
                    found = model in installed or normalized in installed
                    self.model_availability.set(f"{model}: " +
                                                ("lokal installiert." if found else
                                                 "ausgewählt, noch nicht installiert. „Modell einrichten“ lädt es herunter."))

                def unavailable(_):
                    if generation == self.model_check_generation:
                        self.model_availability.set("Ollama antwortet nicht. Modellstatus nicht geprüft.")

                self._task(models.installed_models, finish, unavailable)

            self.model_check_pending = self.root.after(350, check)

    def _update_detector_hint(self):
        if self.detector_installing:
            return
        model = self.text_detector.get()
        if model == "Aus":
            self.detector_hint.set("Kein Zusatzdetektor ausgewählt.")
        elif model == koharu.LABEL:
            path = koharu.model_path(ASSETS)
            try:
                has_model = path.stat().st_size == koharu.SIZE
            except OSError:
                has_model = False
            if not has_model:
                self.detector_hint.set(f"{model}: Modell fehlt oder ist unvollständig.")
            elif find_spec("onnxruntime") is None:
                self.detector_hint.set(f"{model}: Modell vorhanden, ONNX Runtime fehlt.")
            else:
                self.detector_hint.set(f"{model}: Modell und Laufzeit vorhanden.")
        else:
            state = "Modelldatei vorhanden." if detector.model_path(ASSETS).is_file() else "Modell noch nicht eingerichtet."
            self.detector_hint.set(f"{model}: {state}")

    def _browse_library(self):
        path = filedialog.askdirectory(parent=self.root)
        if path:
            self.library_path.set(path)

    def _update_local_model_choices(self, installed=()):
        choices = [chatgpt.LABEL, "Bergamot", *LOCAL_MODEL_CHOICES]
        for name in (*installed, self.model.get()):
            try:
                local = models.validate_model(name)
            except ValueError:
                continue
            if local and local not in choices:
                choices.append(local)
        self.model_picker.set_values(choices)

    def _choose_other_local_model(self):
        name = simpledialog.askstring("Lokales Modell auswählen",
                                      "Ollama-Modellname eingeben (z. B. gemma3:4b):", parent=self.root)
        if name is None:
            return
        try:
            model = models.validate_model(name)
            if not model:
                return
        except ValueError as error:
            self._error(str(error))
            return
        self.model.set(model)
        self._update_local_model_choices(self.model_picker.choices)

    def _selected_model(self):
        value = self.model.get().strip()
        return "" if value == "Bergamot" else value

    def _selected_chatgpt_model(self):
        return self.chatgpt_model.get().strip() or chatgpt.DEFAULT_MODEL

    def _load_chatgpt_models(self):
        if self.chatgpt_catalog_loading:
            return
        self.chatgpt_catalog_loading = True
        self.chatgpt_catalog_button.configure(state="disabled")
        self.chatgpt_catalog_hint.set("Lade die Modelle deines ChatGPT-Kontos …")

        def unlock():
            self.chatgpt_catalog_loading = False
            self.chatgpt_catalog_button.configure(state="normal")

        def finished(options):
            unlock()
            self.chatgpt_catalog_loaded = True
            current = self._selected_chatgpt_model()
            choices = _chatgpt_menu_choices(options)
            key = _model_key(current)
            matching = next((model_id for model_id, name in options
                             if key in (_model_key(model_id), _model_key(name))), None)
            if matching:
                # The menu displays names; the setting always keeps the backend ID.
                model_id = next((value for value, _ in choices if value.casefold() == matching.casefold()), matching)
                self.chatgpt_model_picker.set_values(choices)
                self.chatgpt_model.set(model_id)
            else:
                self.chatgpt_model_picker.set_values(((current, current), *choices))
            self.chatgpt_catalog_hint.set(
                f"{len(choices)} Modelle mit Denkstufe Gering verfügbar."
                if matching else
                (f"{len(choices)} Modelle verfügbar. Die bisherige Auswahl wurde nicht bestätigt."
                 if choices else "Keine auswählbaren Modelle mit Denkstufe Gering gefunden."))

        def failed(message):
            unlock()
            self.chatgpt_catalog_hint.set(message)

        self._task(chatgpt.model_options, finished, failed)

    def _save_settings(self):
        try:
            auto_steps = getattr(self, "auto_steps", None)
            library = self.library_path.get().strip()
            if not library:
                raise ValueError("Bitte einen Bibliotheksordner wählen.")
            language = next((code for code, label in LANGUAGES.items() if label == self.preferred_lang.get()), "en")
            model = self._selected_model()
            self.preferences = self.service.save({"library": library, "model": model,
                                                  "chatgpt_model": self._selected_chatgpt_model(),
                                                  "ocr_exhaustive": self.ocr_exhaustive.get(),
                                                  "ocr_use_gpu": self.ocr_use_gpu.get(),
                                                  "keep_german": self.german.get(), "preferred_language": language,
                                                 "keep_pages": self.keep_pages.get(),
                                                  "force_text_at_edge": self.force_text_at_edge.get(),
                                                 "comic_detector": self.text_detector.get() == "Comic-Textdetektor",
                                                 "koharu_detector": self.text_detector.get() == koharu.LABEL,
                                                  "auto_steps": (list(STAGES) if auto_steps is None else
                                                                 [stage for stage, enabled in auto_steps.items() if enabled.get()])})
            self.save_hint.set("Gespeichert ✓")
            self.status.set("Einstellungen gespeichert.")
            return True
        except (OSError, ValueError) as error:
            self.save_hint.set("Nicht gespeichert.")
            self._error(str(error))
            return False

    def _sign_in_chatgpt(self):
        self.chatgpt_login.configure(state="disabled")
        self.model_install.configure(state="disabled")
        self.model_hint.set("Warte auf die Anmeldung im Browser …")

        def finished(_):
            self.chatgpt_login.configure(state="normal")
            self.model_install.configure(state="normal")
            self.chatgpt_catalog_loaded = False
            self.model.set(chatgpt.LABEL)
            self._save_settings()
            self.model_hint.set("Mit ChatGPT verbunden · enthaltenes Work-/Codex-Kontingent")

        def failed(message):
            self.chatgpt_login.configure(state="normal")
            self.model_install.configure(state="normal")
            self.model_hint.set(message)

        self._task(chatgpt.sign_in, finished, failed)

    def _install_model(self):
        if getattr(self, "model_removal_busy", False):
            self.status.set("Warte, bis das Modell entfernt ist.")
            return
        model = self._selected_model()
        if model == chatgpt.LABEL:
            self._sign_in_chatgpt()
            return
        if not model:
            self.model_hint.set("Bergamot wird bereits mit dem Projekt eingerichtet.")
            return
        self.model_install.configure(state="disabled")
        self.model_hint.set("Richte das lokale Modell ein …")

        def finished(_):
            self.model_install.configure(state="normal")
            if self._selected_model() != model:
                self.model_hint.set(f"{model} ist installiert. Deine aktuelle Auswahl bleibt unverändert.")
                return
            self._queue_model_availability()
            saved = self._save_settings()
            self.model_hint.set(f"{model} ist installiert." +
                                (" Auswahl gespeichert." if saved else " Auswahl nicht gespeichert."))

        def failed(error):
            self.model_install.configure(state="normal")
            self._error(error)

        def progress(text):
            self.events.put((self.model_hint.set, text))

        self._task(lambda: models.pull(model, progress), finished, failed)

    def _install_ocr_gpu(self):
        if not messagebox.askyesno("NVIDIA-GPU einrichten",
                                   "Die CUDA-Laufzeit wird einmalig heruntergeladen (ca. 1,8 GB). "
                                   "Der aktuelle OCR-Auftrag wird nicht unterbrochen.", parent=self.root):
            return
        self.ocr_gpu_install.configure(state="disabled")
        self.ocr_gpu_hint.set("NVIDIA-Laufzeit wird eingerichtet …")

        def progress(message):
            self.events.put((self.ocr_gpu_hint.set, message))

        def failed(message):
            self.ocr_gpu_install.configure(state="normal")
            self.ocr_gpu_hint.set(f"Einrichtung fehlgeschlagen: {message}")

        self._task(lambda: ocr_runtime.install(progress),
                   lambda _: self.ocr_gpu_hint.set("NVIDIA-Laufzeit eingerichtet. App bitte neu starten."),
                   failed)

    def _install_baberu(self):
        if getattr(self, "model_removal_busy", False):
            self.status.set("Warte, bis das Modell entfernt ist.")
            return
        self.ocr_baberu_install.configure(state="disabled")
        self.ocr_baberu_hint.set("Baberu wird eingerichtet …")

        def progress(message):
            self.events.put((self.ocr_baberu_hint.set, message))

        def done(message):
            self.ocr_baberu_install.configure(state="normal")
            self.ocr_baberu_hint.set(message)

        self._task(lambda: baberu.install(ASSETS, progress),
                   lambda _: done("Baberu lokal verfügbar."),
                   lambda error: done(f"Baberu konnte nicht eingerichtet werden: {error}"))

    def _update_ocr_check_hint(self):
        def finish(installed):
            if self._ocr_check_installing:
                return
            self._update_local_model_choices(installed)
            model = ocr_language.installed_checker(installed)
            self.ocr_check_hint.set(f"OCR-Sprachprüfung: {model} lokal verfügbar." if model else
                                    "OCR-Sprachprüfung noch nicht eingerichtet (Gemma 3, ca. 806 MB).")

        def unavailable(_):
            if not self._ocr_check_installing:
                self.ocr_check_hint.set("OCR-Sprachprüfung: Ollama antwortet nicht. Modellstatus nicht geprüft.")

        self._task(models.installed_models, finish, unavailable)

    def _install_ocr_check(self):
        if getattr(self, "model_removal_busy", False):
            self.status.set("Warte, bis das Modell entfernt ist.")
            return
        self._ocr_check_installing = True
        self.ocr_check_install.configure(state="disabled")
        self.ocr_check_hint.set("Richte die lokale OCR-Sprachprüfung ein …")

        def progress(message):
            self.events.put((self.ocr_check_hint.set, message))

        def install():
            available = models.ensure_server(install=True)
            model = ocr_language.installed_checker(available)
            if model is None:
                model = ocr_language.MODEL
                models.pull(model, progress)
            return model

        def done(message):
            self._ocr_check_installing = False
            self.ocr_check_install.configure(state="normal")
            self.ocr_check_hint.set(message)

        self._task(install, lambda model: done(f"OCR-Sprachprüfung: {model} lokal verfügbar."),
                   lambda error: done(f"OCR-Sprachprüfung nicht eingerichtet: {error}"))

    def _install_comic_detector(self):
        if getattr(self, "model_removal_busy", False):
            self.status.set("Warte, bis das Modell entfernt ist.")
            return
        name = self.text_detector.get()
        if name == "Aus":
            self.status.set("Wähle zuerst einen Zusatzdetektor.")
            return
        installer = koharu.install if name == koharu.LABEL else detector.install
        self.detector_installing = True
        self.detector_picker.configure(state="disabled")
        self.install_detector.configure(state="disabled")
        self.detector_hint.set(f"Richte {name} ein …")
        self.status.set(f"Richte {name} ein …")

        def progress(message):
            self.events.put((self.detector_hint.set, message))

        def unlock():
            self.detector_installing = False
            self.detector_picker.configure(state="normal")
            self.install_detector.configure(state="normal")

        def success(_):
            unlock()
            self.text_detector.set(name)
            saved = self._save_settings()
            self.detector_hint.set(f"{name}: eingerichtet." +
                                   (" Auswahl gespeichert." if saved else " Auswahl nicht gespeichert."))

        def failed(message):
            unlock()
            self.detector_hint.set(f"{name}: Einrichtung fehlgeschlagen.")
            self._error(message)

        self._task(lambda: installer(ASSETS, progress), success, failed)

    def _test_model(self):
        if getattr(self, "model_removal_busy", False):
            self.status.set("Warte, bis das Modell entfernt ist.")
            return
        model = self._selected_model()
        if not model:
            self.model_hint.set("Bergamot wird beim Windows-Setup mit einer Testübersetzung geprüft.")
            return
        if model == chatgpt.LABEL:
            name = self._selected_chatgpt_model()
            self.model_hint.set(f"Teste ChatGPT · {name} …")
            action = lambda: chatgpt.test_model(name)
        else:
            name = model
            self.model_hint.set(f"Teste {name} lokal …")
            action = lambda: models.test_model(name)

        def finished(translation):
            self.model_hint.set(f"Test erfolgreich · {name} · Beispielsatz: "
                                f"„{chatgpt.TEST_SENTENCE}“ → „{translation}“")

        self._task(action, finished, lambda error: self.model_hint.set(f"Modelltest fehlgeschlagen: {error}"))


def main():
    enable_system_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    app = Desktop(root)
    WindowGeometry(root, app.service.settings_path.with_name("desktop-window.json")).show()
    root.mainloop()


if __name__ == "__main__":
    main()
