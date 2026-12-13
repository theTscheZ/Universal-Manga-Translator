"""A restart must reuse the chapter, not a second output or source download."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from manga_translator import formats
from manga_translator.__main__ import _run
from manga_translator.desktop_service import DesktopService
from manga_translator.exports import published_pdf
from manga_translator.jobs import Queue
from manga_translator.workflow import work_directory
from scripts.make_demo import make_page


class RestartTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        original = make_page("en", None, 0)[0]
        for number in (1, 2):
            original.save(self.source / f"{number}.png")
        self.service = DesktopService(self.root / "jobs.db")
        self.service.save({**self.service.settings(), "library": str(self.root / "library"), "keep_pages": True})

    def add(self):
        return self.service.add_local(self.source, "Example", "en", False, "1")

    def test_running_ocr_restarts_in_same_job_and_continues_to_pdf(self):
        self.service.save({**self.service.settings(), "auto_steps": []})
        identifier = self.add()
        originals = [p.read_bytes() for p in sorted(self.source.iterdir())]
        saved = {"reader": "baberu", "language": "en", "regions": [], "seconds": {}, "old": True}
        with Queue(self.service.queue) as queue:
            queue.prepare(identifier, formats.fingerprint(self.source), ["1.png", "2.png"])
            queue.store_analysis(identifier, 1, saved)
            queue.store_draft(identifier, 1, {"translations": []})
            queue.move(identifier, "running", ("queued",))
            output = Path(queue.get(identifier)["output"])
            work = work_directory(queue.get(identifier))
        self.assertEqual(self.service.restart_stage(identifier, "ocr", ""), identifier)
        with Queue(self.service.queue) as queue:
            job = queue.get(identifier)
            self.assertEqual(job["status"], "queued")
            self.assertTrue(queue.pages(identifier)[0]["analysis"])
            _run(queue, job)
            self.assertEqual(len(queue.list()), 1)
            self.assertEqual(Path(queue.get(identifier)["output"]), output)
            self.assertEqual(queue.draft_numbers(identifier), {1, 2})
            self.assertNotIn("old", json.loads(queue.pages(identifier)[0]["analysis"]))
        self.assertEqual([p.read_bytes() for p in sorted(self.source.iterdir())], originals)
        self.assertTrue(published_pdf(output))
        self.assertFalse(work.exists())
        self.assertEqual(work.name, output.name)

    def test_render_one_page_of_finished_chapter_reuses_unselected_page(self):
        identifier = self.add()
        with Queue(self.service.queue) as queue:
            _run(queue, queue.get(identifier))
            job = queue.get(identifier)
            output = Path(job["output"])
            old_drafts = queue.drafts(identifier)
            retained = queue.pages(identifier)[0]["result"]
        (output / "notes.txt").write_text("private", encoding="utf-8")
        page1 = (output / "pages" / "0001.png").read_bytes()
        self.assertEqual(self.service.restart_stage(identifier, "render", "2"), identifier)
        with (Queue(self.service.queue) as queue,
              patch("manga_translator.staged_chapter._engine", side_effect=AssertionError("Unwanted translation")),
              patch("manga_translator.staged_chapter._recognize_pages", side_effect=AssertionError("Unwanted OCR"))):
            _run(queue, queue.get(identifier))
            self.assertEqual(len(queue.list()), 1)
            self.assertEqual(queue.drafts(identifier), old_drafts)
            self.assertEqual(queue.pages(identifier)[0]["result"], retained)
        self.assertTrue(published_pdf(output))
        self.assertEqual((output / "notes.txt").read_text(encoding="utf-8"), "private")
        self.assertEqual((output / "pages" / "0001.png").read_bytes(), page1)
        self.assertTrue((output / "pages" / "0002.png").is_file())

    def test_abandoned_reservation_is_reused_but_active_and_work_are_not(self):
        first = self.add()
        with Queue(self.service.queue) as queue:
            original = Path(queue.get(first)["output"])
            queue.move(first, "cancelled", ("queued",))
        reused = self.add()
        with Queue(self.service.queue) as queue:
            self.assertEqual(Path(queue.get(reused)["output"]), original)
            queued = self.add()
            self.assertNotEqual(Path(queue.get(queued)["output"]), original)
            queue.move(reused, "cancelled", ("queued",))
            work_directory(queue.get(reused)).mkdir(parents=True)
            again = self.add()
            self.assertNotEqual(Path(queue.get(again)["output"]), original)

    def test_published_folder_with_foreign_pdf_is_not_moved_or_touched(self):
        identifier = self.add()
        with Queue(self.service.queue) as queue:
            output = Path(queue.get(identifier)["output"])
        output.mkdir(parents=True)
        other = output / "Kapitel 1 – source.pdf"
        other.write_bytes(b"not an app export")
        self.service.restart_stage(identifier, "ocr", "")
        with Queue(self.service.queue) as queue, self.assertRaisesRegex(ValueError, "PDF ohne passenden"):
            _run(queue, queue.get(identifier))
        self.assertEqual(other.read_bytes(), b"not an app export")

    def test_existing_hash_workspace_is_moved_on_restart_without_redownloading(self):
        identifier = self.add()
        with Queue(self.service.queue) as queue:
            row = queue.get(identifier)
            output = Path(row["output"])
            legacy = output.parent / f".{output.name}.{row['token'][:8]}.manga-work"
            import shutil
            shutil.copytree(self.source, legacy / "result" / "Originalseiten")
            settings = json.loads(row["settings"])
            settings["remote"] = {"provider": "mangadex", "chapter": "test"}
            with queue.db:
                queue.db.execute("UPDATE jobs SET settings=? WHERE id=?", (json.dumps(settings), identifier))
            queue.prepare(identifier, formats.fingerprint(self.source), ["1.png", "2.png"])
            queue.move(identifier, "paused", ("queued",))
        self.service.restart_stage(identifier, "ocr", "")
        with Queue(self.service.queue) as queue, patch("manga_translator.staged_chapter._download",
                                                       side_effect=AssertionError("Unwanted download")):
            _run(queue, queue.get(identifier))
        self.assertFalse(legacy.exists())
        self.assertEqual((output / "Originalseiten" / "1.png").read_bytes(),
                         (self.source / "1.png").read_bytes())
        self.assertTrue(published_pdf(output))

    def test_pdf_only_chapter_can_reexport_without_new_ocr_or_translation(self):
        self.service.save({**self.service.settings(), "keep_pages": False})
        identifier = self.add()
        with Queue(self.service.queue) as queue:
            _run(queue, queue.get(identifier))
            output = Path(queue.get(identifier)["output"])
            self.assertFalse((output / "pages").exists())
            saved = queue.drafts(identifier)
        self.service.restart_stage(identifier, "export", "")
        with (Queue(self.service.queue) as queue,
              patch("manga_translator.staged_chapter._engine", side_effect=AssertionError("Unwanted translation")),
              patch("manga_translator.staged_chapter._recognize_pages", side_effect=AssertionError("Unwanted OCR"))):
            _run(queue, queue.get(identifier))
            self.assertEqual(queue.drafts(identifier), saved)
        self.assertTrue(published_pdf(output))
        self.assertFalse((output / "pages").exists())
