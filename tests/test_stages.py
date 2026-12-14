"""Desktop stage actions reuse real checkpoints across separate queue runs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from manga_translator.__main__ import _run
from manga_translator.desktop_service import DesktopService
from manga_translator.exports import published_pdf
from manga_translator.jobs import Queue
from manga_translator.providers import MangaDex
from manga_translator.staged_chapter import original_location
from manga_translator.workflow import STAGES
from scripts.make_demo import make_page
from test_online import chapter_document, manga_document


class StagesTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "page.png"
        make_page("en", None, 0)[0].save(self.source)
        self.service = DesktopService(self.root / "jobs.sqlite3")
        self.save([])

    def save(self, steps):
        self.service.save({"library": str(self.root / "library"), "model": "", "auto_steps": steps})

    def run_job(self, identifier):
        with Queue(self.service.queue) as queue:
            _run(queue, queue.get(identifier))
        return next(job for job in self.service.jobs() if job["id"] == identifier)

    def step(self, identifier, step, expected):
        self.assertEqual(self.service.schedule_stage([identifier], step), ([identifier], []))
        job = self.run_job(identifier)
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", expected))
        return job

    def test_local_ocr_translate_replace_export_are_separate(self):
        identifier = self.service.add_local(self.source, "Example", "en", False)
        job = self.run_job(identifier)
        output = Path(job["output"])
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", "ocr"))
        self.assertEqual(self.service.schedule_stage([identifier], "translate"), ([], [identifier]))
        with patch("manga_translator.staged_chapter._engine", side_effect=AssertionError("OCR started a translator")):
            job = self.step(identifier, "ocr", "translate")
        self.assertTrue(self.service.chapter_text(identifier))
        self.assertFalse(output.exists())
        profile = {"context": [], "glossary": [{"source": "Home", "target": "Heim"}]}
        self.service.save_series_profile(self.service.local_series("Example"), profile)
        with (patch("manga_translator.staged_chapter._recognize_pages", side_effect=AssertionError("OCR was redone")),
              patch("manga_translator.staged_chapter._typeset_page", side_effect=AssertionError("Text was replaced early"))):
            job = self.step(identifier, "translate", "render")
        self.assertEqual(job["options"]["glossary"], profile["glossary"])
        self.assertTrue(any(german for _, lines in self.service.chapter_text(identifier) for _, german in lines))
        self.assertFalse(output.exists())
        with patch("manga_translator.staged_chapter._engine", side_effect=AssertionError("Satz called a translator")):
            job = self.step(identifier, "render", "export")
        self.assertEqual(job["progress"]["rendered"], 1)
        self.assertFalse(output.exists())
        original = self.source.read_bytes()
        self.source.unlink()
        self.assertEqual(self.service.schedule_stage([identifier], "export"), ([identifier], []))
        self.assertIn(self.run_job(identifier)["status"], {"completed", "completed_with_warnings"})
        self.assertTrue(published_pdf(output))
        self.assertTrue(original)
        self.assertFalse(self.source.exists())

    def test_download_only_overrides_full_auto_and_keeps_originals(self):
        self.save(list(STAGES))
        manga = MangaDex._manga(manga_document())
        chapter = MangaDex._chapter(chapter_document())
        ids, _ = self.service.add_online(manga, [chapter], False, download_only=True)
        identifier = ids[0]

        payload = self.source.read_bytes()
        def get(url, _):
            if "/at-home/" in url:
                return json.dumps({"result": "ok", "baseUrl": "https://uploads.mangadex.org",
                                   "chapter": {"hash": "012a", "data": ["one.png"]}}).encode()
            self.assertTrue(url.endswith("/one.png"))
            return payload

        with (patch.object(MangaDex, "_get", side_effect=get) as request,
              patch("manga_translator.staged_chapter._recognize_pages", side_effect=AssertionError("Early OCR"))):
            job = self.run_job(identifier)
        self.assertEqual(request.call_count, 2)
        original = original_location(job, job["options"])
        self.assertEqual(next(original.glob("*.png")).read_bytes(), payload)
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", "ocr"))
        self.assertEqual(job["progress"]["pages"], 0)

        self.assertEqual(self.service.schedule_stage(ids, "full"), (ids, []))
        with patch.object(MangaDex, "_get", side_effect=AssertionError("Download repeated")):
            job = self.run_job(identifier)
        self.assertTrue(published_pdf(Path(job["output"])))
        self.assertEqual(next(original_location(job, job["options"]).glob("*.png")).read_bytes(), payload)

    def test_auto_stops_at_unchecked_step_and_continue_respects_later_settings(self):
        self.save(["ocr", "render"])
        first = self.service.add_local(self.source, "First", "en", False)
        job = self.run_job(first)
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", "translate"))
        self.assertEqual(self.service.schedule_stage([first], "continue"), ([first], []))
        job = self.run_job(first)
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", "export"))
        self.assertEqual(job["progress"]["rendered"], 1)
        self.assertFalse(Path(job["output"]).exists())

    def test_batch_runs_only_matching_nonactive_chapters(self):
        first = self.service.add_local(self.source, "First", "en", False)
        second = self.service.add_local(self.source, "Second", "en", False)
        self.run_job(first)
        with Queue(self.service.queue) as queue:
            queue.move(second, "running", ("queued",))
        self.assertEqual(self.service.schedule_stage([first, second], "ocr"), ([first], [second]))
        self.assertEqual(self.service.change(None, "pause"), [first, second])
        with Queue(self.service.queue) as queue:
            self.assertEqual(queue.workflow(first)["mode"], "manual")
        self.assertEqual(self.service.change(first, "resume"), [first])
        job = self.run_job(first)
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", "translate"))


class StageButtonsTests(TestCase):
    def test_explicit_stage_is_applied_to_all_selected_chapters(self):
        from manga_translator.desktop import Desktop
        app = object.__new__(Desktop)
        app.queue_tree = MagicMock()
        app.queue_tree.selection.return_value = ("4", "23")
        app.model_removal_busy = False
        app.service = MagicMock()
        app.service.schedule_stage.return_value = ([4], [23])
        app.status = MagicMock()
        app._start_staged = MagicMock()
        app._run_selected_stage("ocr")
        app.service.schedule_stage.assert_called_once_with((4, 23), "ocr")
        app._start_staged.assert_called_once_with([4])
        self.assertIn("1 übersprungen", app.status.set.call_args.args[0])
