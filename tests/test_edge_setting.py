"""Desktop render preference applies only when deliberately starting that step."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from PIL import Image

from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import Queue


class ForceEdgeSettingsTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        Image.new("RGB", (80, 80)).save(self.source / "1.png")
        self.service = DesktopService(self.root / "jobs.db")
        self.service.save({"library": str(self.root / "library"), "model": ""})

    def add(self, name):
        return self.service.add_local(self.source, name, "en", False)

    def options(self, job):
        return next(item["options"] for item in self.service.jobs() if item["id"] == job)

    def save(self, enabled):
        self.service.save({**self.service.settings(), "force_text_at_edge": enabled})

    def test_preference_defaults_off_and_new_jobs_inherit_saved_value(self):
        first = self.add("First")
        self.assertFalse(self.service.settings()["force_text_at_edge"])
        self.assertFalse(self.options(first)["force_text_at_edge"])
        self.save(True)
        self.assertTrue(DesktopService(self.service.queue).settings()["force_text_at_edge"])
        self.assertTrue(self.options(self.add("Second"))["force_text_at_edge"])
        self.assertFalse(self.options(first)["force_text_at_edge"])

    def test_manual_render_updates_only_one_option_and_discards_only_prior_results(self):
        job = self.add("Paused")
        before = self.options(job)
        with Queue(self.service.queue) as queue:
            queue.prepare(job, "sample", ["1.png"])
            queue.store_analysis(job, 1, {"regions": []})
            queue.store_draft(job, 1, {"translation": {}})
            queue.store_result(job, 1, {"prior": True})
            queue.move(job, "running", ("queued",))
            queue.advance_stage(job, "manual", "render", True)
        self.save(True)
        self.assertEqual(self.service.schedule_stage([job], "next"), ([job], []))
        self.assertEqual(self.options(job), {**before, "force_text_at_edge": True})
        with Queue(self.service.queue) as queue:
            self.assertIsNone(queue.pages(job)[0]["result"])
            self.assertTrue(queue.pages(job)[0]["analysis"])
            self.assertEqual(queue.draft_numbers(job), {1})
        self.save(False)
        self.assertEqual(self.service.schedule_stage([job], "render"), ([job], []))
        self.assertEqual(self.options(job), before)

    def test_restart_passes_saved_edge_preference_to_later_render_stage(self):
        for stage in ("ocr", "translate", "render"):
            self.save(False)
            job = self.add(stage)
            self.save(True)
            self.service.restart_stage(job, stage, "")
            self.assertTrue(self.options(job)["restart_request"]["preferences"]["force_text_at_edge"])

    def test_render_replay_uses_current_preference_without_changing_original(self):
        job = self.add("Original")
        with Queue(self.service.queue) as queue:
            queue.prepare(job, None, ["1.png"])
            queue.store_analysis(job, 1, {"regions": []})
            queue.store_draft(job, 1, {"translation": {}})
            queue.move(job, "running", ("queued",))
            queue.advance_stage(job, "manual", "render", True)
            original = Path(queue.get(job)["output"])
        original.mkdir(parents=True)
        pdf = original / f"{original.name}.pdf"
        pdf.write_bytes(b"untouched")
        self.save(True)
        render = self.service.replay_stage(job, "render", "1")
        ocr = self.service.replay_stage(job, "ocr", "1")
        self.assertTrue(self.options(render)["force_text_at_edge"])
        self.assertTrue(self.options(ocr)["force_text_at_edge"])
        self.assertFalse(self.options(job)["force_text_at_edge"])
        self.assertEqual(pdf.read_bytes(), b"untouched")
