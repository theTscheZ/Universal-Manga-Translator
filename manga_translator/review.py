"""Chapter-wide review of saved OCR and lettering in the comparison window."""
import json
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from .comparison import _text_spots, load_page
from .corrections import effective, preview, revision
from .desktop_service import DesktopService
from .jobs import Queue


def catalogue(database, identifier, numbers):
    with Queue(database) as queue:
        job = queue.get(identifier)
        drafts = queue.drafts(identifier)
        items = {}
        for row in queue.pages(identifier):
            number = row["number"]
            if number not in numbers or not row["analysis"]:
                continue
            analysis = json.loads(row["analysis"])
            result = json.loads(row["result"] or "{}")
            draft = drafts.get(number, {})
            version = revision(job, row, draft)
            current, saved = effective(analysis, draft)
            targets = iter(saved.get("translations", []))
            raw = {i: next(targets, "") for i, r in enumerate(current["regions"]) if r["status"] == "offen"}
            for spot in _text_spots(analysis, draft, result):
                index = spot.number - 1
                edit = draft.get("corrections", {}).get(str(index), {})
                items[number, index] = (spot, version, raw.get(index, ""), edit, number in drafts)
    return items


class Review(tk.Toplevel):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.title("Kapitelkontrolle")
        self.transient(view.winfo_toplevel())
        self.geometry(f"{min(1120, self.winfo_screenwidth()-60)}x{min(740, self.winfo_screenheight()-100)}")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.grab_set()
        self.current = self.initial = self.page = self.proof = self.drag = None
        self.items = {}
        self.request = 0
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        left = ttk.Frame(self, padding=12)
        left.grid(row=0, column=0, sticky="ns")
        self.search = tk.StringVar()
        self.filter = tk.StringVar(value="Alle")
        ttk.Label(left, text="Im Kapitel suchen").pack(anchor="w")
        ttk.Entry(left, textvariable=self.search).pack(fill="x", pady=5)
        ttk.Combobox(left, state="readonly", textvariable=self.filter,
                     values=("Alle", "Prüfen", "Eingesetzt", "Bearbeitet")).pack(fill="x")
        self.count = ttk.Label(left)
        self.count.pack(anchor="w", pady=6)
        scroll = ttk.Scrollbar(left)
        scroll.pack(side="right", fill="y")
        self.listing = tk.Listbox(left, width=34, exportselection=False, yscrollcommand=scroll.set)
        self.listing.pack(fill="both", expand=True)
        scroll.config(command=self.listing.yview)
        self.listing.bind("<<ListboxSelect>>", self.pick)
        for variable in (self.search, self.filter):
            variable.trace_add("write", self.refresh)
        right = ttk.Frame(self, padding=12)
        right.grid(row=0, column=1, sticky="nsew")
        self.note = ttk.Label(right, text="Textstellen werden geladen …", wraplength=670)
        self.note.pack(anchor="w")
        self.caption = ttk.Label(right)
        self.caption.pack(anchor="w", pady=6)
        self.canvas = tk.Canvas(right, bg="#23262d", width=400, height=100, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<ButtonPress-1>", self.start)
        self.canvas.bind("<ButtonRelease-1>", self.finish)
        ttk.Label(right, text="Links den Rahmen um den gesamten Text ziehen. Nur für helle, freie Flächen.",
                  wraplength=590).pack(anchor="w", pady=5)
        self.fields = []
        for label in ("Originaltext (OCR)", "Deutsche Fassung"):
            ttk.Label(right, text=label).pack(anchor="w")
            field = tk.Text(right, wrap="word", height=3, width=48, font="TkDefaultFont", undo=True)
            field.pack(fill="x", pady=4)
            self.fields.append(field)
            field.bind("<<Modified>>", self.modified)
        self.keep = tk.BooleanVar()
        self.keep.trace_add("write", self.invalidate)
        ttk.Checkbutton(right, variable=self.keep, text="Original im Bild beibehalten").pack(anchor="w")
        self.force_edge = tk.BooleanVar(value=DesktopService(view.database).settings().get("force_text_at_edge", False))
        self.force_edge.trace_add("write", self.invalidate)
        ttk.Checkbutton(right, variable=self.force_edge,
                        text="Randersetzung und engeren Satz auf der ganzen Seite versuchen").pack(anchor="w")
        bar = ttk.Frame(right)
        bar.pack(fill="x", pady=(8, 0))
        self.undo = ttk.Button(bar, text="Automatik wiederherstellen", command=lambda: self.check(True))
        self.undo.pack(side="left")
        self.apply = ttk.Button(bar, text="Lokal neu setzen", command=self.save, state="disabled")
        self.apply.pack(side="right")
        ttk.Button(bar, text="Vorschau", command=self.check).pack(side="right", padx=6)
        self.undo.configure(state="disabled")
        view.task(lambda: catalogue(view.database, view.identifier, view.numbers), self.ready, self.error)

    def modified(self, event):
        if event.widget.edit_modified():
            event.widget.edit_modified(False)
            self.invalidate()

    def invalidate(self, *_):
        if self.current and (not self.proof or self.change() != {k: v for k, v in self.proof[0].items()
                                                               if k != "reset"}):
            self.request += 1
            if self.proof:
                self.proof = None
                self.apply.configure(state="disabled")
                self.error("Geändert · Bitte die Vorschau erneut erstellen.")
                self.draw()

    def error(self, message):
        if self.winfo_exists():
            self.note.configure(text=message)

    def ready(self, items):
        if not self.winfo_exists():
            return
        self.items = items
        view = self.view
        index = view.page.spots[view.highlight].number-1 if view.highlight is not None else 0
        self.refresh()
        preferred = (view.page.number, index)
        if preferred not in self.keys:
            preferred = next((k for k in self.keys if k[0] == view.page.number), None)
        if self.keys:
            self.choose(preferred or self.keys[0])
        else:
            self.error("Keine gespeicherten Textstellen gefunden.")

    def refresh(self, *_):
        self.keys = []
        self.listing.delete(0, "end")
        for key, (spot, _, target, edit, _) in self.items.items():
            if self.search.get().casefold() not in (spot.original+" "+target).casefold():
                continue
            warning = (not spot.placed or "Rand" in spot.status or "übermalt" in spot.status) and not edit.get("keep")
            if not {"Alle": True, "Prüfen": warning, "Eingesetzt": spot.placed, "Bearbeitet": bool(edit)}[self.filter.get()]:
                continue
            symbol = "!" if warning else "✓"
            self.keys.append(key)
            self.listing.insert("end", f"{key[0]:02}.{spot.number:02} {symbol}  {' '.join(spot.original.split())[:30]}")
        self.count.configure(text=f"{len(self.keys)} von {len(self.items)} Textstellen")
        self.mark()

    def mark(self):
        self.listing.selection_clear(0, "end")
        if self.current in self.keys:
            i = self.keys.index(self.current)
            self.listing.selection_set(i)
            self.listing.see(i)

    def discard(self):
        return not self.initial or self.change() == self.initial or messagebox.askyesno(
            "Ungespeicherte Änderung", "Änderung verwerfen?", parent=self, default="no")

    def close(self):
        if self.discard():
            self.destroy()

    def pick(self, _):
        if selection := self.listing.curselection():
            key = self.keys[selection[0]]
            if key != self.current and self.discard():
                self.choose(key)
            else:
                self.mark()

    def choose(self, key):
        self.request += 1
        self.current = key
        self.mark()
        self.proof = self.drag = None
        self.apply.configure(state="disabled")
        spot, _, target, edit, available = self.items[key]
        self.undo.configure(state="normal" if edit else "disabled")
        self.keep.set(edit.get("keep", False))
        self.box = list(spot.box)
        for field, value in zip(self.fields, (spot.original, edit.get("target", target))):
            field.delete("1.0", "end")
            field.insert("1.0", value)
            field.edit_reset()
            field.edit_modified(False)
        self.initial = self.change()
        self.error(f"Seite {key[0]} · Text {spot.number} · {spot.status}" if available else "Übersetzung fehlt.")
        if self.page and self.page.number == key[0]:
            self.draw()
            return
        self.page = None
        self.canvas.delete("all")

        def loaded(page):
            if self.winfo_exists() and self.current[0] == page.number:
                self.page = page
                self.draw()
        self.view.task(lambda: load_page(self.view.database, self.view.identifier, key[0]), loaded, self.error)

    def draw(self, *_):
        if not self.page:
            return
        canvas = self.canvas
        canvas.delete("all")
        image = self.page.original
        x, y, w, h = self.items[self.current][0].box
        pad = max(50, min(w, h)//2)
        a, b = max(0, x-pad), max(0, y-pad)
        rect = a, b, min(image.width, x+w+pad), min(image.height, y+h+pad)
        half, height = canvas.winfo_width()//2, canvas.winfo_height()
        scale = max(.01, min((half-6)/(rect[2]-a), height/(rect[3]-b)))
        size = max(1, round((rect[2]-a)*scale)), max(1, round((rect[3]-b)*scale))
        left, top = (half-size[0])//2, (height-size[1])//2
        self.geometry_data = left, top, a, b, scale, size
        self.photos = []
        self.caption.configure(text="Original   /   " + ("Vorschau" if self.proof else
                               "Gespeicherte Seite" if self.page.german else "Noch kein Seitenbild"))
        for i, img in enumerate((image, self.proof[1] if self.proof else self.page.german)):
            if img:
                photo = ImageTk.PhotoImage(img.crop(rect).resize(size, Image.Resampling.LANCZOS))
                self.photos.append(photo)
                canvas.create_image(left+i*half, top, image=photo, anchor="nw")
        x, y, w, h = self.box
        canvas.create_rectangle(left+(x-a)*scale, top+(y-b)*scale, left+(x+w-a)*scale,
                                top+(y+h-b)*scale, outline="#00b6bf", width=2)

    def point(self, event):
        left, top, a, b, scale, (w, h) = self.geometry_data
        if left <= event.x <= left+w and top <= event.y <= top+h:
            return a+round((event.x-left)/scale), b+round((event.y-top)/scale)

    def start(self, event):
        if self.page:
            self.drag = self.point(event)

    def finish(self, event):
        if self.drag and (end := self.point(event)):
            (x, y), (a, b) = self.drag, end
            if min(abs(a-x), abs(b-y)) >= 8:
                self.box = [min(x, a), min(y, b), abs(a-x), abs(b-y)]
                self.invalidate()
                self.draw()
        self.drag = None

    def change(self):
        return dict(index=self.current[1], revision=self.items[self.current][1], box=self.box,
                    source=self.fields[0].get("1.0", "end-1c"), target=self.fields[1].get("1.0", "end-1c"),
                    keep=self.keep.get(), force_text_at_edge=self.force_edge.get())

    def check(self, reset=False):
        if not self.page or not self.items[self.current][4]:
            return
        self.request += 1
        request = self.request
        key, state = self.current, self.change()
        change = dict(state, reset=reset)
        self.proof = None
        self.draw()
        self.apply.configure(state="disabled")
        self.error("Vorschau wird gesetzt …")

        def show(result):
            if self.winfo_exists() and self.request == request and self.change() == state:
                image, record = result
                self.proof = change, image
                self.apply.configure(state="normal")
                self.error(("Automatik wiederherstellen" if reset else "Vorschau") +
                           f" · Seite {key[0]} · {record['status']} · Bitte Bild rechts prüfen.")
                self.draw()
        def failed(message):
            if self.request == request:
                self.error(message)

        self.view.task(lambda: preview(self.view.database, self.view.identifier, key[0], change), show, failed)

    def save(self):
        if not self.proof or dict(self.change(), reset=self.proof[0]["reset"]) != self.proof[0]:
            self.error("Bitte die Vorschau für die aktuellen Änderungen erneut erstellen.")
            return
        if self.view.replay(self.view.identifier, "render", self.current[0], self.proof[0]):
            self.destroy()
