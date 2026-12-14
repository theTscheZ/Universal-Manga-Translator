"""Checked model IDs must survive batching, fallback and resume."""
from contextlib import nullcontext, redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from manga_translator.context import ChapterContext, ContextualTranslator, InvalidPageBatch, ProviderUnavailable
from manga_translator.jobs import Queue, job_settings
from manga_translator.staged_chapter import _page_batches, _translate


def analysis(number, count=2, language="en"):
    return {"reader": "baberu", "language": language,
            "regions": [{"status": "offen", "original": f"Page {number} bubble {i}"}
                        for i in range(1, count + 1)]}


class Engine(ContextualTranslator):
    def __init__(self, fail_on=None, bad_ids=False):
        self.calls = []
        self.fail_on = fail_on
        self.bad_ids = bad_ids

    def _chat(self, schema, instruction, payload, field):
        self.calls.append(payload)
        if len(self.calls) == self.fail_on:
            raise ProviderUnavailable("Kontingent")
        def row(index, german):
            return {"index": index, "source": "", "uncertain": False, "continues_previous": False,
                    "german": german}
        if "pages" in payload:
            result = {bubble["response_id"]: {k: v for k, v in
                      row(bubble["index"], f"Seite {page['page']} Blase {bubble['index']}").items() if k != "index"}
                      for page in reversed(payload["pages"]) for bubble in reversed(page["bubble_layout"])}
            if self.bad_ids:
                result["fremder_schluessel"] = result.pop(next(iter(result)))
            return result
        return [row(i, f"Seite {payload['current_page']} Blase {i}") for i in payload["translate_indices"]]


class BatchTests(TestCase):
    def test_batch_uses_longest_glossary_term_and_preserves_a_split_title(self):
        settings = job_settings(chatgpt_model="test", glossary=[
            {"source": "Storm", "target": "Sturm"}, {"source": "Storm King", "target": "Sturmkönig"}])
        labels = [("STORM KING?!", 10), ("STORM", 130), ("KING", 250)]
        data = {"language": "en", "regions": [
            {"status": "offen", "display_lettering": True, "panel": 2, "box": [100, y, 150, 70],
             "original": text} for text, y in labels]}
        chapter = ChapterContext({1: data, 2: data}, settings, [], [
            {"language": "en", "source": "STORM KING", "german": "Wetterkönig"}])
        self.assertEqual(chapter.terms("en", "Storm King?!"), {"Storm King": "Sturmkönig"})
        self.assertEqual(len(chapter.terms("en", "Storm King and Storm")), 2)
        engine = Engine()
        reviewed = [{"index": i, "page": n, "source": "", "uncertain": False, "continues_previous": False,
                     "german": word} for n in (1, 2) for i, word in enumerate(("Wetterkönig?!", "Unwetter", "König"), 1)]
        with patch.object(engine, "review_pages", return_value=reviewed):
            output = chapter.translate_pages(engine, (1, 2))
        for n in (1, 2):
            self.assertEqual(output[n][0], ["Sturmkönig?!", "Sturm-", "König"])
        self.assertFalse(engine.calls)

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.queue = Queue(self.root / "jobs.db")
        self.addCleanup(self.queue.db.close)
        self.settings = job_settings(chatgpt_model="gpt-6-luna")
        self.job = self.queue.add(self.root / "original", self.root / "output", self.settings)
        self.queue.prepare(self.job, "test", [f"{i}.png" for i in range(1, 9)])
        self.queue.move(self.job, "running", ("queued",))
        self.descriptors = [(str(i), self.no_image) for i in range(1, 9)]
        for number in range(1, 9):
            self.queue.store_analysis(self.job, number, analysis(number))

    @staticmethod
    def no_image():
        raise AssertionError("This translation test must not load image data")

    def translate(self, engine, scope=None):
        with patch("manga_translator.staged_chapter._engine", return_value=nullcontext(engine)):
            _translate(self.queue, self.job, self.descriptors, self.settings, lambda *_: (None, None),
                       self.root / "assets", None, self.root / "pages", scope)

    def test_batch_planner_caps_groups_and_excludes_large_or_other_language_pages(self):
        data = {n: analysis(n, 24 if n < 4 else 2, "fr" if n >= 5 else "en") for n in range(1, 8)}
        data[4]["regions"][0]["original"] = "x" * 5201
        self.assertEqual(_page_batches([{"number": n} for n in data], data, lambda _: True),
                         {1: (1, 2), 5: (5, 6, 7)})

    def test_fewest_requests_and_balanced_tail_with_pairs_when_needed(self):
        expected = {1: [1], 2: [2], 5: [5], 6: [3, 3], 7: [4, 3], 8: [4, 4],
                    9: [5, 4], 10: [5, 5], 11: [4, 4, 3], 20: [5, 5, 5, 5]}
        for count, widths in expected.items():
            with self.subTest(count=count):
                data = {n: analysis(n) for n in range(1, count + 1)}
                plan = _page_batches([{"number": n} for n in data], data, lambda _: True)
                start = 1
                for width in widths:
                    self.assertEqual(plan.pop(start, (start,)), tuple(range(start, start + width)))
                    start += width
                self.assertFalse(plan)

    def test_two_adjacent_selected_pages_share_one_request(self):
        engine = Engine()
        self.translate(engine, {2, 3})
        self.assertEqual(len(engine.calls), 1)
        self.assertEqual([entry["page"] for entry in engine.calls[0]["pages"]], [2, 3])
        self.assertEqual(self.queue.draft_numbers(self.job), {2, 3})

    def test_single_and_sparse_replay_scope_excludes_other_pages(self):
        engine = Engine()
        self.translate(engine, {2})
        self.assertEqual([x["current_page"] for x in engine.calls], [2])
        self.assertEqual(self.queue.draft_numbers(self.job), {2})
        engine = Engine()
        self.translate(engine, {1, 2, 4, 5, 6})
        self.assertEqual(engine.calls[0]["current_page"], 1)
        self.assertEqual([page["page"] for page in engine.calls[1]["pages"]], [4, 5, 6])
        self.assertEqual(self.queue.draft_numbers(self.job), {1, 2, 4, 5, 6})
        for n, draft in self.queue.drafts(self.job).items():
            self.assertEqual(draft["translations"], [f"Seite {n} Blase 1", f"Seite {n} Blase 2"])

    def test_wrong_ids_fall_back_to_individual_original_pages(self):
        engine = Engine(bad_ids=True)
        with redirect_stderr(StringIO()) as log:
            self.translate(engine, {2, 3, 4})
        self.assertIn("Übersetze einzeln", log.getvalue())
        self.assertEqual([page["page"] for page in engine.calls[0]["pages"]], [2, 3, 4])
        self.assertEqual([data["current_page"] for data in engine.calls[1:]], [2, 3, 4])
        self.assertEqual(self.queue.drafts(self.job)[3]["translations"][0], "Seite 3 Blase 1")

    def test_foreign_page_and_missing_last_bubble_are_rejected(self):
        context = {"pages": [{"page": 2, "bubble_layout": [{"index": 1}]},
                             {"page": 3, "bubble_layout": [{"index": 1}]}]}
        for case in ("missing", "foreign", "bool", "blank"):
            with self.subTest(case=case):
                engine = Engine()
                row = {"source": "", "german": "Übersetzt.", "uncertain": False, "continues_previous": False}
                answer = {"p2_b1": dict(row), "p3_b1": dict(row)}
                if case == "missing":
                    answer.pop("p3_b1")
                elif case == "foreign":
                    answer["p4_b1"] = answer.pop("p3_b1")
                elif case == "bool":
                    answer["p2_b1"]["uncertain"] = 1
                else:
                    answer["p2_b1"]["german"] = "  "
                with patch.object(engine, "_chat", return_value=answer), self.assertRaises(InvalidPageBatch):
                    engine.review_pages("en", context)

    def test_quota_stop_does_not_retry_and_resume_preserves_completed_batch(self):
        engine = Engine(fail_on=2)
        with self.assertRaisesRegex(ProviderUnavailable, "Kontingent"):
            self.translate(engine)
        self.assertEqual(len(engine.calls), 2)
        first = self.queue.drafts(self.job)
        self.assertEqual(set(first), {1, 2, 3, 4})
        engine = Engine()
        self.translate(engine)
        self.assertEqual(len(engine.calls), 1)
        self.assertEqual([page["page"] for page in engine.calls[0]["pages"]], [5, 6, 7, 8])
        self.assertEqual({n: d for n, d in self.queue.drafts(self.job).items() if n <= 4}, first)
