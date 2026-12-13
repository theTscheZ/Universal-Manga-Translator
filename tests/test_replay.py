"""Partial test copies never alter the source job or its existing PDF."""

import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pypdfium2 as pdfium

from manga_translator.__main__ import _run
from manga_translator.desktop_service import DesktopService
from manga_translator.exports import published_pdf
from manga_translator.jobs import Queue
from manga_translator.replay import page_selection, rendered_directory
from scripts.make_demo import make_page


class ReplayTests(TestCase):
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
        self.save()

    def save(self, model="", auto_steps=None):
        data = {"library": str(self.root / "library"), "model": model, "keep_pages": True}
        if auto_steps is not None:
            data["auto_steps"] = auto_steps
        self.service.save(data)

    def run_job(self, identifier):
        with Queue(self.service.queue) as queue:
            _run(queue, queue.get(identifier))
        return next(job for job in self.service.jobs() if job["id"] == identifier)

    def test_strict_page_ranges(self):
        self.assertEqual(page_selection("4, 2–3, 3", 5), [2, 3, 4])
        self.assertEqual(page_selection("", 3), [1, 2, 3])
        self.assertEqual(page_selection("3–", 5), [3, 4, 5])
        for invalid in ("0", "7", "4-2", "1,", "1;2", "1-999999"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                page_selection(invalid, 5)

    def test_can_ocr_only_page_two_when_other_pages_have_no_results(self):
        self.save(auto_steps=[])
        identifier = self.service.add_local(self.source, "Example", "en", False)
        self.run_job(identifier)
        with self.assertRaisesRegex(ValueError, "Texterkennung fehlt"):
            self.service.replay_stage(identifier, "translate", "2")
        variation = self.service.replay_stage(identifier, "ocr", "2")
        with patch("manga_translator.staged_chapter._engine", side_effect=AssertionError("OCR opened translator")):
            job = self.run_job(variation)
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", "translate"))
        with Queue(self.service.queue) as queue:
            self.assertEqual([bool(row["analysis"]) for row in queue.pages(variation)], [False, True])
            self.assertEqual(queue.progress(identifier)["recognized"], 0)

    def test_next_uses_only_original_test_pages_even_when_other_pages_already_have_ocr(self):
        self.save(auto_steps=["ocr"])
        identifier = self.service.add_local(self.source, "Example", "en", False)
        parent = self.run_job(identifier)
        self.assertEqual((parent["status"], parent["next_stage"]), ("waiting", "translate"))
        test = self.service.replay_stage(identifier, "ocr", "2")
        self.run_job(test)

        # Older builds could save a global/stale next stage. No new test copy is needed.
        with Queue(self.service.queue) as queue, queue.db:
            queue.db.execute("UPDATE workflow SET stage='ocr', mode='auto' WHERE job=?", (test,))
        self.assertEqual(self.service.jobs()[-1]["next_stage"], "translate")
        self.assertEqual(self.service.schedule_stage([test], "next"), ([test], []))
        with patch("manga_translator.staged_chapter._recognize_pages",
                   side_effect=AssertionError("Next should translate, not restart OCR")):
            job = self.run_job(test)
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", "render"))
        with Queue(self.service.queue) as queue:
            self.assertEqual(queue.draft_numbers(test), {2})
            self.assertFalse(queue.draft_numbers(identifier))
        self.assertEqual(self.service.schedule_stage([test], "next"), ([test], []))
        with patch("manga_translator.staged_chapter._engine", side_effect=AssertionError("Unexpected translation")):
            job = self.run_job(test)
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", "export"))
        self.assertEqual([path.name for path in rendered_directory(job, job["options"]).glob("*.png")], ["0002.png"])
        self.assertEqual(job["progress"]["pages"], 1)
        self.assertEqual(self.service.schedule_stage([test], "next"), ([test], []))
        job = self.run_job(test)
        output = Path(job["output"])
        with pdfium.PdfDocument(published_pdf(output)) as pdf:
            self.assertEqual(len(pdf), 1)
        report = json.loads((output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual([page["number"] for page in report["pages"]], [2])

    def test_full_keeps_sparse_test_scope(self):
        import shutil
        shutil.copyfile(self.source / "2.png", self.source / "3.png")
        self.save(auto_steps=[])
        identifier = self.service.add_local(self.source, "Example", "en", False)
        self.run_job(identifier)
        test = self.service.replay_stage(identifier, "ocr", "1, 3")
        self.assertEqual(self.service.schedule_stage([test], "full"), ([test], []))
        job = self.run_job(test)
        output = Path(job["output"])
        self.assertIn(job["status"], {"completed", "completed_with_warnings"})
        with Queue(self.service.queue) as queue:
            self.assertEqual(queue.draft_numbers(test), {1, 3})
            self.assertIsNone(queue.pages(test)[1]["analysis"])
            self.assertIsNone(queue.pages(test)[1]["result"])
        with pdfium.PdfDocument(published_pdf(output)) as pdf:
            self.assertEqual(len(pdf), 2)
        report = json.loads((output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual([page["number"] for page in report["pages"]], [1, 3])

    def test_ocr_test_can_change_the_detector_without_changing_original_job(self):
        identifier = self.service.add_local(self.source, "Example", "en", False)
        with Queue(self.service.queue) as queue:
            queue.move(identifier, "waiting", ("queued",))
        self.service.save({**self.service.settings(), "koharu_detector": True})
        copy = self.service.replay_stage(identifier, "ocr", "2")
        jobs = {job["id"]: job for job in self.service.jobs()}
        self.assertFalse(jobs[identifier]["options"]["koharu_detector"])
        self.assertTrue(jobs[copy]["options"]["koharu_detector"])

    def test_translate_and_render_page_two_on_test_copies_preserve_source_and_pdf(self):
        identifier = self.service.add_local(self.source, "Example", "en", False, "1")
        original = self.run_job(identifier)
        output = Path(original["output"])
        pdf = published_pdf(output)
        pdf_before = pdf.read_bytes()
        page_one = (output / "pages" / "0001.png").read_bytes()
        page_two = (output / "pages" / "0002.png").read_bytes()
        with Queue(self.service.queue) as queue:
            before = queue.drafts(identifier)
            memory = [tuple(row) for row in queue.memories(original["options"]["series"], 2)]
        self.save(model="test")

        class Translator:
            def translate(self, _, texts, **kwargs):
                return ["Wir warten noch." for _ in texts]

        variant = self.service.replay_stage(identifier, "translate", "2")
        with (patch("manga_translator.staged_chapter._engine", return_value=nullcontext(Translator())) as engine,
              patch("manga_translator.staged_chapter._recognize_pages", side_effect=AssertionError("Unexpected OCR")),
              patch("manga_translator.staged_chapter._typeset_page", side_effect=AssertionError("Unexpected render"))):
            test = self.run_job(variant)
        self.assertEqual(engine.call_args.args[0]["ollama_model"], "test")
        self.assertEqual((test["status"], test["next_stage"]), ("waiting", "render"))
        with Queue(self.service.queue) as queue:
            drafted = queue.drafts(variant)
            self.assertEqual(drafted[1], before[1])
            self.assertNotEqual(drafted[2], before[2])
            self.assertEqual(queue.drafts(identifier), before)

        render = self.service.replay_stage(variant, "render", "2")
        with patch("manga_translator.staged_chapter._engine", side_effect=AssertionError("Unexpected translation")):
            rendered = self.run_job(render)
        pages = rendered_directory(rendered, rendered["options"])
        self.assertEqual((rendered["status"], rendered["next_stage"]), ("waiting", "export"))
        self.assertFalse((pages / "0001.png").exists())
        self.assertEqual((output / "pages" / "0001.png").read_bytes(), page_one)
        self.assertNotEqual((pages / "0002.png").read_bytes(), page_two)
        self.assertEqual(self.service.schedule_stage([render], "export"), ([render], []))
        exported = self.run_job(render)
        self.assertTrue(published_pdf(Path(exported["output"])))
        self.assertEqual(pdf.read_bytes(), pdf_before)
        self.assertEqual((output / "pages" / "0002.png").read_bytes(), page_two)
        report = json.loads((Path(exported["output"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["test"]["pages"], [2])
        with Queue(self.service.queue) as queue:
            self.assertEqual([tuple(row) for row in queue.memories(original["options"]["series"], 2)], memory)

    def test_render_reuses_matching_german_from_legacy_page_report(self):
        identifier = self.service.add_local(self.source, "Example", "en", False)
        original = self.run_job(identifier)
        pdf = published_pdf(Path(original["output"]))
        before = pdf.read_bytes()
        with Queue(self.service.queue) as queue, queue.db:
            queue.db.execute("DELETE FROM translated_pages WHERE job=?", (identifier,))
        copy = self.service.replay_stage(identifier, "render", "2")
        with patch("manga_translator.staged_chapter._engine", side_effect=AssertionError("Unexpected translation")):
            job = self.run_job(copy)
        self.assertEqual((job["status"], job["next_stage"]), ("waiting", "export"))
        output = rendered_directory(job, job["options"])
        self.assertTrue((output / "0002.png").is_file())
        self.assertFalse((output / "0001.png").exists())
        self.assertEqual(pdf.read_bytes(), before)

    def test_rejects_modified_source_when_reusing_old_geometry(self):
        identifier = self.service.add_local(self.source, "Example", "en", False)
        original = self.run_job(identifier)
        make_page("en", None, 0)[0].resize((240, 260)).save(self.source / "2.png")
        with self.assertRaisesRegex(ValueError, "Originalseiten haben sich"):
            self.service.replay_stage(identifier, "render", "2")
        self.assertTrue(published_pdf(Path(original["output"])))
