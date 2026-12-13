"""Regression coverage for chapter checkpoints, SFX and context boundaries."""

import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
from PIL import Image

from manga_translator.jobs import Queue
from manga_translator.translation import Bergamot
from manga_translator.wiki import wiki_note
from scripts.make_demo import make_page


ROOT = Path(__file__).resolve().parents[1]
ABORT_AFTER_FIRST_PAGE = """
import os
from manga_translator import __main__, jobs
store = jobs.Queue.store_result
def interrupt(self, job, number, result):
    store(self, job, number, result)
    if number == 1:
        os._exit(91)
jobs.Queue.store_result = interrupt
__main__.main()
"""


@contextmanager
def local_model(respond, review=None):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            context = json.loads(data["messages"][-1]["content"])
            requests.append((self.path, context))
            if context.get("stage") == "transcript":
                bubbles = [{"index": bubble["index"], "source": bubble["text"],
                            "continues_previous": False, "uncertain": False}
                           for bubble in context["bubble_layout"] if bubble["index"] in context["translate_indices"]]
                message = {"bubbles": review(bubbles) if review else bubbles}
            else:
                message = {"translations": [respond(text, context) for text in context["input"]]}
            payload = json.dumps({"message": {"content": json.dumps(message)}}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            thread.join()


class ChapterTests(unittest.TestCase):
    def test_bergamot_reads_comic_capitals_and_transfers_bold(self):
        with Bergamot(shutil.which("node"), ROOT / "scripts" / "translate.cjs") as engine:
            results = engine.translate("en", ["DO I REALLY HAVE TO SIT THROUGH THIS?", "This is my book."],
                                       emphasis=[(), ("my",)])
        self.assertIn("durchstehen", results[0])
        self.assertIn("**mein**", results[1])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.queue = self.directory / "queue.sqlite3"
        self.original = self.directory / "en.png"
        image, self.truth = make_page("en", None, 0)
        image.save(self.original)

    def cli(self, *args, status=0, script=None):
        cmd = [sys.executable, "-c", script] if script else [sys.executable, "-m", "manga_translator"]
        result = subprocess.run([*cmd, *map(str, args)], cwd=ROOT, capture_output=True,
                                encoding="utf-8", timeout=100)
        self.assertEqual(status, result.returncode, result.stdout + result.stderr)
        return result.stdout

    def queue_cli(self, *args, **kwargs):
        return self.cli("queue", "--queue-file", self.queue, *args, **kwargs)

    def run_chapter(self, source, output, *args, **kwargs):
        return self.cli(source, "-o", output, "--queue-file", self.queue, "--source", "en", *args, **kwargs)

    def report(self, output):
        return json.loads((output / "report.json").read_text(encoding="utf-8"))

    def test_interrupted_chapter_resumes_without_repeating_completed_ocr_and_render(self):
        folder = self.directory / "chapter"
        folder.mkdir()
        (folder / "2.png").write_bytes(self.original.read_bytes())
        (folder / "10.png").write_bytes(self.original.read_bytes())
        output = self.directory / "chapter-out"
        glossary = self.directory / "glossary.json"
        glossary.write_text('[{"language":"en","source":"storm","target":"Unwetter"}]', encoding="utf-8")
        self.run_chapter(folder, output, "--glossary", glossary, status=91, script=ABORT_AFTER_FIRST_PAGE)
        with Queue(self.queue) as queue:
            pages = queue.pages(1)
            self.assertTrue(all(item["analysis"] for item in pages))
            checkpoint = pages[0]["result"]
            self.assertIsNotNone(checkpoint)
            self.assertIsNone(pages[1]["result"])
        self.assertFalse(output.exists())
        log = self.queue_cli("run", 1)
        self.assertIn("Fortschritt übernommen", log)
        self.assertNotIn("OCR", log)
        with Queue(self.queue) as queue:
            self.assertEqual(queue.pages(1)[0]["result"], checkpoint)
            self.assertEqual(queue.get(1)["status"], "completed")
        report = self.report(output)
        self.assertEqual([page["source"] for page in report["pages"]], ["2.png", "10.png"])
        self.assertIn("Unwetter", report["pages"][0]["regions"][0]["german"])
        self.assertEqual(report["totals"]["sound_effects"], 2)
        self.assertTrue((output / report["pdf"]).is_file())
        self.assertFalse((output / "pages").exists())
        self.assertTrue(all("output" not in page for page in report["pages"]))
        self.assertFalse(list(self.directory.glob("*.manga-work")))

    def test_deleted_chapter_directory_reuses_previous_output_path(self):
        import shutil

        output = self.directory / "finished"
        self.run_chapter(self.original, output)
        shutil.rmtree(output)
        self.assertIn("missing", self.queue_cli("list"))
        self.run_chapter(self.original, output)
        self.assertTrue((output / self.report(output)["pdf"]).is_file())

    def test_click_inside_a_bubble_is_dialogue(self):
        from manga_translator import ocr, page

        region = ocr.Region((5, 5, 50, 40), np.full((40, 50), 255, dtype=np.uint8))
        ink = np.zeros((40, 50), dtype=bool)
        ink[5:15, 5:25] = True
        with (patch.object(ocr, "detect", return_value=[region]),
              patch.object(ocr, "positioning_ink", return_value=ink),
              patch.object(ocr, "positions", return_value=([(5, 5, 20, 10)], False)),
              patch.object(page.baberu, "read", return_value="Click!"), Image.open(self.original) as image):
            analysis = page.recognize(image, "en", True, None, ROOT / ".assets", False)
        self.assertEqual(analysis["regions"][0]["status"], "offen")

    def test_sound_effect_toggle_changes_only_the_safe_letters(self):
        off = self.directory / "sfx-off"
        output = self.directory / "sfx"
        self.run_chapter(self.original, off, "--keep-pages")
        self.run_chapter(self.original, output, "--translate-sfx", "--keep-pages")
        report = self.report(output)
        self.assertEqual(self.report(off)["totals"]["sound_effects"], 1)
        self.assertEqual(report["totals"]["sound_effects_translated"], 1)
        effect = next(item for item in report["pages"][0]["regions"] if item.get("sound_effect"))
        self.assertEqual(effect["german"].upper(), "KNALL!")
        with Image.open(self.original) as image:
            before = np.asarray(image)
        with Image.open(off / "pages" / "0001.png") as image:
            disabled = np.asarray(image)
        with Image.open(output / "pages" / "0001.png") as image:
            enabled = np.asarray(image)
        for index, (x1, y1, x2, y2) in enumerate(self.truth["sfx"]):
            np.testing.assert_array_equal(before[y1:y2, x1:x2], disabled[y1:y2, x1:x2])
            if index == 0:
                np.testing.assert_array_equal(before[y1:y2, x1:x2], enabled[y1:y2, x1:x2])
        x1, y1, x2, y2 = self.truth["sfx"][1]
        changed = np.any(enabled != disabled, axis=2)
        self.assertTrue(np.any(changed))
        changed[y1:y2, x1:x2] = False
        self.assertFalse(np.any(changed))

    def test_corrupt_page_is_reported_and_valid_pages_are_kept(self):
        archive = self.directory / "broken.cbz"
        with ZipFile(archive, "w") as file:
            file.write(self.original, "1.png")
            file.writestr("2.png", "invalid image")
            file.write(self.original, "3.png")
        output = self.directory / "broken-out"
        self.run_chapter(archive, output, status=1)
        self.assertFalse(output.exists())
        with Queue(self.queue) as queue:
            self.assertEqual(queue.get(1)["status"], "failed")
        report = self.report(self.directory / ".manga-work" / output.name)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual([page["source"] for page in report["pages"]], ["1.png", "3.png"])
        self.assertEqual(report["failed_pages"][0]["source"], "2.png")

    def test_queue_pause_resume_cancel(self):
        self.queue_cli("add", self.original, "-o", self.directory / "queued")
        self.queue_cli("pause", 1)
        self.assertIn("paused", self.queue_cli("list"))
        self.queue_cli("resume", 1)
        self.assertIn("queued", self.queue_cli("list"))
        self.queue_cli("cancel", 1)
        self.assertIn("cancelled", self.queue_cli("list"))

    def test_model_receives_chapter_context_and_no_later_wiki_notes(self):
        chapter = self.directory / "chapter"
        chapter.mkdir()
        for number in (1, 2):
            (chapter / f"{number}.png").write_bytes(self.original.read_bytes())
        notes = self.directory / "wiki.json"
        notes.write_text(json.dumps([
            {"known_by": 2, "text": "Früh bekannte Information", "source": "https://example.org"},
            {"known_by": 6, "text": "Später Spoiler", "source": "https://example.org"},
        ]), encoding="utf-8")
        output = self.directory / "context-out"
        with local_model(lambda *_: "Wir warten noch.") as (url, requests):
            self.run_chapter(chapter, output, "--chapter", 3, "--context", notes,
                             "--ollama-model", "test", "--ollama-url", url)
        self.assertEqual(len(requests), 4)
        for endpoint, payload in requests:
            self.assertEqual(endpoint, "/api/chat")
            self.assertEqual(payload["translate_indices"], [1, 2])
            if payload.get("stage") != "transcript":
                self.assertEqual([bubble["text"] for bubble in payload["bubble_layout"]], payload["input"])
                self.assertEqual([bubble["index"] for bubble in payload["dialogue_transcript"]], [1, 2])
            self.assertEqual([page["page"] for page in payload["chapter_text"]], [1, 2])
            self.assertEqual([note["text"] for note in payload["source_notes"]], ["Früh bekannte Information"])
        self.assertEqual(self.report(output)["totals"]["translated"], 4)

    def test_compact_ollama_retry_keeps_order_and_reports_unreadable_size(self):
        long_text = "Ein ziemlich langer deutscher Satz mit mehreren Wörtern. " * 18
        output = self.directory / "compact-out"
        with local_model(lambda *_: long_text) as (url, requests):
            self.run_chapter(self.original, output, "--ollama-model", "test", "--ollama-url", url)

        self.assertEqual(len(requests), 3)
        _, first, retry = [payload for _, payload in requests]
        self.assertTrue(retry["compact"])
        self.assertEqual(retry["translate_indices"], first["translate_indices"])
        self.assertEqual(retry["bubble_layout"], first["bubble_layout"])
        report = self.report(output)
        self.assertEqual(report["totals"]["translated"], 0)
        self.assertEqual(report["totals"]["tight_typesetting"], 0)
        self.assertEqual(report["totals"]["uncertain"], 2)

    def test_dialogue_review_changes_only_certain_source_and_preserves_bubble_ids(self):
        output = self.directory / "reviewed-out"

        def review(bubbles):
            bubbles[0]["source"] += "!"
            bubbles[1].update(source="Invented text", uncertain=True, continues_previous=True)
            return bubbles

        with local_model(lambda *_: "Wir warten noch.", review=review) as (url, requests):
            self.run_chapter(self.original, output, "--ollama-model", "test", "--ollama-url", url)

        _, translation = [payload for _, payload in requests]
        page = self.report(output)["pages"][0]
        transcript = page["dialogue_transcript"]
        self.assertEqual(transcript, translation["dialogue_transcript"])
        self.assertEqual([entry["group"] for entry in transcript], [1, 1])
        self.assertEqual(translation["input"], [transcript[0]["original"] + "!", transcript[1]["original"]])
        self.assertTrue(transcript[1]["uncertain"])
        self.assertEqual([item["bubble_index"] for item in page["regions"] if item["status"] == "übersetzt"],
                         [1, 2])

    def test_invalid_transcript_keeps_original_ocr_and_does_not_block_translation(self):
        output = self.directory / "unreviewed-out"
        with local_model(lambda *_: "Wir warten noch.", review=lambda bubbles: bubbles[::-1]) as (url, requests):
            self.run_chapter(self.original, output, "--ollama-model", "test", "--ollama-url", url)

        _, translation = [payload for _, payload in requests]
        transcript = self.report(output)["pages"][0]["dialogue_transcript"]
        self.assertFalse(any(item["reviewed"] for item in transcript))
        self.assertEqual(translation["input"], [item["original"] for item in transcript])

    def test_dialogue_group_stays_together_across_request_boundary(self):
        from manga_translator.context import ChapterContext, Ollama
        from manga_translator.jobs import job_settings

        analysis = {"language": "en", "regions": [{"status": "offen", "original": f"Bubble {index}"}
                                                for index in range(1, 19)]}

        def review(bubbles):
            for bubble in bubbles:
                bubble["continues_previous"] = bubble["index"] == 17
            return bubbles

        with local_model(lambda text, _: text, review=review) as (url, requests):
            context = ChapterContext({1: analysis}, job_settings(ollama_model="test"), [])
            translations, transcript = context.translate(Ollama(url, "test"), 1, analysis)

        translated_indices = [payload["translate_indices"] for _, payload in requests if "input" in payload]
        self.assertEqual(translated_indices, [list(range(1, 16)), [16, 17, 18]])
        self.assertEqual([entry["group"] for entry in transcript[-3:]], [16, 16, 18])
        self.assertEqual(translations, [region["original"] for region in analysis["regions"]])

    def test_non_latin_output_is_retried_and_visible_artifacts_are_cleaned(self):
        output = self.directory / "characters-out"

        def respond(text, context):
            return "Grüße\u200b &amp; Spaß 😊" if "compact" in context else "Grüße 漢字"

        with local_model(respond) as (url, requests):
            self.run_chapter(self.original, output, "--ollama-model", "test", "--ollama-url", url)

        self.assertEqual(len(requests), 3)
        self.assertFalse(requests[-1][1]["compact"])
        regions = self.report(output)["pages"][0]["regions"]
        self.assertEqual([item["german"] for item in regions if item["status"] == "übersetzt"],
                         ["Grüße & Spaß", "Grüße & Spaß"])

    def test_memory_and_glossary_include_only_previous_chapters(self):
        records = [{"language": "en", "regions": [
            {"original": "We met Rowan.", "german": "Wir trafen Rowan.", "status": "übersetzt"},
            {"original": "We trust Rowan.", "german": "Wir vertrauen Rowan.", "status": "übersetzt"},
        ]}]
        with Queue(self.queue) as queue:
            for chapter in (2, 8):
                output = self.directory / f"series-{chapter}"
                settings = {"series": "Testreihe", "chapter": chapter,
                            "glossary": [{"source": "Watchtower", "target": f"Wachturm {chapter}"}]}
                job = queue.add(self.original, output, settings)
                queue.move(job, "running", ("queued",))
                queue.publish(job, None, output, {"status": "completed", "pages": records}, settings)
            self.assertEqual(len(queue.memories("Testreihe", 4)), 2)
            terms = {(item["language"], item["source"]): item["german"]
                     for item in queue.glossary("Testreihe", 4)}
            self.assertEqual(terms, {("en", "Rowan"): "Rowan", ("*", "Watchtower"): "Wachturm 2"})
            self.assertEqual(queue.memories("Testreihe", 2), [])

    def test_wiki_ranks_later_passages_within_the_spoiler_boundary(self):
        from manga_translator.context import ChapterContext

        settings = {"chapter": 3, "ollama_model": "test", "glossary": [], "context": [
            {"known_by": 3, "text": ("Einleitung ohne Treffer. " * 120) + "\nRowan bewacht den Turm."},
            {"known_by": 4, "text": "Rowan kennt den Spoiler."},
        ]}
        notes = ChapterContext({}, settings, []).model_context(1, "en", ["Where is Rowan?"])["source_notes"]
        self.assertEqual(notes[0]["text"], "Rowan bewacht den Turm.")
        self.assertTrue(all("Spoiler" not in note["text"] for note in notes))

    def test_mediawiki_imports_later_sections(self):
        article = "<p>Ein <b>Wachturm</b><sup>[1]</sup> im Gebirge.</p><h2>Später</h2><p>Spoiler.</p>"
        with patch("manga_translator.wiki.urlopen") as mock:
            mock.return_value.__enter__.return_value.read.return_value = json.dumps(
                {"parse": {"text": article}}
            ).encode()
            note = wiki_note("https://example.org/wiki/Der_Turm", 3)
        self.assertEqual(note["text"], "Ein Wachturm im Gebirge.\nSpäter\nSpoiler.")
        self.assertEqual(note["known_by"], 3)
        self.assertNotIn("&section=", mock.call_args.args[0].full_url)


if __name__ == "__main__":
    unittest.main()
