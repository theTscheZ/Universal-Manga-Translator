"""Semantic queue columns, legacy timestamps and native separator dragging."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import ttk
from unittest import TestCase
from unittest.mock import patch

from manga_translator.desktop import Desktop, _queue_row, _set_rows
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue, job_settings
from manga_translator.ui_widgets import AutoScrollbar


def settings():
    return job_settings(catalog={"chapter": "Kapitel 1 · I Picked up the Devil King",
                                "chapter_title": "I Picked up the Devil King", "chapter_number": "1",
                                "manga": "Beelzebub"})


class QueueColumnDataTests(TestCase):
    def test_title_series_and_chapter_use_structured_data_without_duplicate_label(self):
        options = settings()
        options["replay_step"] = "ocr"
        job = {"options": options, "source": "source.cbz", "status": "waiting", "next_stage": "ocr"}
        self.assertEqual(_queue_row(job), ("I Picked up the Devil King", "Beelzebub", "1", "Test: Bereit", "—"))
        del options["catalog"]["chapter_title"], options["catalog"]["chapter_number"]
        self.assertEqual(_queue_row(job)[:3], ("I Picked up the Devil King", "Beelzebub", "1"))
        job["options"] = {}
        self.assertEqual(_queue_row(job), ("source", "—", "—", "Bereit", "—"))

    def test_existing_job_runs_timestamp_is_used_without_inventing_legacy_dates(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            service = DesktopService(folder / "queue.sqlite3")
            # Exercise the durable job_runs schema that was already present.
            with Queue(service.queue) as queue:
                started = queue.add("same.cbz", folder / "first", settings())
                waiting = queue.add("same.cbz", folder / "second", settings())
                queue.move(started, "running", ("queued",))
                with queue.db:
                    queue.db.execute("UPDATE job_runs SET started_ns=? WHERE job=?", (1_700_000_000_000_000_000, started))
            rows = {job["id"]: job for job in service.jobs()}
            self.assertEqual(_queue_row(rows[started])[-1], datetime.fromtimestamp(1_700_000_000).strftime("%d.%m.%Y %H:%M"))
            self.assertEqual(_queue_row(rows[waiting])[-1], "—")


class QueueColumnTkTests(TestCase):
    def test_content_fit_includes_offscreen_rows_and_restores_automatic_width(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))

        def close():
            for timer in root.tk.splitlist(root.tk.call("after", "info")):
                root.after_cancel(timer)
            root.destroy()

        self.addCleanup(close)
        with TemporaryDirectory() as work, patch("manga_translator.desktop.models.installed_models", return_value=[]):
            app = Desktop(root, DesktopService(Path(work) / "queue.sqlite3"))
            root.geometry("1000x650+5+5")
            app.show("Bibliothek")
            root.update()
            tree = app.library_tree
            font = ttk.Style(root).lookup("Treeview", "font") or "TkDefaultFont"

            def measure(value):
                return int(root.tk.call("font", "measure", font, value))

            # More characters does not necessarily mean wider text.
            wider, narrower = "WWWWWWWWWWWWWWWWWW", "iiiiiiiiiiiiiiiiiiiiiiiiiii"
            self.assertGreater(len(narrower), len(wider))
            self.assertGreater(measure(wider), measure(narrower))
            rows = [(str(n), ("Serie", str(n), narrower, "PDF", "Fertig", "—", "Lokal")) for n in range(20)]
            _set_rows(tree, rows)
            root.update()
            before = tree.column("title", "width")
            long_row = [("999", ("Serie", "999", wider, "PDF", "Fertig", "—", "Lokal"))]
            _set_rows(tree, rows + long_row)
            root.update()
            self.assertFalse(tree.bbox("999"))
            self.assertEqual(tree.column("title", "width") - before, measure(wider) - measure(narrower))
            self.assertEqual(app.tabs["Bibliothek"].canvas.xview(), (0.0, 1.0))
            _set_rows(tree, rows)
            root.update()
            self.assertEqual(tree.column("title", "width"), before)

            def separator():
                x, y, width, _ = tree.bbox("0", "title")
                header_y = y // 2
                edge = next(pos for pos in range(x + width - 5, x + width + 6)
                            if tree.identify_region(pos, header_y) == "separator"
                            and tree.identify_column(pos) == "#3")
                return edge, header_y

            x, y = separator()
            tree.event_generate("<ButtonPress-1>", x=x, y=y, time=100)
            tree.event_generate("<Motion>", x=x + 35, y=y, state=0x100, time=140)
            tree.event_generate("<ButtonRelease-1>", x=x + 35, y=y, time=180)
            root.update()
            manual = tree.column("title", "width")
            self.assertGreater(manual, before)
            _set_rows(tree, rows + long_row)
            root.update()
            self.assertEqual(tree.column("title", "width"), manual)
            x, y = separator()
            for at in (2000, 2100):
                tree.event_generate("<ButtonPress-1>", x=x, y=y, time=at)
                tree.event_generate("<ButtonRelease-1>", x=x, y=y, time=at + 25)
            root.update()
            self.assertEqual(tree.column("title", "width"), before + measure(wider) - measure(narrower))
            _set_rows(tree, rows)
            root.update()
            self.assertEqual(tree.column("title", "width"), before)

    def test_resize_headers_without_marquee_or_widening_outer_panes(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))

        def close():
            for timer in root.tk.splitlist(root.tk.call("after", "info")):
                root.after_cancel(timer)
            root.destroy()

        self.addCleanup(close)
        with TemporaryDirectory() as work, patch("manga_translator.desktop.models.installed_models", return_value=[]):
            folder = Path(work)
            service = DesktopService(folder / "queue.sqlite3")
            with Queue(service.queue) as queue:
                ids = tuple(str(queue.add("sample.cbz", folder / f"out{n}", settings())) for n in range(5))
            app = Desktop(root, service)
            root.geometry("1220x780+5+5")
            app.show("Warteschlange")
            root.update()
            tree = app.queue_tree
            self.assertEqual(tuple(map(str, tree["show"])), ("tree", "headings"))
            headers = ("#0", "title", "series", "chapter", "status", "started")
            self.assertEqual([tree.heading(column, "text") for column in headers],
                             ["Bild", "Titel", "Serie", "Kapitel", "Status", "Letzter Start"])
            self.assertEqual(tree.item(ids[0], "values")[:3], ("I Picked up the Devil King", "Beelzebub", "1"))
            self.assertTrue(app._queue_wide)
            pane_positions = app.queue_list.winfo_width(), app.queue_card.winfo_rootx()
            title_before = tree.column("title", "width")
            title_box = tree.bbox(ids[0], "title")
            header_y = title_box[1] // 2
            edge_x = title_box[0] + title_box[2]
            separator = next(x for x in range(edge_x - 5, edge_x + 6)
                             if tree.identify_region(x, header_y) == "separator")
            tree.selection_set(ids[0])
            root.update()
            tree.event_generate("<ButtonPress-1>", x=separator, y=header_y)
            tree.event_generate("<Motion>", x=separator + 48, y=header_y, state=0x100)
            tree.event_generate("<ButtonRelease-1>", x=separator + 48, y=header_y)
            root.update()
            resized = tree.column("title", "width")
            self.assertGreater(resized, title_before)
            self.assertEqual(tree.selection(), (ids[0],))
            self.assertFalse(app._queue_gesture.dragging)
            self.assertEqual(app._queue_gesture.edges, ())
            self.assertEqual((app.queue_list.winfo_width(), app.queue_card.winfo_rootx()), pane_positions)
            self.assertEqual(app.tabs["Warteschlange"].canvas.xview(), (0.0, 1.0))
            self.assertLess(tree.xview()[1], 1)
            self.assertTrue(any(str(bar["orient"]) == "horizontal" and bar.winfo_ismapped()
                                for bar in app.queue_table.winfo_children() if isinstance(bar, AutoScrollbar)))
            tree.xview_moveto(1)
            root.update()
            self.assertEqual(tree.xview()[1], 1)
            start_box = tree.bbox(ids[0], "started")
            self.assertGreaterEqual(start_box[0], 0)
            tree.xview_moveto(0)
            root.geometry("740x450+5+5")
            root.update()
            self.assertFalse(app._queue_wide)
            self.assertEqual(app.tabs["Warteschlange"].canvas.xview(), (0.0, 1.0))
            app._refresh_queue_rows()
            root.geometry("1220x780+5+5")
            root.update()
            self.assertTrue(app._queue_wide)
            self.assertEqual(tree.column("title", "width"), resized)
            # Drag an actual body area upward over headers: it is clipped to the rows.
            tree.xview_moveto(0)
            root.update()
            y2 = tree.bbox(ids[2])[1] + 15
            tree.event_generate("<ButtonPress-1>", x=38, y=y2)
            tree.event_generate("<Motion>", x=126, y=header_y, state=0x100)
            root.update()
            self.assertTrue(app._queue_gesture.dragging)
            self.assertTrue(all(edge.winfo_y() >= tree.bbox(ids[0])[1] for edge in app._queue_gesture.edges))
            tree.event_generate("<ButtonRelease-1>", x=126, y=header_y)
            root.update()
            self.assertEqual(tree.selection(), ids[:3])
