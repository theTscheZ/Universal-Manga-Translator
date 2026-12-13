"""Both native chapter tables share view-only, stable header ordering."""

from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest import TestCase
from unittest.mock import patch

from manga_translator.desktop import Desktop
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue, job_settings
from manga_translator.table_order import sorted_ids


class TableOrderTests(TestCase):
    def test_numeric_chapters_and_missing_values(self):
        rows = [("1", ("10",)), ("2", ("2.5",)), ("3", ("2",)), ("4", ("—",)),
                ("5", ("Bonus",)), ("6", ("2",))]
        self.assertEqual(sorted_ids(rows, 0, "chapter", False, {}), ("3", "6", "2", "1", "5", "4"))
        self.assertEqual(sorted_ids(rows, 0, "chapter", True, {}), ("1", "2", "3", "6", "5", "4"))

    def test_timestamp_not_display_string_and_missing_values_last(self):
        rows = [("1", ("31.01.2026 10:00",)), ("2", ("01.02.2026 10:00",)), ("3", ("—",))]
        jobs = {1: {"started_ns": 10}, 2: {"started_ns": 20}}
        self.assertEqual(sorted_ids(rows, 0, "started", False, jobs), ("1", "2", "3"))
        self.assertEqual(sorted_ids(rows, 0, "started", True, jobs), ("2", "1", "3"))

    def test_text_compares_case_insensitively(self):
        rows = [("1", ("Zephyr",)), ("2", ("äpfel",)), ("3", ("Bio",)), ("4", ("ÄPFEL",))]
        self.assertEqual(sorted_ids(rows, 0, "series", False, {}), ("2", "4", "3", "1"))


class TableOrderTkTests(TestCase):
    def test_queue_header_toggles_preserves_preview_and_does_not_change_next_job(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))

        def close():
            for callback in root.tk.splitlist(root.tk.call("after", "info")):
                root.after_cancel(callback)
            root.destroy()

        self.addCleanup(close)
        with TemporaryDirectory() as work, patch("manga_translator.desktop.models.installed_models", return_value=[]):
            folder = Path(work)
            service = DesktopService(folder / "jobs.db")
            with Queue(service.queue) as queue:
                ids = tuple(str(queue.add(f"part{part}.cbz", folder / f"out{part}", job_settings(
                    catalog={"manga": "Example", "chapter_number": part}))) for part in ("10", "2", "3.5"))
            app = Desktop(root, service)
            root.geometry("1220x780+5+5")
            app.show("Warteschlange")
            root.update()
            tree = app.queue_tree
            self.assertEqual(tree.get_children(), ids)

            def click(column, time):
                x, y, w, h = tree.bbox(tree.get_children()[0], column)
                point = x + w // 2, y // 2
                self.assertEqual(tree.identify_region(*point), "heading")
                tree.event_generate("<ButtonPress-1>", x=point[0], y=point[1], time=time)
                tree.event_generate("<ButtonRelease-1>", x=point[0], y=point[1], time=time+10)
                root.update()

            tree.selection_set(ids[0], ids[2])
            tree.focus(ids[0])
            app._queue_preview = int(ids[0])
            width = tree.column("chapter", "width")
            click("chapter", 100)
            self.assertEqual(tree.get_children(), (ids[1], ids[2], ids[0]))
            self.assertEqual(tree.heading("chapter", "text"), "Kapitel ▲")
            self.assertEqual(set(tree.selection()), {ids[0], ids[2]})
            self.assertEqual(app._queue_preview, int(ids[0]))
            self.assertEqual(tree.column("chapter", "width"), width)
            with Queue(service.queue) as queue:
                self.assertEqual(queue.next()["id"], int(ids[0]))
            click("chapter", 250)
            self.assertEqual(tree.get_children(), (ids[0], ids[2], ids[1]))
            self.assertEqual(tree.heading("chapter", "text"), "Kapitel ▼")
            app.show("Einstellungen")
            app.show("Warteschlange")
            app._refresh_queue_rows()
            root.update()
            self.assertEqual(tree.get_children(), (ids[0], ids[2], ids[1]))
            with Queue(service.queue) as queue:
                self.assertEqual(queue.next()["id"], int(ids[0]))
