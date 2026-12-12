"""Management never edits exported chapters and only removes known model downloads."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from manga_translator import baberu, detector, model_inventory, models
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue, job_settings, worker_lock


class HistoryTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.service = DesktopService(self.root / "queue.sqlite3")

    def add(self, queue, name, status):
        input_file = self.root / (name + ".jpg")
        input_file.write_bytes(b"original")
        output = self.root / name
        identifier = queue.add(input_file, output, job_settings())
        if status != "queued":
            queue.move(identifier, status, ("queued",))
        return identifier, input_file, output

    def test_archive_persists_but_never_touches_files_or_series_memory(self):
        with Queue(self.service.queue) as queue:
            identifier, original, output = self.add(queue, "Kept", "completed")
            output.mkdir()
            pdf = output / "chapter.pdf"
            pdf.write_bytes(b"%PDF-1.4 fixture")
            queue.prepare(identifier, "sha", ("page.jpg",))
            with queue.db:
                queue.db.execute("INSERT INTO memory VALUES ('series', 1, 'en', 'Hi', 'Hallo')")
            active, _, _ = self.add(queue, "Active", "paused")
        with self.assertRaises(ValueError):
            self.service.archive_history([identifier, active], True)
        self.assertFalse(self.service.jobs()[0]["archived"])
        self.service.archive_history([identifier], True)
        self.assertTrue(self.service.jobs()[0]["archived"])
        self.assertEqual(original.read_bytes(), b"original")
        self.assertEqual(pdf.read_bytes(), b"%PDF-1.4 fixture")
        with Queue(self.service.queue) as queue:
            self.assertEqual(queue.progress(identifier)["pages"], 1)
            self.assertEqual(queue.memories("series", 2)[0]["german"], "Hallo")
        self.service.archive_history([identifier], False)
        self.assertFalse(self.service.jobs()[0]["archived"])

    def test_bulk_pause_and_resume_recently_processed_before_untouched(self):
        with Queue(self.service.queue) as queue:
            running, _, _ = self.add(queue, "Working", "running")
            queue.update_activity(running, "ocr", 2, 10)
            idle, _, _ = self.add(queue, "Waiting", "queued")
            finished, _, _ = self.add(queue, "Finished", "completed")
        self.assertCountEqual(self.service.change(None, "pause"), [running, idle])
        self.assertEqual(self.service.change(None, "resume"), [running])
        self.assertEqual(self.service.change(None, "resume"), [idle])
        self.assertEqual(self.service.change(None, "resume"), [])
        with Queue(self.service.queue) as queue:
            self.assertEqual(queue.get(finished)["status"], "completed")
            self.assertEqual(queue.get(running)["status"], "queued")
            self.assertEqual(queue.activity(running)["done"], 2)

    def test_selected_pause_and_cancel_or_stop_all_without_selection(self):
        with Queue(self.service.queue) as queue:
            chosen, _, _ = self.add(queue, "Chosen", "queued")
            other, _, _ = self.add(queue, "Other", "running")
            hidden, _, _ = self.add(queue, "Hidden", "failed")
            queue.archive_history([hidden], True)
        self.assertEqual(self.service.change(chosen, "pause"), [chosen])
        self.assertEqual(self.service.change(chosen, "cancel"), [chosen])
        self.assertEqual(self.service.change(None, "cancel"), [other])
        with Queue(self.service.queue) as queue:
            self.assertEqual(queue.get(hidden)["status"], "failed")

    def test_model_removal_can_exclude_active_queue_worker(self):
        with worker_lock(self.service.queue), self.assertRaises(RuntimeError):
            with worker_lock(self.service.queue):
                self.fail("A second worker must not be allowed.")

    def test_start_passes_explicit_job_to_worker(self):
        with Queue(self.service.queue) as queue:
            identifier, _, _ = self.add(queue, "Chosen", "queued")
        with patch("manga_translator.desktop_service.subprocess.Popen") as popen:
            self.assertTrue(self.service.start_queue(identifier))
            self.assertEqual(popen.call_args.args[0][-2:], ["run", str(identifier)])


class ModelInventoryTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.assets = self.root / ".assets"
        self.assets.mkdir()

    def asset(self, path, data=b"12345"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_list_separates_app_and_ollama_and_keeps_sizes(self):
        self.asset(self.assets / "baberu" / baberu.PATHS[0])
        self.asset(detector.model_path(self.assets))
        self.asset(self.root / "node_modules/@langle/mt-en-de/manifest.json")
        with patch.object(models, "installed_model_details", return_value=[
            {"name": "gemma3:1b", "size": 880_000_000},
            {"name": "other:cloud", "size": 0},
            {"name": "alias:latest", "remote_model": "cloud"},
        ]):
            rows, note = model_inventory.list_downloads(self.assets)
        self.assertFalse(note)
        self.assertEqual({row.key: row.size for row in rows},
                         {"baberu": 5, "comic": 5, "bergamot:en-de": 5, "ollama:gemma3:1b": 880_000_000})

    def test_unavailable_ollama_does_not_hide_local_models(self):
        self.asset(detector.model_path(self.assets))
        with patch.object(models, "installed_model_details", side_effect=ConnectionRefusedError):
            rows, note = model_inventory.list_downloads(self.assets)
        self.assertEqual([row.key for row in rows], ["comic"])
        self.assertIn("Ollama antwortet nicht", note)

    def test_delete_allowlist_preserves_neighbor_files_and_other_models(self):
        model = self.asset(self.assets / "baberu" / baberu.PATHS[0])
        other = self.asset(self.assets / "baberu" / "keep.txt")
        unused = self.asset(detector.model_path(self.assets))
        package = self.asset(self.root / "node_modules/@langle/mt-en-de/manifest.json")
        other_package = self.asset(self.root / "node_modules/@langle/mt-ja-en/manifest.json")
        model_inventory.remove_download(self.assets, "baberu")
        model_inventory.remove_download(self.assets, "bergamot:en-de")
        self.assertFalse(model.exists())
        self.assertFalse(package.parent.exists())
        self.assertTrue(other.is_file() and unused.is_file() and other_package.is_file())
        with self.assertRaises(ValueError):
            model_inventory.remove_download(self.assets, "../../outside")

    def test_linked_path_is_never_followed_to_delete(self):
        other = self.root / "outside"
        kept = self.asset(other / baberu.PATHS[0])
        try:
            (self.assets / "baberu").symlink_to(other, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks not available on this Windows account.")
        with self.assertRaises(ValueError):
            model_inventory.remove_download(self.assets, "baberu")
        self.assertTrue(kept.exists())

    def test_ollama_delete_requires_exact_installed_model_and_verification(self):
        with patch.object(models, "installed_models", side_effect=[["gemma3:1b"], []]), \
             patch.object(models, "_request", return_value=MagicMock()) as http:
            model_inventory.remove_download(self.assets, "ollama:gemma3:1b")
        http.assert_called_once_with("/api/delete", {"model": "gemma3:1b"}, timeout=30, method="DELETE")
        with patch.object(models, "installed_models", return_value=["gemma3:1b"]), \
             patch.object(models, "_request") as http:
            with self.assertRaises(ValueError):
                models.remove_model("gemma3:latest")
            http.assert_not_called()


class QueueButtonTests(TestCase):
    def make_view(self, selection=()):
        from manga_translator.desktop import Desktop
        view = object.__new__(Desktop)
        view.model_removal_busy = False
        view.queue_tree = MagicMock()
        view.queue_globally_paused = False
        view.queue_tree.selection.return_value = selection
        view.service = MagicMock()
        view.root = MagicMock()
        view.status = MagicMock()
        return view

    def test_pause_no_selection_passes_all_not_missing_selection_error(self):
        view = self.make_view()
        view.service.change.return_value = [1, 2]
        view._change("pause")
        view.service.change.assert_called_once_with(None, "pause")
        self.assertIn("2 Aufträge pausiert", view.status.set.call_args.args[0])

    def test_cancel_all_can_be_declined_without_mutation(self):
        view = self.make_view()
        with patch("manga_translator.desktop.messagebox.askyesno", return_value=False):
            view._change("cancel")
        view.service.change.assert_not_called()

    def test_cancel_selected_never_operates_on_all_jobs(self):
        view = self.make_view(("2",))
        view.service.change.return_value = [2]
        view._change("cancel")
        view.service.change.assert_called_once_with(2, "cancel")

    def test_resume_retries_only_the_selected_job_until_worker_exits(self):
        view = self.make_view()
        view.service.change.return_value = [7]
        view.service.jobs.return_value = [{"id": 7, "status": "queued"}]
        view.service.start_queue.side_effect = [False, True]
        view._change("resume")
        view.service.change.assert_called_once_with(None, "resume")
        view.root.after.call_args.args[1]()
        self.assertEqual([call.args for call in view.service.start_queue.call_args_list], [(7,), (7,)])
