"""Keyboard removal archives exact queue rows, without deleting content."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from manga_translator.desktop import Desktop
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue, job_settings


class QueueRemovalTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.service = DesktopService(self.root / "queue.sqlite3")

    def add(self, queue, name, status):
        source = self.root / (name + ".jpg")
        source.write_bytes(b"source")
        output = self.root / name
        identifier = queue.add(source, output, job_settings())
        if status != "queued":
            queue.move(identifier, status, ("queued",))
        return identifier, source, output

    def test_idle_remove_and_restore_preserve_files_checkpoints_and_other_jobs(self):
        with Queue(self.service.queue) as queue:
            waiting, original, _ = self.add(queue, "Waiting", "waiting")
            done, _, output = self.add(queue, "Done", "completed")
            other, _, _ = self.add(queue, "Other", "queued")
            output.mkdir()
            pdf = output / "chapter.pdf"
            pdf.write_bytes(b"%PDF-1.4 fixture")
            queue.prepare(waiting, "sha", ["page.jpg"])
            queue.store_analysis(waiting, 1, {"regions": []})
        self.assertEqual(self.service.remove_from_queue([waiting, done, waiting]), ([waiting, done], []))
        self.assertEqual(self.service.remove_from_queue([waiting]), ([], []))
        self.assertEqual(self.service.remove_from_queue([]), ([], []))
        with Queue(self.service.queue) as queue:
            self.assertTrue(queue.archived(waiting))
            self.assertTrue(queue.archived(done))
            self.assertFalse(queue.archived(other))
            self.assertEqual(queue.get(waiting)["status"], "waiting")
            self.assertEqual(queue.get(other)["status"], "queued")
            self.assertIsNotNone(queue.pages(waiting)[0]["analysis"])
            self.assertEqual(queue.schedule_stage([waiting], "next"), ([], [waiting]))
        self.assertEqual(original.read_bytes(), b"source")
        self.assertEqual(pdf.read_bytes(), b"%PDF-1.4 fixture")
        self.service.archive_history([waiting, done], False)
        self.assertTrue(all(not job["archived"] for job in self.service.jobs()))

    def test_running_or_queued_selection_requires_confirmation_and_restores_paused(self):
        with Queue(self.service.queue) as queue:
            running, _, _ = self.add(queue, "Running", "running")
            queued, _, _ = self.add(queue, "Queued", "queued")
            waiting, _, _ = self.add(queue, "Waiting", "waiting")
            other, _, _ = self.add(queue, "Other", "queued")
            queue.update_activity(running, "ocr", 2, 5)
        chosen = [queued, running, waiting]
        self.assertEqual(self.service.remove_from_queue(chosen), ([], [queued, running]))
        self.assertTrue(all(not job["archived"] for job in self.service.jobs()))
        self.assertEqual(self.service.remove_from_queue(chosen, pause_active=True), (chosen, []))
        with Queue(self.service.queue) as queue:
            self.assertEqual(queue.next()["id"], other)
            self.assertFalse(queue.advance_stage(running, "manual", "translate", True))
            self.assertEqual(queue.activity(running)["done"], 2)
            self.assertEqual(queue.get(running)["status"], "paused")
            self.assertEqual(queue.get(queued)["status"], "paused")
            self.assertEqual(queue.get(waiting)["status"], "waiting")
        self.assertEqual(self.service.change(running, "resume"), [])
        self.service.archive_history([running], False)
        self.assertEqual(self.service.change(running, "resume"), [running])


class QueueDeleteBindingTests(TestCase):
    def app(self, selection):
        app = object.__new__(Desktop)
        app.current_tab = "Warteschlange"
        app.root, app.service, app.status, app.queue_tree = Mock(), Mock(), Mock(), Mock()
        app.queue_tree.selection.return_value = selection
        app._refresh_queue_rows = Mock()
        app._queue_detail = Mock()
        app.service.jobs.return_value = []
        return app

    def test_empty_selection_and_text_inputs_are_noops(self):
        app = self.app(())
        self.assertEqual(app._remove_selected_queue_jobs(SimpleNamespace(widget=app.queue_tree)), "break")
        app.queue_tree.selection.return_value = ("4",)
        self.assertIsNone(app._remove_selected_queue_jobs(SimpleNamespace(widget=Mock())))
        app.service.remove_from_queue.assert_not_called()

    def test_confirmation_removes_original_selection_only(self):
        app = self.app(("4", "8"))
        app.service.remove_from_queue.side_effect = [([], [4]), ([4, 8], [])]

        def confirm(*_args, **_kwargs):
            app.queue_tree.selection.return_value = ("65",)
            return True

        with patch("manga_translator.desktop.messagebox.askyesno", side_effect=confirm):
            self.assertEqual(app._remove_selected_queue_jobs(), "break")
        calls = app.service.remove_from_queue.call_args_list
        self.assertEqual(calls[0].args, ((4, 8),))
        self.assertEqual(calls[1].args, ((4, 8),))
        self.assertEqual(calls[1].kwargs, {"pause_active": True})
        app._refresh_queue_rows.assert_called_once()

    def test_declined_confirmation_makes_no_retry(self):
        app = self.app(("4",))
        app.service.remove_from_queue.return_value = ([], [4])
        with patch("manga_translator.desktop.messagebox.askyesno", return_value=False):
            self.assertEqual(app._remove_selected_queue_jobs(), "break")
        app.service.remove_from_queue.assert_called_once_with((4,))
        app._refresh_queue_rows.assert_not_called()
