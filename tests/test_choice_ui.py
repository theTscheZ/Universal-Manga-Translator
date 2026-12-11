from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from manga_translator.desktop import Desktop
from manga_translator.desktop_service import DesktopService
from manga_translator.ui_widgets import Choice


class ChoiceTests(TestCase):
    def make_root(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(root.destroy)
        self.addCleanup(lambda: [root.tk.call("after", "cancel", cb)
                                 for cb in root.tk.call("after", "info")])
        return root

    def test_popup_uses_commands_without_radio_marks_and_choice_is_immediate(self):
        import tkinter as tk
        from tkinter import ttk

        root = self.make_root()
        choice_id = tk.StringVar(root, "b")
        selected = []
        widget = Choice(root, variable=choice_id,
                        values=(("a", "Alpha"), ("b", "Beta"), ("b", "Duplicate")),
                        on_select=lambda value: selected.append((value, choice_id.get(), widget.caption.get())))
        widget.pack()
        root.update()
        self.assertIsInstance(widget, ttk.Button)
        self.assertNotIsInstance(widget, (ttk.Entry, ttk.Combobox))
        self.assertEqual(widget.caption.get(), "Beta  ▾")
        with patch("manga_translator.ui_widgets.post_popup") as popup:
            widget.invoke()
        menu = popup.call_args.args[0]
        self.assertEqual(menu.index("end"), 1)
        self.assertEqual([menu.type(i) for i in range(2)], ["command", "command"])
        menu.invoke("Alpha")
        self.assertEqual(selected, [("a", "a", "Alpha  ▾")])
        self.assertEqual(choice_id.get(), "a")

    def test_settings_choices_are_compact_and_switching_model_does_not_install_it(self):
        root = self.make_root()
        root.geometry("1220x780")
        with TemporaryDirectory() as work:
            app = Desktop(root, DesktopService(Path(work) / "queue.sqlite3"))
            app.show("Einstellungen")
            root.update()
            for widget in (app.model_picker, app.chatgpt_model_picker, app.detector_picker):
                self.assertIsInstance(widget, Choice)
                self.assertLess(widget.winfo_width() * 2, widget.master.winfo_width())
                self.assertEqual(widget.pack_info()["expand"], 0)
            with patch("manga_translator.desktop.models.pull") as install:
                app.model_picker._select("gemma3:4b")
                self.assertEqual(app.model.get(), "gemma3:4b")
                self.assertIn("gemma3:4b", app.model_picker.caption.get())
                self.assertIn("noch nicht gespeichert", app.save_hint.get())
                install.assert_not_called()
