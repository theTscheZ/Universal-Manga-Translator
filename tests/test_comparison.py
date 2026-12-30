"""Page comparison keeps the same original numbering for jobs and test copies."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image

from manga_translator.comparison import first_page, load_page, pages_for
from manga_translator.desktop_service import DesktopService
from manga_translator.formats import write_pdf
from manga_translator.jobs import Queue, encode, job_settings
from manga_translator.workflow import work_directory


class ComparisonTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.database = self.root / "queue.sqlite3"
        self.output = self.root / "published"
        for i, size in enumerate(((110, 150), (120, 160), (130, 170)), 1):
            Image.new("RGB", size, "#aaaabb").save(self.source / f"{i:04d}.png")

    def create(self, **options):
        with Queue(self.database) as queue:
            return queue.add(self.source, self.output, job_settings(**options))

    def test_compare_draft_and_render_status_without_writing_job(self):
        job = self.create()
        with Queue(self.database) as queue:
            queue.prepare(job, "original", ["0001.png", "0002.png", "0003.png"])
            queue.store_analysis(job, 2, {"regions": [
                {"box": [2, 4, 12, 14], "original": "WAIT!", "text_confirmed": True, "status": "offen"},
                {"box": [5, 6, 9, 10], "original": "Hi.", "status": "ocr_unsicher",
                 "text_confirmed": True, "position_warning": "missing"}]})
            queue.store_draft(job, 2, {"translations": ["Warte!"]})
            workspace = work_directory(queue.get(job))
        self.assertEqual(pages_for(self.database, job), (1, 2, 3))
        review = load_page(self.database, job, 2)
        self.assertEqual(review.original.size, (120, 160))
        self.assertIsNone(review.german)
        self.assertTrue(review.has_draft)
        self.assertEqual([x.german for x in review.spots], ["Warte!", ""])
        self.assertIn("noch nicht im Bild", review.spots[0].status)
        self.assertIn("Buchstabenpositionen", review.spots[1].status)
        self.assertTrue(review.spots[0].confirmed)
        self.assertFalse(review.spots[1].confirmed)
        preview = workspace / "pages"
        preview.mkdir(parents=True)
        Image.new("RGB", (120, 160), "white").save(preview / "0002.png")
        with Queue(self.database) as queue:
            queue.store_result(job, 2, {"regions": [{"status": "übersetzt", "german": "Warte!"}, {}]})
        review = load_page(self.database, job, 2)
        self.assertEqual(review.german.size, (120, 160))
        self.assertTrue(review.spots[0].placed)
        self.assertFalse(review.spots[1].placed)

    def test_nonconsecutive_test_pages_map_to_pdf_page_order(self):
        job = self.create(replay_pages=[1, 3])
        self.output.mkdir()
        one, three = self.root / "one.png", self.root / "three.png"
        Image.new("RGB", (50, 80), "red").save(one)
        Image.new("RGB", (50, 80), "blue").save(three)
        write_pdf([one, three], self.output / "comparison.pdf")
        (self.output / "report.json").write_text(
            encode({"pdf": "comparison.pdf", "pages": [{"number": 1}, {"number": 3}]}),
            encoding="utf-8")
        self.assertEqual(pages_for(self.database, job), (1, 3))
        rendered = load_page(self.database, job, 3).german
        self.assertIsNotNone(rendered)
        self.assertEqual(rendered.getpixel((20, 20)), (0, 0, 255))
        with self.assertRaisesRegex(ValueError, "gehört nicht"):
            load_page(self.database, job, 2)

    def test_first_pair_lists_the_archive_once_and_keeps_scope(self):
        from manga_translator import formats

        job = self.create(replay_pages=[2, 3])
        with patch.object(formats, "chapter_pages", wraps=formats.chapter_pages) as read:
            numbers, page = first_page(self.database, job)
        self.assertEqual(numbers, (2, 3))
        self.assertEqual(page.number, 2)
        self.assertEqual(page.original.size, (120, 160))
        self.assertEqual(read.call_count, 1)

    def test_native_compare_click_and_page_actions(self):
        import tkinter as tk
        from manga_translator.comparison import ComparisonView
        from manga_translator.desktop import _styles
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Desktop display not available")
        self.addCleanup(root.destroy)
        root.geometry("1000x660")
        _styles(root)
        job = self.create()
        with Queue(self.database) as queue:
            queue.prepare(job, "sample", ["0001.png", "0002.png", "0003.png"])
            queue.store_analysis(job, 1, {"regions": [{"box": [16, 20, 45, 28],
                                  "original": "WAIT!", "text_confirmed": True, "status": "offen"}]})
            queue.store_draft(job, 1, {"translations": ["Warte!"]})
        actions = []
        errors = []

        def task(run, reply, fail):
            try:
                reply(run())
            except Exception as error:
                fail(str(error))
                errors.append(str(error))

        view = ComparisonView(root, self.database, task, lambda: None,
                              lambda *args: actions.append(args))
        view.pack(fill="both", expand=True)
        view.open(job, "Kapitel 01")
        root.update()
        view._draw()
        rendered = view.photos[0]
        view._draw()
        self.assertIs(view.photos[0], rendered)
        x, y, scale = (view.layout[key] for key in ("x", "y", "scale"))
        view.canvas.event_generate("<Button-1>", x=round(x + 25 * scale), y=round(y + 30 * scale))
        root.update()
        self.assertEqual(view.source_text.get("1.0", "end-1c"), "WAIT!")
        self.assertEqual(view.target_text.get("1.0", "end-1c"), "Warte!")
        from manga_translator.review import Review
        view.edit_button.invoke()
        root.update()
        review = next(child for child in view.winfo_children() if isinstance(child, Review))
        self.assertEqual(review.current, (1, 0))
        self.assertEqual(review.change()["target"], "Warte!")
        review.search.set("WARTE")
        self.assertEqual(review.keys, [(1, 0)])
        review.filter.set("Eingesetzt")
        self.assertFalse(review.keys)
        review.filter.set("Prüfen")
        self.assertEqual(review.keys, [(1, 0)])
        review.fields[1].insert("end", "!")
        with patch("manga_translator.review.messagebox.askyesno", return_value=False):
            review.close()
            self.assertTrue(review.winfo_exists())
        review.destroy()
        view.render_button.invoke()
        self.assertEqual(actions, [(job, "render", 1)])
        view.next.invoke()
        root.update()
        self.assertEqual(view.page.number, 2)
        self.assertTrue(view.render_button.instate(["disabled"]))
        self.assertFalse(errors)

    def test_comparison_ocr_restarts_same_job_and_reopens_selected_page(self):
        import tkinter as tk
        from manga_translator import formats
        from manga_translator.desktop import Desktop

        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Desktop display not available")

        def close():
            for timer in root.tk.splitlist(root.tk.call("after", "info")):
                root.tk.call("after", "cancel", timer)
            root.destroy()

        self.addCleanup(close)
        job = self.create()
        old = {"reader": "baberu", "language": "en", "seconds": {}, "regions": [
            {"box": [16, 20, 45, 28], "original": "OLD", "text_confirmed": True, "status": "offen"}]}
        new = {**old, "regions": [{**old["regions"][0], "original": "FRESH"}]}
        database = self.database.resolve()
        with Queue(database) as queue:
            queue.prepare(job, formats.fingerprint(self.source), ["0001.png", "0002.png", "0003.png"])
            queue.store_analysis(job, 2, old)
            queue.store_draft(job, 2, {"translations": ["Alt"]})
            queue.move(job, "waiting", ("queued",))

        def immediate(action, success, failure=None):
            try:
                result = action()
            except Exception as error:
                if failure is None:
                    raise
                failure(str(error))
            else:
                success(result)

        with patch("manga_translator.desktop.models.installed_models", return_value=[]):
            app = Desktop(root, DesktopService(database))
        app._task = immediate
        app._start_staged = Mock()  # Start, stop and inspect the actual stage below, deterministically.
        app.show("Warteschlange")
        app._open_compare(identifier=job)
        view = app.tabs["Seitenvergleich"]
        view._load(2)
        root.update()
        with patch("manga_translator.desktop.messagebox.askyesno", return_value=True):
            view.ocr_button.invoke()
        self.assertEqual(app.current_tab, "Seitenvergleich")
        self.assertIn("eingereiht", view.notice.get())
        self.assertTrue(view.ocr_button.instate(["disabled"]))
        self.assertEqual(app._start_staged.call_args.args[0], [job])
        with Queue(database) as queue:
            row = queue.get(job)
            self.assertEqual(len(queue.list()), 1)
            self.assertEqual(json.loads(row["settings"])["restart_request"]["pages"], "2")
            # Backend integration is covered separately. Simulate the worker's
            # finished checkpoint to verify that this view reloads the same page.
            queue.store_analysis(job, 2, new)
            queue.store_draft(job, 2, {"translations": ["Neu"]})
            queue.move(job, "waiting", ("queued",))
        view.update_replay({row["id"]: row for row in app.service.jobs()})
        root.update()
        self.assertIsNone(view.replay_pending)
        self.assertEqual(view.identifier, job)
        self.assertEqual(view.page.number, 2)
        self.assertEqual([spot.original for spot in view.page.spots], ["FRESH"])
