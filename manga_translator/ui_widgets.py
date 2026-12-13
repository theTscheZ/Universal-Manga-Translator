"""Small shared Tk widgets for scrollable forms and copyable display text."""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk


def _contains(parent, widget):
    while widget is not None:
        if widget is parent:
            return True
        widget = getattr(widget, "master", None)
    return False


def popup_menu(parent):
    """Use system menu paint on Windows, including its font and accessibility colors."""
    return tk.Menu(parent, tearoff=False)


def post_popup(menu, x, y):
    """Let Tk own the popup grab until dismissal; dispose of a one-use menu."""
    queued = False

    def dispose():
        if menu.winfo_exists():
            menu.destroy()

    def queue_dispose(_event=None):
        nonlocal queued
        if not queued:
            queued = True
            menu.master.after_idle(dispose)

    menu.bind("<Unmap>", queue_dispose, add="+")
    try:
        menu.tk_popup(x, y)
    except tk.TclError:
        dispose()
        raise
    if not menu.winfo_ismapped():
        # On Windows the native popup may already be dismissed on return.
        queue_dispose()


class Choice(ttk.Button):
    """A compact, left-aligned menu button with no editable/selectable caption."""

    def __init__(self, parent, *, variable=None, values=(), on_select=None, placeholder="Auswählen",
                 max_chars=34, extra=()):
        self.variable = variable if variable is not None else tk.StringVar(master=parent)
        self.on_select = on_select
        self.placeholder = placeholder
        self.max_chars = max_chars
        self.extra = extra
        self.choices = {}
        self.caption = tk.StringVar(master=parent)
        super().__init__(parent, textvariable=self.caption, style="Choice.TButton", command=self._open)
        self._trace = self.variable.trace_add("write", self._show_value)
        self.bind("<Destroy>", self._forget_trace, add="+")
        for key in ("<Return>", "<Alt-Down>", "<F4>"):
            self.bind(key, self._open_key)
        self.set_values(values)

    def set_values(self, values):
        choices = {}
        for item in values:
            key, label = item if isinstance(item, (tuple, list)) else (item, item)
            choices.setdefault(str(key), str(label))
        self.choices = choices
        self._show_value()

    def set(self, value):
        self.variable.set(str(value))

    def _show_value(self, *_):
        value = self.variable.get()
        label = self.choices.get(value, value) or self.placeholder
        if len(label) > self.max_chars:
            label = label[:self.max_chars - 1].rstrip() + "…"
        self.caption.set(f"{label}  ▾")

    def _forget_trace(self, _event):
        self.variable.trace_remove("write", self._trace)

    def _select(self, value):
        if value in self.choices:
            self.set(value)
            if self.on_select:
                self.on_select(value)

    def _open_key(self, _event):
        self.invoke()  # Respects the native disabled state.
        return "break"

    def _open(self):
        if not (self.choices or self.extra):
            return
        menu = popup_menu(self)
        entries = tuple(self.choices.items())

        def fill(widget, batch):
            for value, label in batch:
                widget.add_command(label=label, command=lambda value=value: self._select(value))

        if len(entries) > 32:
            # Long chapter/page lists stay navigable without a popup taller than the display.
            for start in range(0, len(entries), 24):
                submenu = popup_menu(menu)
                fill(submenu, entries[start:start + 24])
                menu.add_cascade(label=f"{start + 1}–{min(start + 24, len(entries))}", menu=submenu)
        else:
            fill(menu, entries)
        if self.extra and entries:
            menu.add_separator()
        for label, action in self.extra:
            menu.add_command(label=label, command=action)
        post_popup(menu, self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())


class AutoScrollbar(ttk.Scrollbar):
    """Keep scrollbar space only while the widget can actually scroll."""

    def set(self, first, last):
        needed = float(first) > 1e-6 or float(last) < 1 - 1e-6
        if needed and not self.winfo_manager():
            self.grid()
        elif not needed and self.winfo_manager():
            self.grid_remove()
        super().set(first, last)


class Scrollable(ttk.Frame):
    """Canvas viewport with scrollbars; the body still expands when space is available."""

    def __init__(self, parent, *, padding=0):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        style = ttk.Style(self)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0,
                                background=style.lookup("TFrame", "background"),
                                yscrollincrement=18, xscrollincrement=18)
        vertical = AutoScrollbar(self, orient="vertical", command=self.canvas.yview)
        horizontal = AutoScrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.content = ttk.Frame(self.canvas, padding=padding)
        self._window = self.canvas.create_window(0, 0, window=self.content, anchor="nw")
        self._pending = False
        self._extent = None
        self.canvas.bind("<Configure>", self.refresh)
        self.content.bind("<Configure>", self.refresh)
        # Descendant layout may change even if the embedded frame already fills the viewport.
        toplevel = self.winfo_toplevel()
        toplevel.bind("<Configure>", self._child_layout, add="+")
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            toplevel.bind(sequence, self._wheel, add="+")
        toplevel.bind("<FocusIn>", self._reveal_focus, add="+")
        self.refresh()

    def _child_layout(self, event):
        if _contains(self.content, event.widget):
            self.refresh()

    def refresh(self, _event=None):
        if not self._pending:
            self._pending = True
            self.after_idle(self._layout)

    def _layout(self):
        self._pending = False
        width = max(self.canvas.winfo_width(), self.content.winfo_reqwidth())
        height = max(self.canvas.winfo_height(), self.content.winfo_reqheight())
        if (width, height) != tuple(int(float(self.canvas.itemcget(self._window, option)))
                                    for option in ("width", "height")):
            self.canvas.itemconfigure(self._window, width=width, height=height)
        extent = (width, height)
        if extent != self._extent:
            self._extent = extent
            self.canvas.configure(scrollregion=(0, 0, width, height))

    def _wheel(self, event):
        if not _contains(self, event.widget):
            return
        if event.state & 0x0001:
            view = self.canvas.xview
        else:
            if isinstance(event.widget, (ttk.Treeview, tk.Text, tk.Listbox)):
                # Preserve native wheel scrolling inside tables and editable text fields.
                if event.widget.yview() != (0.0, 1.0):
                    return
            view = self.canvas.yview
        if view() == (0.0, 1.0):
            return
        if event.num in (4, 5):
            units = -3 if event.num == 4 else 3
        elif event.delta:
            units = -3 * (int(event.delta / 120) or (1 if event.delta > 0 else -1))
        else:
            return
        view("scroll", units, "units")

    def _reveal_focus(self, event):
        widget = event.widget
        if (not _contains(self.content, widget) or isinstance(widget, SelectableLabel)
                or not widget.winfo_viewable()):
            return
        for axis in ("x", "y"):
            coordinate = getattr(widget, f"winfo_root{axis}")() - getattr(self.canvas, f"winfo_root{axis}")()
            size = widget.winfo_width() if axis == "x" else widget.winfo_height()
            available = self.canvas.winfo_width() if axis == "x" else self.canvas.winfo_height()
            if 0 <= coordinate and coordinate + size <= available:
                continue
            extent = self.content.winfo_width() if axis == "x" else self.content.winfo_height()
            view = getattr(self.canvas, f"{axis}view")
            if extent > available and size < available:
                start = view()[0] * extent
                target = start + (coordinate if coordinate < 0 else coordinate + size - available)
                view("moveto", max(0, target) / extent)


class SelectableLabel(tk.Text):
    """A read-only, auto-sizing text widget styled like the label it replaces."""

    def __init__(self, parent, *, text="", textvariable=None, style="TLabel", font=None,
                 wraplength=0, justify="left", fixed_lines=None, columns=1):
        styles = ttk.Style(parent)
        descriptor = font or styles.lookup(style, "font") or "TkDefaultFont"
        self._font = tkfont.Font(root=parent, font=descriptor)
        super().__init__(parent, height=fixed_lines or 1, width=columns, wrap="word", borderwidth=0,
                         highlightthickness=0,
                         padx=0, pady=0, background=styles.lookup(style, "background"),
                         foreground=styles.lookup(style, "foreground"),
                         selectbackground="#30445a", selectforeground="#ffffff",
                         font=self._font, cursor="xterm", exportselection=False,
                         takefocus=False, undo=False, state="disabled")
        self._text = None
        self._fixed_lines = fixed_lines
        self._wraplength = wraplength or 790
        self._variable = textvariable
        self._measure_pending = False
        self.tag_configure("label", justify=justify)
        if not fixed_lines:
            self.bind("<Configure>", self._queue_measure)
            self.bind("<Map>", self._queue_measure)
        self.bind("<Button-3>", self._copy_menu)
        self._trace = None
        if textvariable is not None:
            self._trace = textvariable.trace_add("write", self._updated)
            self.bind("<Destroy>", self._remove_trace, add="+")
        self._set_text(textvariable.get() if textvariable is not None else text)

    def _updated(self, *_):
        self._set_text(self._variable.get())

    def _remove_trace(self, _event):
        if self._trace is not None:
            self._variable.trace_remove("write", self._trace)
            self._trace = None

    def _set_text(self, text):
        if text != self._text:
            self._text = text
            self.configure(state="normal")
            if not self._fixed_lines:
                pixels = min(self._wraplength, max(map(self._font.measure, text.splitlines() or [""])))
                digit = max(1, self._font.measure("0"))
                self.configure(width=max(1, (pixels + digit - 1) // digit))
            self.delete("1.0", "end")
            self.insert("1.0", text, "label")
            self.configure(state="disabled")
            if not self._fixed_lines:
                self._queue_measure()

    def _queue_measure(self, _event=None):
        if not self._measure_pending:
            self._measure_pending = True
            self.after_idle(self._measure)

    def _measure(self):
        self._measure_pending = False
        if self.winfo_exists():
            count = self.tk.call(self._w, "count", "-update", "-displaylines", "1.0", "end")
            height = max(1, int(count))
            if int(self.cget("height")) != height:
                self.configure(height=height)

    def _copy_menu(self, event):
        menu = popup_menu(self)
        menu.add_command(label="Markierung kopieren", command=lambda: self.event_generate("<<Copy>>"),
                         state="normal" if self.tag_ranges("sel") else "disabled")
        menu.add_command(label="Ganzen Text kopieren", command=lambda: _copy(self, self._text))
        post_popup(menu, event.x_root, event.y_root)
        return "break"


def show_message(parent, title, text):
    window = tk.Toplevel(parent)
    window.title(title)
    window.transient(parent)
    window.protocol("WM_DELETE_WINDOW", window.destroy)
    width = min(540, max(240, parent.winfo_screenwidth() - 70))
    height = min(280, max(155, parent.winfo_screenheight() - 100))
    window.geometry(f"{width}x{height}")
    frame = ttk.Frame(window, padding=12)
    frame.pack(fill="both", expand=True)
    button = ttk.Button(frame, text="OK", command=window.destroy)
    button.pack(side="bottom", anchor="e", pady=(8, 0))
    view = Scrollable(frame)
    view.pack(fill="both", expand=True)
    SelectableLabel(view.content, text=text, wraplength=width - 55).pack(fill="x", anchor="w")
    window.bind("<Escape>", lambda _: window.destroy())
    window.wait_visibility()
    window.grab_set()
    button.focus_set()
    window.wait_window()


def _copy(widget, text):
    widget.clipboard_clear()
    widget.clipboard_append(text)


def copyable_tree(tree, *, cell_menu=True):
    """Keep row selection for app actions; allow marking actual text from a cell."""

    def display(text):
        window = tk.Toplevel(tree)
        window.title("Zelltext")
        window.transient(tree.winfo_toplevel())
        window.geometry("600x175")
        panel = ttk.Frame(window, padding=10)
        panel.pack(fill="both", expand=True)
        field = tk.Text(panel, height=5, width=1, wrap="word", exportselection=False)
        scroll = ttk.Scrollbar(panel, orient="vertical", command=field.yview)
        field.configure(yscrollcommand=scroll.set)
        field.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        field.insert("1.0", text)
        field.configure(state="disabled")
        field.focus_set()
        window.bind("<Escape>", lambda _: window.destroy())

    def rows():
        return "\n".join("\t".join(str(value) for value in tree.item(item, "values"))
                         for item in tree.selection())

    def keyboard_copy(_event):
        if tree.selection():
            _copy(tree, rows())
        return "break"

    def menu_for_cell(event):
        row = tree.identify_row(event.y)
        column = tree.identify_column(event.x)
        if not row or not column or column == "#0":
            return
        text = str(tree.set(row, column))
        menu = popup_menu(tree)
        menu.add_command(label="Zelltext markieren …", command=lambda: display(text))
        menu.add_command(label="Zelle kopieren", command=lambda: _copy(tree, text))
        menu.add_command(label="Ausgewählte Zeilen kopieren", command=lambda: _copy(tree, rows()),
                         state="normal" if tree.selection() else "disabled")
        post_popup(menu, event.x_root, event.y_root)
        return "break"

    if cell_menu:
        tree.bind("<Button-3>", menu_for_cell, add="+")
    tree.bind("<<Copy>>", keyboard_copy, add="+")


class ColumnWidths:
    """Size a flat table from rendered cell text, with per-column manual overrides."""

    def __init__(self, tree):
        self.tree = tree
        self.image_column = None
        self.heading_samples = {}
        self.manual = set()
        self.natural = {}
        self.rows = None
        self.pressed = None
        self.pending = None
        tree.bind("<ButtonPress-1>", self._press, add="+")
        tree.bind("<ButtonRelease-1>", self._release, add="+")
        tree.bind("<Double-Button-1>", self._double, add="+")
        tree.bind("<Destroy>", self._destroy, add="+")
        self.set_rows([], changed=True)

    def set_rows(self, rows, *, changed):
        if changed:
            self.rows = rows
            self._schedule()

    def _schedule(self):
        if self.pending is None and self.rows is not None and self.pressed is None:
            self.pending = self.tree.after_idle(self._fit)

    def _fit(self):
        self.pending = None
        if self.pressed is not None:
            return
        tree = self.tree
        style = ttk.Style(tree)
        name = tree.cget("style") or "Treeview"
        body_font = style.lookup(name, "font") or "TkDefaultFont"
        head_font = style.lookup(f"{name}.Heading", "font") or "TkHeadingFont"
        pad = tree.winfo_toplevel()._manga_theme.px(22)
        columns = tuple(tree["columns"])
        widths = [int(tree.tk.call("font", "measure", head_font,
                                   self.heading_samples.get(column) or tree.heading(column, "text")))
                  for column in columns]
        measured = {}
        for _, values in self.rows:
            for index, value in enumerate(values):
                if index >= len(columns):
                    break
                label = str(value)
                if label not in measured:
                    measured[label] = max((int(tree.tk.call("font", "measure", body_font, line))
                                           for line in label.split("\n")), default=0)
                widths[index] = max(widths[index], measured[label])
        self.rows = None
        self.natural = {column: width + pad for column, width in zip(columns, widths)}
        if self.image_column:
            width, column = self.image_column
            self.natural[column] = width
        for column in self.natural:
            if column not in self.manual:
                self._apply(column)

    def _apply(self, column):
        width = self.natural.get(column)
        if width is not None and self.tree.column(column, "width") != width:
            self.tree.column(column, width=width)

    def _separator(self, event):
        tree = self.tree
        if tree.identify_region(event.x, event.y) == "separator":
            index = tree.identify_column(event.x)
            return "#0" if index == "#0" else str(tree.column(index, "id"))
        return None

    def _press(self, event):
        if column := self._separator(event):
            self.pressed = (column, self.tree.column(column, "width"))

    def _release(self, _event):
        if self.pressed:
            column, before = self.pressed
            if self.tree.column(column, "width") != before:
                self.manual.add(column)
            self.pressed = None
            self._schedule()

    def _double(self, event):
        if column := self._separator(event):
            self.manual.discard(column)
            self.pressed = None
            self._apply(column)
            self._schedule()
            return "break"
        return None

    def _destroy(self, _event):
        if self.pending is not None:
            self.tree.after_cancel(self.pending)
            self.pending = None
