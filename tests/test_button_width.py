"""Measure actual button geometry when a native Tk display is available."""

from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import font, ttk
from unittest import TestCase

from manga_translator.desktop import Desktop
from manga_translator.desktop_service import DesktopService


class ButtonWidthTests(TestCase):
    def make_desktop(self, scaling):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display not available: {exc}")
        root.tk.call("tk", "scaling", scaling)
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        def close():
            for pending in root.tk.splitlist(root.tk.call("after", "info")):
                root.after_cancel(pending)
            root.destroy()

        self.addCleanup(close)
        return root, Desktop(root, DesktopService(Path(temporary.name) / "job.db"))

    def check_buttons(self, root, parent):
        for widget in parent.winfo_children():
            if not widget.winfo_ismapped():
                continue
            if isinstance(widget, ttk.Button):
                variable = widget.cget("textvariable")
                caption = widget.getvar(variable) if variable else widget.cget("text")
                style = widget.cget("style") or "TButton"
                label_font = font.Font(root=root, font=ttk.Style(root).lookup(style, "font"))
                self.assertGreaterEqual(widget.winfo_width(), label_font.measure(caption), caption)
                self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth(), caption)
            self.check_buttons(root, widget)

    def verify_tabs(self, scaling):
        root, app = self.make_desktop(scaling)
        for width in (1250, 740):
            root.geometry(f"{width}x700")
            for tab in app.tabs:
                with self.subTest(width=width, tab=tab):
                    app.show(tab)
                    if tab == "Warteschlange":
                        app.queue_primary.configure(text="Letzten Auftrag fortsetzen")
                    root.update()
                    self.check_buttons(root, root)

    def test_normal_dpi(self):
        self.verify_tabs(96 / 72)

    def test_high_dpi(self):
        self.verify_tabs(144 / 72)
