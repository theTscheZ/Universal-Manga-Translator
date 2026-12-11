"""Context can confirm a weak Baberu reading without compromising the image."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw

from manga_translator import context, page
from manga_translator.jobs import job_settings
from manga_translator.ocr import Reading, Region


def candidate(text, x):
    words = [(4, 4, 38, 12)]
    return {"box": [x, 20, 70, 32], "original": text, "status": "offen", "reader": "baberu",
            "ocr_review_required": True, "reason": "wartet",
            "reading": dict(language="en", text=text, confidence=42, words=words, vertical=False)}


class ReviewEngine(context.ContextualTranslator):
    def __init__(self):
        self.calls = []

    def _chat(self, schema, instruction, payload, field):
        self.calls.append((instruction, payload, field))
        if field == "translations":
            return ["Warte hier." for _ in payload["translate_indices"]]
        return [{"index": n, "source": "" if "german" in schema["properties"]["bubbles"]["items"]["properties"]
                 else payload["bubble_layout"][n-1]["text"], "continues_previous": n > 1, "uncertain": n == 2,
                 **({"german": "Warte hier." if n == 1 else ""}
                    if "german" in schema["properties"]["bubbles"]["items"]["properties"] else {})}
                for n in payload["translate_indices"]]


class BaberuContextTests(TestCase):
    def test_unstable_weak_read_with_coordinates_becomes_review_candidate(self):
        image = Image.new("RGB", (240, 160), "white")
        ImageDraw.Draw(image).rectangle((51, 45, 70, 56), fill="black")
        region = Region((20, 20, 185, 110), np.full((110, 185), 255, np.uint8))
        legacy = Reading("en", "Wa1t", 41., [(30, 25, 21, 12)], False)
        with patch.object(page.ocr, "detect", return_value=[region]), \
             patch.object(page.panels, "reading_order", return_value=[(1, region)]), \
             patch.object(page.ocr, "readings", return_value=[legacy]), \
             patch.object(page.baberu, "read", side_effect=["WAIT HERE!", "STAY THERE!"]):
            result = page.recognize(image, "en", True, "", Path("."), False,
                                    diagnostics=True, baberu_reader=True)
        record, = result["regions"]
        self.assertEqual(record["status"], "offen")
        self.assertTrue(record["ocr_review_required"])
        self.assertEqual(record["original"], "WAIT HERE!")

    def test_one_combined_chatgpt_call_confirms_or_rejects_and_preserves_pixels(self):
        image = Image.new("RGB", (220, 100), "white")
        records = [candidate("WAIT HERE!", 10), candidate("XWQ QXX!", 100)]
        analysis = {"language": "en", "regions": records}
        ctx = context.ChapterContext({1: analysis}, job_settings(chatgpt_model="gpt-6-luna"), [])
        engine = ReviewEngine()
        german, transcript = ctx.translate(engine, 1, analysis)
        self.assertEqual(german, ["Warte hier.", None])
        self.assertFalse(transcript[0]["ocr_rejected"])
        self.assertTrue(transcript[1]["ocr_rejected"])
        self.assertEqual(len(engine.calls), 1)
        self.assertTrue(engine.calls[0][1]["bubble_layout"][0]["ocr_review_required"])
        self.assertIn("sprachlich sinnvoll", engine.calls[0][0])
        with patch.object(page, "detector") as det, patch.object(page.ocr, "detect", return_value=[]), \
             patch.object(page.render, "replace", return_value=("übersetzt", "Regular", "flach")) as render:
            for record in records:
                record["detector"] = "koharu"
            det.rectangle.return_value = Region(tuple(records[0]["box"]), np.full((32, 70), 255, np.uint8))
            out, results, _ = page.typeset(image, analysis, german, True, Path("."))
        self.assertEqual([r["status"] for r in results], ["übersetzt", "ocr_unsicher"])
        self.assertTrue(results[0]["ocr_context_confirmed"])
        render.assert_called_once()
        self.assertEqual(out.tobytes(), image.tobytes())

    def test_local_contextual_engine_only_translates_confirmed_and_keeps_ids(self):
        analysis = {"language": "en", "regions": [candidate("WAIT HERE!", 10), candidate("XWQ QXX!", 100)]}
        ctx = context.ChapterContext({1: analysis}, job_settings(ollama_model="local"), [])
        engine = ReviewEngine()
        result, _ = ctx.translate(engine, 1, analysis)
        self.assertEqual(result, ["Warte hier.", None])
        self.assertEqual(len(engine.calls), 2)
        self.assertEqual(engine.calls[1][1]["translate_indices"], [1])

    def test_non_contextual_engine_does_not_guess(self):
        analysis = {"language": "en", "regions": [candidate("WAIT HERE!", 10)]}
        ctx = context.ChapterContext({1: analysis}, job_settings(), [])
        engine = Mock()
        result, _ = ctx.translate(engine, 1, analysis)
        self.assertEqual(result, [None])
        engine.translate.assert_not_called()
