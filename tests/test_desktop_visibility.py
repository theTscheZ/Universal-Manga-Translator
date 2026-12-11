from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from manga_translator.desktop import Desktop
from manga_translator.desktop_service import DesktopService


class DesktopVisibilityTests(TestCase):
    def test_only_active_screen_is_painted_and_inputs_survive_switching(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(root.destroy)
        with TemporaryDirectory() as work:
            app = Desktop(root, DesktopService(Path(work) / "queue.sqlite3"))
            app.query.set("Manga-Suche bleibt erhalten")
            for screen in ("Entdecken", "Einstellungen", "Warteschlange", "Entdecken"):
                app.show(screen)
                root.update()
                self.assertEqual([name for name, view in app.tabs.items() if view.winfo_ismapped()], [screen])
            self.assertEqual(app.query.get(), "Manga-Suche bleibt erhalten")
            for callback in root.tk.call("after", "info"):
                root.tk.call("after", "cancel", callback)
