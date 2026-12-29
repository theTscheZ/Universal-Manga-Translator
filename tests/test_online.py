"""Integration checks with public API response fixtures and real local translation."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit

import numpy as np
from PIL import Image

from manga_translator import models
from manga_translator.__main__ import _run
from manga_translator.desktop_service import DesktopService, chapter_range
from manga_translator.jobs import Queue
from manga_translator.providers import MangaDex
from scripts.make_demo import make_page


MANGA_ID = "7e0f9f43-aaf7-4a05-87cc-ced156f8cd4a"
CHAPTER_ID = "0ddc8140-452d-11ed-b878-0242ac120002"
GERMAN_ID = "0ddc8140-452d-11ed-b878-0242ac120003"


def manga_document():
    return {"id": MANGA_ID, "attributes": {"title": {"en": "Storm over Vale"}, "originalLanguage": "en",
                                          "description": {"en": "A story from the mountains."}},
            "relationships": [{"type": "cover_art", "attributes": {"fileName": "cover.jpg"}}]}


def chapter_document(identifier=CHAPTER_ID, lang="en"):
    return {"id": identifier, "attributes": {"chapter": "2.5", "volume": "1", "title": "The signal",
                                             "translatedLanguage": lang, "pages": 2, "externalUrl": None},
            "relationships": [{"type": "manga", "id": MANGA_ID}]}


class OnlineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / "sample.png"
        make_page("en", None, 0)[0].save(self.data)
        self.downloads = []
        self.queue = self.root / "queue.sqlite3"
        self.service = DesktopService(self.queue)
        self.service.save({"library": str(self.root / "library"), "model": "",
                           "preferred_language": "en", "keep_german": True, "keep_pages": True})

    def remote(self, url, _):
        path = urlsplit(url).path
        if path == "/manga":
            response = {"data": [manga_document()]}
        elif path == f"/manga/{MANGA_ID}":
            response = {"data": manga_document()}
        elif path == f"/manga/{MANGA_ID}/feed":
            response = {"data": [chapter_document(), chapter_document(GERMAN_ID, "de")], "total": 2}
        elif path == f"/chapter/{CHAPTER_ID}":
            response = {"data": chapter_document()}
        elif path.startswith("/at-home/server/"):
            response = {"baseUrl": "https://uploads.mangadex.org",
                        "chapter": {"hash": "012a", "data": ["one.png", "two.png"]}}
        elif path.startswith("/data/012a/"):
            self.downloads.append(path)
            return self.data.read_bytes()
        else:
            raise AssertionError(url)
        return json.dumps({"result": "ok", **response}).encode()

    def test_title_search_chapter_link_translation_and_german_original(self):
        with patch.object(MangaDex, "_get", side_effect=self.remote):
            titles = self.service.provider.search("Storm")
            self.assertEqual(titles[0].title, "Storm over Vale")
            manga, linked = self.service.provider.resolve(f"https://mangadex.org/chapter/{CHAPTER_ID}/1")
            chapters = self.service.provider.chapters(manga.id)
            self.assertEqual(linked.id, chapters[0].id)
            self.assertEqual(len(chapter_range(chapters, "2", "2.5")), 2)
            ids, skipped = self.service.add_online(manga, chapters, True)
            self.assertEqual((ids, skipped), ([1, 2], []))
            self.assertEqual(self.service.add_online(manga, chapters, True)[0], [])
            with Queue(self.queue) as queue:
                for identifier in ids:
                    _run(queue, queue.get(identifier))
                jobs = [dict(queue.get(identifier)) for identifier in ids]
        first, second = [Path(job["output"]) for job in jobs]
        first_report = json.loads((first / "report.json").read_text())
        self.assertEqual(first_report["totals"]["sound_effects_translated"], 2)
        self.assertEqual(first_report["source_metadata"]["chapter_id"], CHAPTER_ID)
        self.assertEqual(first_report["pdf"], "Kapitel 2.5 – The signal.pdf")
        self.assertTrue((first / first_report["pdf"]).is_file())
        second_report = json.loads((second / "report.json").read_text())
        self.assertEqual(second_report["status"], "completed")
        self.assertEqual(second_report["engine"], "Deutsches Original")
        self.assertTrue((second / second_report["pdf"]).is_file())
        with Image.open(second / "pages" / "0001.png") as original, Image.open(self.data) as sample:
            np.testing.assert_array_equal(np.asarray(original), np.asarray(sample))

    def test_missing_pdf_can_be_enqueued_again_without_id_labels(self):
        manga = MangaDex._manga(manga_document())
        chapter = MangaDex._chapter(chapter_document())
        [identifier], _ = self.service.add_online(manga, [chapter], False)
        with patch.object(MangaDex, "_get", side_effect=self.remote):
            with Queue(self.queue) as queue:
                job = queue.get(identifier)
                _run(queue, job)
                output = Path(job["output"])
        self.assertEqual(output.parent.parent.name, "Storm over Vale")
        self.assertEqual(output.name, "Kapitel 2.5 – The signal")
        self.assertEqual(self.service.jobs()[0]["status"], "completed")
        pdf = output / "Kapitel 2.5 – The signal.pdf"
        pdf.unlink()
        self.assertEqual(self.service.jobs()[0]["status"], "missing")
        new, skipped = self.service.add_online(manga, [chapter], False)
        self.assertEqual(len(new), 1)
        self.assertEqual(skipped, [])
        self.assertEqual(self.service.jobs()[-1]["status"], "queued")
        self.assertEqual(Path(self.service.jobs()[-1]["output"]).name, "Kapitel 2.5 – The signal (2)")

    def test_discovery_ignores_stale_status_without_chapter_files(self):
        manga = MangaDex._manga(manga_document())
        chapter = MangaDex._chapter(chapter_document())
        [identifier], _ = self.service.add_online(manga, [chapter], False)
        from manga_translator.workflow import work_directory
        with Queue(self.queue) as queue:
            row = queue.get(identifier)
            originals = work_directory(row) / "result" / "Originalseiten"
            originals.mkdir(parents=True)
            (originals / "manifest.json").touch()
            queue.prepare(identifier, "old", ["one.png"])
            queue.store_analysis(identifier, 1, {"regions": []})
            queue.move(identifier, "cancelled", ("queued",))
        job = self.service.jobs()[0]
        self.assertEqual(job["status"], "cancelled")
        self.assertIsNone(job["catalog_status"])
        page = originals / "one.PNG"
        page.write_bytes(self.data.read_bytes())
        self.assertEqual(self.service.jobs()[0]["catalog_status"], "cancelled")
        page.unlink()
        with Queue(self.queue) as queue:
            queue.move(identifier, "paused", ("cancelled",))
        self.assertIsNone(self.service.jobs()[0]["catalog_status"])
        new, skipped = self.service.add_online(manga, [chapter], False)
        self.assertEqual((len(new), skipped), (1, []))
        self.assertEqual(self.service.jobs()[-1]["catalog_status"], "queued")

    def test_discovery_displays_no_status_for_missing_job_without_hiding_older_pdf(self):
        from manga_translator.desktop import Desktop
        app = object.__new__(Desktop)
        chapter = MangaDex._chapter(chapter_document())
        app.chapters = [chapter]
        app.chapter_tree = MagicMock()
        app.lang_filter = MagicMock()
        app.lang_filter.get.return_value = "Alle Sprachen"
        options = {"remote": {"chapter": chapter.id}}
        missing = dict(options=options, status="cancelled", catalog_status=None)
        with patch("manga_translator.desktop._set_rows") as rows:
            app.jobs = {2: missing}
            app._show_chapters()
            self.assertEqual(rows.call_args.args[1][0][1][-1], "")
            app.jobs = {1: dict(options=options, catalog_status="completed"), 2: missing}
            app._show_chapters()
            self.assertEqual(rows.call_args.args[1][0][1][-1], "Fertig")

    def test_fresh_manga_run_never_reuses_current_chapter_checkpoints(self):
        from manga_translator import chapter as pipeline
        from manga_translator import staged_chapter
        manga = MangaDex._manga(manga_document())
        chapter = MangaDex._chapter(chapter_document())
        [old], _ = self.service.add_online(manga, [chapter], False)
        with patch.object(MangaDex, "_get", side_effect=self.remote):
            with Queue(self.queue) as queue:
                previous = dict(queue.get(old))
                _run(queue, previous)
                self.assertEqual(len(queue.checkpoints(old)), 2)
                self.assertEqual(len(queue.drafts(old)), 2)
        old_pdf = Path(previous["output"]) / "Kapitel 2.5 – The signal.pdf"
        original_pdf = old_pdf.read_bytes()
        prefs = self.service.settings()
        self.service.save({**prefs, "auto_steps": []})
        [fresh], _ = self.service.add_online(manga, [chapter], False, fresh=True)
        self.assertEqual(self.service.add_online(manga, [chapter], False, fresh=True)[0], [])
        self.downloads.clear()
        with (patch.object(MangaDex, "_get", side_effect=self.remote),
              patch.object(pipeline.page, "recognize", wraps=pipeline.page.recognize) as recognize,
              patch.object(staged_chapter, "_draft_page", wraps=staged_chapter._draft_page) as translate):
            with Queue(self.queue) as queue:
                new = queue.get(fresh)
                self.assertNotEqual(new["output"], previous["output"])
                self.assertEqual(dict(queue.workflow(fresh)), {"stage": "download", "mode": "full"})
                self.assertFalse(queue.checkpoints(fresh))
                self.assertFalse(queue.drafts(fresh))
                _run(queue, new)
                self.assertIn(queue.get(fresh)["status"], {"completed", "completed_with_warnings"})
            self.assertEqual(recognize.call_count, 2)
            self.assertEqual(translate.call_count, 2)
        self.assertEqual(len(self.downloads), 2)
        self.assertEqual(old_pdf.read_bytes(), original_pdf)

    def test_local_reading_direction_is_per_job(self):
        self.service.add_local(self.data, "West", "en", False, right_to_left=False)
        self.service.add_local(self.data, "East", "en", False)
        directions = {j["options"]["catalog"]["manga"]: j["options"]["direction"]
                      for j in self.service.jobs()}
        self.assertEqual(directions, {"West": "ltr", "East": "rtl"})

    def test_series_profile_is_snapshotted_into_local_and_online_jobs(self):
        manga = MangaDex._manga(manga_document())
        chapter = MangaDex._chapter(chapter_document())
        profile = {"glossary": [{"source": "signal", "target": "Feuerzeichen"}],
                   "context": [{"text": "Vale leitet die Wache.", "known_by": 2}]}
        self.service.save_series_profile(manga.id, profile)
        self.service.save_series_profile(self.service.local_series("Storm over Vale"), profile)
        self.service.add_online(manga, [chapter], False)
        self.service.add_local(self.data, "Storm over Vale", "en", False, "3", "Der Turm")
        for job in self.service.jobs():
            self.assertEqual(job["options"]["glossary"], profile["glossary"])
            self.assertEqual(job["options"]["context"], profile["context"])
        self.service.save_series_profile(manga.id, {"glossary": [], "context": []})
        self.assertEqual(self.service.jobs()[0]["options"]["context"], profile["context"])

    def test_at_home_uses_existing_pages_after_interruption(self):
        with patch.object(MangaDex, "_get", side_effect=self.remote):
            original = self.root / "download"
            provider = self.service.provider
            self.assertFalse(provider.download(CHAPTER_ID, original, lambda *_: None,
                                               lambda: len(self.downloads) < 1))
            self.assertTrue(provider.download(CHAPTER_ID, original, lambda *_: None, lambda: True))
            self.assertEqual(self.downloads, ["/data/012a/one.png", "/data/012a/two.png"])
        with patch.object(MangaDex, "_get", side_effect=AssertionError("expected cached import")):
            self.assertTrue(provider.download(CHAPTER_ID, original, lambda *_: None, lambda: True))

    def test_link_validation_and_recommendation(self):
        with self.assertRaises(ValueError):
            self.service.provider.resolve(f"https://unrelated.example/title/{MANGA_ID}")
        self.assertEqual(models.recommend(6), "")
        self.assertEqual(models.recommend(8), "qwen3:4b")
        self.assertEqual(models.recommend(16), "qwen3:8b")
        with self.assertRaises(ValueError):
            models.validate_model("qwen3:4b-cloud")


    def test_model_install_progress_and_qwen_chat_request(self):
        updates = []
        response = [b'{"status":"pulling","total":10,"completed":5}\n', b'{"status":"success"}\n']
        with (patch.object(models, "ensure_server", return_value=[]) as ensure,
              patch.object(models, "installed_models", return_value=["qwen3:4b"]),
              patch.object(models, "_request") as pull):
            pull.return_value.__enter__.return_value = response
            models.pull("qwen3:4b", updates.append)
        ensure.assert_called_once_with(install=True)
        self.assertIn("Modell wird geladen · 50 %", updates)
        pull.assert_called_once_with("/api/pull", {"model": "qwen3:4b", "stream": True}, timeout=180)

        with (patch.object(models, "ensure_server", return_value=["qwen3:4b"]),
              patch("manga_translator.context.build_opener") as client):
            reply = client.return_value.open.return_value.__enter__.return_value
            reply.read.return_value = json.dumps({
                "message": {"content": json.dumps({"translations": ["Die Laterne brennt noch."]})}
            }).encode("utf-8")
            self.assertEqual(models.test_model("qwen3:4b"), "Die Laterne brennt noch.")
            request = client.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
            self.assertIs(json.loads(request.data)["think"], False)


if __name__ == "__main__":
    unittest.main()
