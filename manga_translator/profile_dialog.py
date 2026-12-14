"""Edit manga-specific glossary entries and spoiler-gated source notes."""

import sqlite3
import tkinter as tk
from tkinter import filedialog, ttk

from .desktop_theme import UI_FONT, section_card
from .providers import chapter_number
from .queue_panel import ACCENT, BG, FIELD, TEXT
from .render import font_directory
from .ui_widgets import AutoScrollbar, Scrollable, SelectableLabel, copyable_tree
from .wiki import wiki_note


class ProfileDialog:
    def __init__(self, desktop, series, title):
        self.desktop = desktop
        self.series = series
        profile = desktop.service.series_profile(series)
        self.notes = profile["context"]
        self.window = tk.Toplevel(desktop.root)
        self.window.title(f"Manga-Kontext · {title}")
        self.window.configure(background=BG)
        self.window.transient(desktop.root)
        self.window.geometry("650x620")
        self.window.minsize(420, 350)
        viewport = Scrollable(self.window, padding=18)
        viewport.pack(fill="both", expand=True)
        frame = viewport.content
        SelectableLabel(frame, text="Manga-Kontext", style="Title.TLabel").pack(anchor="w")
        SelectableLabel(frame, text="Das Kontextmodell nutzt diese Notizen ab der angegebenen Kapitelnummer. "
                               "Das Glossar gilt auch für Bergamot. Änderungen gelten ab dem nächsten "
                               "Übersetzungsschritt. Für fertige Seiten die Übersetzung neu starten.",
                        wraplength=590).pack(anchor="w", pady=(2, 12))

        glossary = section_card(frame, "Glossar", "Ein Begriff pro Zeile: Original = Deutsch")
        self.glossary = tk.Text(glossary, height=4, width=20, wrap="word", highlightthickness=1,
                                borderwidth=0, padx=8, pady=7, background=FIELD, foreground=TEXT,
                                insertbackground=TEXT, highlightbackground=FIELD, highlightcolor=ACCENT,
                                font=(UI_FONT, 10))
        self.glossary.pack(fill="x")
        self.typed_terms = {item["source"]: item for item in profile["glossary"]}
        self.glossary.insert("1.0", "\n".join(f"{item['source']} = {item['target']}" for item in profile["glossary"]))

        typography = section_card(frame, "Originalschrift", "Optional: Ordner mit eigener Schrift für dieses Manga.")
        self.font_folder = tk.StringVar(value=profile.get("font_directory") or "")
        fonts = ttk.Frame(typography, style="Panel.TFrame")
        fonts.pack(fill="x")
        ttk.Entry(fonts, textvariable=self.font_folder, width=16).pack(side="left", fill="x", expand=True)
        ttk.Button(fonts, text="Ordner wählen", command=self._browse_fonts).pack(side="left", padx=(8, 0))

        notes = section_card(frame, "Kontextnotizen", "Füge einen Wiki-Link oder eine eigene Notiz hinzu.")
        self.note = ttk.Entry(notes, width=20)
        self.note.pack(fill="x", pady=(1, 6))
        actions = ttk.Frame(notes, style="Panel.TFrame")
        actions.pack(fill="x")
        SelectableLabel(actions, text="Spoilerfrei ab Kapitel", style="Panel.TLabel").pack(side="left")
        self.bound = ttk.Entry(actions, width=6)
        self.bound.pack(side="left", padx=8)
        self.add = ttk.Button(actions, text="Hinzufügen", command=self._add)
        self.add.pack(side="left")

        note_grid = ttk.Frame(notes, style="Panel.TFrame")
        note_grid.pack(fill="both", expand=True, pady=(8, 0))
        note_grid.columnconfigure(0, weight=1)
        note_grid.rowconfigure(0, weight=1)
        self.list = ttk.Treeview(note_grid, columns=("chapter", "source"), show="headings", selectmode="browse", height=3)
        self.list.heading("chapter", text="Ab Kapitel", anchor="w")
        self.list.heading("source", text="Quelle oder Notiz", anchor="w")
        self.list.column("chapter", width=90, minwidth=74, stretch=False)
        self.list.column("source", width=220, minwidth=140, stretch=True)
        self.list.grid(row=0, column=0, sticky="nsew")
        scroll = AutoScrollbar(note_grid, orient="vertical", command=self.list.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.list.configure(yscrollcommand=scroll.set)
        ttk.Button(notes, text="Ausgewählte Notiz entfernen", command=self._remove).pack(anchor="w", pady=(8, 0))

        footer = ttk.Frame(viewport, style="Card.TFrame", padding=(12, 8))
        footer.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        self.status = tk.StringVar()
        ttk.Button(footer, text="Speichern", style="Accent.TButton", command=self._save).pack(side="right")
        SelectableLabel(footer, textvariable=self.status, wraplength=355,
                        style="PanelMuted.TLabel").pack(side="left", fill="x", expand=True, padx=(0, 9))
        copyable_tree(self.list)
        self._refresh()

    def _browse_fonts(self):
        chosen = filedialog.askdirectory(parent=self.window)
        if chosen:
            self.font_folder.set(chosen)

    def _refresh(self):
        for item in self.list.get_children():
            self.list.delete(item)
        for index, note in enumerate(self.notes):
            self.list.insert("", "end", iid=str(index), values=(
                note["known_by"], note.get("source") or note["text"],
            ))

    def _add(self):
        value = self.note.get().strip()
        chapter = chapter_number(self.bound.get().strip().replace(",", "."))
        if not value or chapter is None:
            self.status.set("Bitte eine Notiz oder einen Link und die Kapitelgrenze eingeben.")
            return
        known_by = int(chapter) if chapter == chapter.to_integral_value() else float(chapter)
        if value.startswith(("https://", "http://")):
            self.add.configure(state="disabled")
            self.status.set("Lade Wiki-Artikel …")
            self.desktop._task(lambda: wiki_note(value, known_by), self._added, self._failed)
        else:
            self._added({"known_by": known_by, "text": value})

    def _added(self, note):
        if self.window.winfo_exists():
            self.add.configure(state="normal")
            self.notes.append(note)
            self.note.delete(0, "end")
            self.status.set("Notiz hinzugefügt. Prüfe bei Wiki-Quellen die Kapitelgrenze vor dem Speichern.")
            self._refresh()

    def _failed(self, message):
        if self.window.winfo_exists():
            self.add.configure(state="normal")
            self.status.set(message)

    def _remove(self):
        selection = self.list.selection()
        if selection:
            del self.notes[int(selection[0])]
            self._refresh()

    def _save(self):
        glossary = []
        for line in self.glossary.get("1.0", "end").splitlines():
            if not line.strip():
                continue
            original, split, target = line.partition("=")
            if not split or not original.strip() or not target.strip():
                self.status.set("Glossareinträge brauchen das Format Original = Deutsch.")
                return
            glossary.append({**self.typed_terms.get(original.strip(), {}),
                             "source": original.strip(), "target": target.strip()})
        try:
            folder = font_directory(self.font_folder.get().strip())
            self.desktop.service.save_series_profile(self.series, {"glossary": glossary, "context": self.notes,
                                                                   "font_directory": folder})
        except (OSError, ValueError, sqlite3.Error) as error:
            self.status.set(str(error))
        else:
            self.window.destroy()
            self.desktop.status.set("Manga-Kontext gespeichert. Gilt ab dem nächsten Übersetzungsschritt.")
