"""A queue-wide pause is a persistent dispatch gate, not a bulk job edit."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from manga_translator.__main__ import _queue_command
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue, job_settings


class GlobalQueuePauseTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "queue.sqlite3"
        self.service = DesktopService(self.db)
        with Queue(self.db) as queue:
            self.waiting, self.active, self.manual, self.failed = [
                queue.add("chapter.cbz", self.root / str(i), job_settings()) for i in range(4)
            ]
            queue.move(self.manual, "paused", ("queued",))
            queue.move(self.failed, "failed", ("queued",), "Manueller Fehler")

    def test_worker_stops_at_checkpoint_and_resumes_it_first(self):
        seen = []

        def step(queue, job):
            key = job["id"]
            self.assertTrue(queue.move(key, "running", ("queued", "running")))
            seen.append(key)
            if len(seen) == 1:
                queue.prepare(key, "fixture", ["first.jpg"])
                self.service.set_queue_paused(True)
                # The page already being processed can be committed safely.
                queue.store_analysis(key, 1, {"regions": []})
                return
            if key == self.active:
                self.assertIsNotNone(queue.pages(key)[0]["analysis"])
            queue.move(key, "completed", ("running",))

        run = ["--queue-file", str(self.db), "run"]
        with patch("manga_translator.__main__._run", side_effect=step):
            self.assertEqual(_queue_command(run + [str(self.active)]), 0)
            self.assertTrue(DesktopService(self.db).queue_paused())
            self.assertEqual(_queue_command(run), 0)
            self.assertEqual(_queue_command(run + [str(self.waiting)]), 0)
            self.assertFalse(self.service.start_queue())
            self.assertEqual(seen, [self.active])
            self.service.set_queue_paused(False)
            self.assertEqual(_queue_command(run), 0)
        self.assertEqual(seen, [self.active, self.active, self.waiting])
        with Queue(self.db) as queue:
            self.assertEqual(queue.get(self.manual)["status"], "paused")
            self.assertEqual(queue.get(self.failed)["status"], "failed")
            self.assertEqual(queue.get(self.failed)["error"], "Manueller Fehler")

    def test_pause_between_pick_and_claim_protects_existing_and_new_jobs(self):
        with Queue(self.db) as queue:
            row = queue.next()
            self.service.set_queue_paused(True)
            self.assertFalse(queue.move(row["id"], "running", ("queued",)))
            new = queue.add("new.cbz", self.root / "new", job_settings())
            self.assertIsNone(queue.next(new))
            self.assertEqual(queue.get(new)["status"], "queued")
            self.service.set_queue_paused(False)
            self.assertEqual(queue.next(new)["id"], new)

    def test_desktop_button_is_independent_of_selection(self):
        import tkinter as tk
        from manga_translator.desktop import Desktop

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(root.destroy)
        self.addCleanup(lambda: [root.tk.call("after", "cancel", cb)
                                 for cb in root.tk.call("after", "info")])
        app = Desktop(root, self.service)
        app.show("Warteschlange")
        root.update()
        app.queue_tree.selection_set(str(self.manual))
        self.assertEqual(app.queue_global.cget("text"), "Warteschlange starten")
        with patch.object(self.service, "start_queue", return_value=True) as start:
            app.queue_global.invoke()
            start.assert_called_once_with()  # Selection must not affect global scope.
        app.queue_tree.selection_remove(str(self.manual))
        app._queue_detail()
        self.assertEqual(app.queue_primary.cget("text"), "Auftrag auswählen")
        with Queue(self.db) as queue:
            queue.move(self.active, "running", ("queued",))
        # A stale Start click must refresh to Pause, not silently pause.
        app.queue_global.invoke()
        self.assertFalse(self.service.queue_paused())
        self.assertEqual(app.queue_global.cget("text"), "Warteschlange pausieren")
        self.assertEqual(app.queue_tree.item(str(self.active), "tags"), ("running",))
        self.assertTrue(app.queue_tree.set(str(self.active), "status").startswith("● "))
        app.queue_tree.selection_set(str(self.manual))
        app._queue_detail()
        self.assertTrue(app.queue_global.winfo_ismapped())
        self.assertEqual(app.queue_global.cget("text"), "Warteschlange pausieren")
        with patch.object(self.service, "start_queue", return_value=True) as start:
            app.queue_global.invoke()
            start.assert_not_called()
            self.assertEqual(app.queue_global.cget("text"), "Warteschlange fortsetzen")
            self.assertEqual(app.queue_tree.selection(), (str(self.manual),))
            self.assertTrue(self.service.queue_paused())
            app.queue_global.invoke()
            start.assert_called_once_with()
        # Resuming re-queues the saved job; our fake worker hasn't claimed it yet.
        self.assertEqual(app.queue_global.cget("text"), "Warteschlange starten")
        self.assertFalse(self.service.queue_paused())
        with Queue(self.db) as queue:
            self.assertEqual(queue.next()["id"], self.active)
            self.assertEqual(queue.get(self.manual)["status"], "paused")
