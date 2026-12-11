"""Presentation rules for the desktop queue, without requiring a window server."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from manga_translator.desktop import Desktop, _queue_primary_action, _queue_scope
from manga_translator.jobs import Queue, job_settings
from manga_translator.queue_panel import active_ocr_backend, queue_stage_states


def job(identifier, status, stage="translate", *, scope=None):
    options = ({"replay_pages": scope, "replay_step": "ocr", "replay_origin": 10}
               if scope is not None else {})
    return {"id": identifier, "status": status, "next_stage": stage, "options": options,
            "archived": False, "source": "chapter.cbz", "output": ".", "error": None, "activity": None}


class QueuePresentationTests(TestCase):
    def test_primary_action_matches_state_and_next_step(self):
        for status, expected in {
            "waiting": ("Weiter: Übersetzen", "next"),
            "paused": ("Fortsetzen", "resume"),
            "failed": ("Erneut versuchen", "resume"),
            "queued": ("Auftrag starten", "start"),
            "running": ("Pausieren", "pause"),
            "completed": ("Fertig", None),
        }.items():
            with self.subTest(status=status):
                self.assertEqual(_queue_primary_action([job(1, status)], []), expected)
        self.assertEqual(_queue_primary_action([], [job(1, "paused")]),
                         ("Letzten Auftrag fortsetzen", "resume"))
        self.assertEqual(_queue_primary_action([], [job(1, "waiting")]),
                         ("Auftrag auswählen", None))
        self.assertEqual(_queue_primary_action([job(1, "waiting", "render"), job(2, "waiting", "ocr")], []),
                         ("Weiter: Nächste Schritte", "next"))

    def test_test_copy_scope_uses_original_page_numbers_and_ranges(self):
        self.assertEqual(_queue_scope(job(1, "waiting", scope=[12])), "Testkopie · Seite 12")
        self.assertEqual(_queue_scope(job(1, "waiting", scope=[2, 4, 5, 6, 12, 13])),
                         "Testkopie · Seiten 2, 4–6, 12–13")
        self.assertEqual(_queue_scope(job(1, "waiting")), "Ganzes Kapitel")

    @staticmethod
    def app(jobs, selection=()):
        app = object.__new__(Desktop)
        app.current_tab = "Warteschlange"
        app.jobs = {value["id"]: value for value in jobs}
        app.queue_tree = Mock()
        app.queue_tree.selection.return_value = selection
        app._queue_selection_seen = selection
        app._queue_selection_revision = 0
        app._queue_follow_replay = None
        app.queue_filter = Mock()
        app.queue_filter.get.return_value = "Alle Aufträge"
        app.queue_list_empty = Mock()
        app._queue_refresh_thumbnails = Mock()
        app._queue_detail = Mock()
        app._run_selected_stage = Mock()
        app._start_queue = Mock()
        app._change = Mock()
        app.show = Mock()
        return app

    def test_next_button_runs_only_waiting_jobs_in_mixed_selection(self):
        waiting = job(1, "waiting", scope=[8])
        paused = job(2, "paused")
        app = self.app([waiting, paused], ("1", "2"))
        app._activate_queue_primary()
        app._run_selected_stage.assert_called_once_with("next", identifiers=(1,))
        app._change.assert_not_called()

    def test_waiting_test_button_runs_next_step(self):
        app = self.app([job(1, "waiting", scope=[8])], ("1",))
        app._activate_queue_primary()
        app._run_selected_stage.assert_called_once_with("next")

    def test_test_copy_does_not_replace_new_selection(self):
        app = self.app([job(1, "waiting"), job(2, "waiting")], ("1",))
        app.queue_tree.selection.return_value = ("2",)
        app._follow_test_copy(8, 0, "Warteschlange")
        app.show.assert_not_called()
        self.assertIsNone(app._queue_follow_replay)

    def test_new_test_row_is_selected_when_a_refresh_first_sees_it(self):
        base = job(1, "waiting")
        app = self.app([base], ("1",))
        app.library_tree = Mock()
        app.service = Mock()
        app.service.jobs.return_value = [base]
        app.root = Mock()
        app.queue_tree.exists.return_value = False
        app._follow_test_copy(8, 0, "Warteschlange")
        self.assertEqual(app._queue_follow_replay, "8")
        with patch("manga_translator.desktop._set_rows"), patch("manga_translator.desktop.published_pdf"):
            app._refresh()
            app.queue_tree.selection_set.assert_not_called()
            self.assertEqual(app._queue_follow_replay, "8")
            app.service.jobs.return_value = [base, job(8, "completed", scope=[4])]
            app.queue_tree.exists.return_value = True
            app._refresh()
        app.queue_tree.selection_set.assert_called_once_with("8")
        app.queue_tree.see.assert_called_once_with("8")
        self.assertIsNone(app._queue_follow_replay)


class QueueMenuTests(TestCase):
    def test_periodic_detail_update_does_not_reconfigure_a_posted_menu(self):
        app = QueuePresentationTests.app([job(1, "waiting", scope=[8])], ("1",))
        del app._queue_detail
        for key in ("queue_title", "queue_scope", "queue_detail", "queue_primary", "queue_details", "bar",
                    "queue_gpu", "queue_gpu_label", "queue_progress", "queue_count", "queue_rail", "queue_compare",
                    "queue_pages_entry", "queue_replay_button", "queue_pages", "queue_menu", "queue_steps_menu"):
            setattr(app, key, Mock())
        app._queue_page_job = None
        app._queue_cancel_menu_index = 9
        for _ in range(3):
            app._queue_detail()
        app.queue_menu.entryconfigure.assert_not_called()
        app.queue_steps_menu.entryconfigure.assert_not_called()
        app._prepare_queue_menu()
        app.queue_menu.entryconfigure.assert_any_call("Einzelschritte", state="normal")
        app.queue_steps_menu.entryconfigure.assert_any_call("Übersetzen", state="normal")
        app.queue_steps_menu.entryconfigure.assert_any_call("Texterkennung", state="disabled")

    def test_unchanged_control_does_not_redraw(self):
        widget = Mock()
        widget.cget.side_effect = {"state": "normal", "text": "Weiter"}.__getitem__
        Desktop._queue_control(widget, state="normal", text="Weiter")
        widget.configure.assert_not_called()
        Desktop._queue_control(widget, state="disabled", text="Weiter")
        widget.configure.assert_called_once_with(state="disabled")


class QueueRailTests(TestCase):
    def test_running_uses_real_phase_and_keeps_later_stages_inactive(self):
        record = job(1, "running", "ocr")
        record["options"]["remote"] = {"provider": "mangadex"}
        record["activity"] = {"phase": "render"}
        self.assertEqual(queue_stage_states(record),
                         {"download": "complete", "ocr": "complete", "translate": "complete",
                          "render": "current", "export": "pending"})

    def test_final_local_original_does_not_claim_automatic_stages_were_run(self):
        record = job(1, "completed")
        record["options"]["passthrough"] = True
        self.assertEqual(queue_stage_states(record),
                         {"download": "skipped", "ocr": "skipped", "translate": "skipped",
                          "render": "complete", "export": "complete"})

    def test_cuda_badge_requires_worker_evidence_for_current_ocr_activity(self):
        with TemporaryDirectory() as tmp, Queue(Path(tmp) / "queue.db") as queue:
            identifier = queue.add("source.cbz", Path(tmp) / "out", job_settings(ocr_use_gpu=True))
            record = job(identifier, "running", "ocr")
            queue.update_activity(identifier, "ocr", 0, 3)
            record["activity"] = queue.activity(identifier)
            self.assertIsNone(active_ocr_backend(record))
            queue.update_activity(identifier, "ocr", 1, 3, backend="cuda")
            record["activity"] = queue.activity(identifier)
            self.assertEqual(active_ocr_backend(record), "cuda")
            record["status"] = "paused"
            self.assertIsNone(active_ocr_backend(record))
            record["status"] = "running"
            queue.update_activity(identifier, "ocr", 2, 3, backend="cpu")
            record["activity"] = queue.activity(identifier)
            self.assertEqual(active_ocr_backend(record), "cpu")
            queue.update_activity(identifier, "translate", 0, 3)
            record["activity"] = queue.activity(identifier)
            self.assertIsNone(record["activity"]["backend"])
            self.assertIsNone(active_ocr_backend(record))
