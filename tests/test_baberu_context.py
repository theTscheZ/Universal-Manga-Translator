"""Only locally confirmed Baberu text goes to translation."""

import io
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw

from manga_translator import context, ocr_language, page
from manga_translator.jobs import job_settings
from manga_translator.ocr import Region


def candidate(text, x):
    words = [(4, 4, 38, 12)]
    return {"box": [x, 20, 70, 32], "original": text, "status": "offen", "reader": "baberu",
            "ocr_review_required": True, "reason": "wartet", "detector": "koharu",
            "reading": dict(language="en", text=text, confidence=42, words=words, vertical=False)}


def response(decisions):
    return io.StringIO(json.dumps({"message": {"content": json.dumps(decisions)}}))


class ReviewEngine(context.ContextualTranslator):
    def __init__(self):
        self.calls = []

    def _chat(self, schema, instruction, payload, field):
        self.calls.append((instruction, payload, field))
        return [{"index": n, "source": "", "continues_previous": False, "uncertain": False,
                 "german": "Warte hier."} for n in payload["translate_indices"]]


class BaberuContextTests(TestCase):
    def test_numeric_bracket_must_balance_before_local_review(self):
        broken = candidate("Height 184] cm", 20)
        broken["text_confirmed"] = True
        checkpoint = dict(broken)
        valid = candidate("Height [84] cm", 110)
        check = Mock(return_value=[True])
        page.finish_ocr_review({"language": "en", "regions": [broken, valid]}, check)
        check.assert_called_once_with("en", [valid["original"]])
        self.assertEqual(valid["status"], "offen")
        self.assertEqual(broken["status"], "ocr_unsicher")
        self.assertNotIn("text_confirmed", broken)
        self.assertNotIn("reading", broken)

        image = Image.new("RGB", (200, 120), "white")
        ImageDraw.Draw(image).text((24, 24), "Height [84] cm", fill="black")
        original = np.array(image)
        painted, records, _ = page.typeset(image, {"regions": [checkpoint]}, ["Höhe 184 cm"], True,
                                            Path("."), force_text_at_edge=True)
        self.assertEqual(records[0]["status"], "ocr_unsicher")
        np.testing.assert_array_equal(np.asarray(painted), original)

    def test_unstable_weak_read_with_coordinates_is_sent_to_local_check(self):
        image = Image.new("RGB", (240, 160), "white")
        ImageDraw.Draw(image).rectangle((51, 45, 70, 56), fill="black")
        region = Region((20, 20, 185, 110), np.full((110, 185), 255, np.uint8))
        check = Mock(return_value=[True])
        with patch.object(page.ocr, "detect", return_value=[region]), \
             patch.object(page.panels, "reading_order", return_value=[(1, region)]), \
             patch.object(page.ocr, "positions", return_value=([(30, 25, 21, 12)], False)), \
             patch.object(page.baberu, "read", side_effect=["WAIT HERE!", "STAY THERE!"]):
            result = page.recognize(image, "en", True, "", Path("."), False, diagnostics=True,
                                    baberu_plausibility=check)
        record, = result["regions"]
        self.assertEqual(record["status"], "offen")
        self.assertTrue(record["ocr_local_confirmed"])
        self.assertEqual(record["original"], "WAIT HERE!")
        check.assert_called_once_with("en", ["WAIT HERE!"])

    def test_chatgpt_only_sees_locally_confirmed_text_and_rejected_pixels_stay(self):
        image = Image.new("RGB", (220, 100), "white")
        records = [candidate("WAIT HERE!", 10), candidate("7OOO 0000 UUNT!", 100), candidate("DOOOON'T!", 130)]
        analysis = {"language": "en", "regions": records}
        checker = ocr_language.Plausibility()
        with patch.object(ocr_language.models, "ensure_server", return_value=["gemma3:1b"]), \
             patch.object(ocr_language.models, "_request", return_value=response({"3": "yes", "1": "yes", "2": "no"})) as send:
            page.finish_ocr_review(analysis, checker)
        self.assertEqual(send.call_args.args[0], "/api/chat")
        self.assertEqual(send.call_args.args[1]["model"], "gemma3:1b")
        ctx = context.ChapterContext({1: analysis, 2: analysis}, job_settings(chatgpt_model="gpt-6-luna"), [])
        engine = ReviewEngine()
        german, _ = ctx.translate(engine, 1, analysis)
        self.assertEqual(german, ["Warte hier.", "Warte hier."])
        self.assertEqual(len(engine.calls), 1)
        payload = engine.calls[0][1]
        self.assertNotIn("7OOO 0000 UUNT!", str(payload))
        self.assertNotIn("ocr_review_required", str(payload))
        self.assertEqual([item["text"] for item in payload["bubble_layout"]], ["WAIT HERE!", "DOOOON'T!"])
        with patch.object(page.ocr, "detect", return_value=[]), \
             patch.object(page.render, "replace", return_value=("übersetzt", "Regular", "flach")) as render:
            out, results, _ = page.typeset(image, analysis, german, True, Path("."))
        self.assertEqual([r["status"] for r in results], ["übersetzt", "ocr_unsicher", "übersetzt"])
        self.assertEqual(render.call_count, 2)
        self.assertEqual(out.tobytes(), image.tobytes())

    def test_no_model_or_invalid_reply_never_falls_back_to_chatgpt(self):
        for names, verdict in [(["gemma3:1b-cloud"], {"1": "yes"}),
                               (["gemma3:1b"], {"1": True}), (["gemma3:1b"], {"2": "yes"})]:
            with self.subTest(names=names, verdict=verdict):
                analysis = {"language": "en", "regions": [candidate("WAIT HERE!", 10)]}
                with patch.object(ocr_language.models, "ensure_server", return_value=names), \
                     patch.object(ocr_language.models, "_request", return_value=response(verdict)) as send:
                    page.finish_ocr_review(analysis, ocr_language.Plausibility())
                if names[0].endswith("-cloud"):
                    send.assert_not_called()
                ctx = context.ChapterContext({1: analysis}, job_settings(chatgpt_model="test"), [])
                engine = ReviewEngine()
                self.assertEqual(ctx.translate(engine, 1, analysis), ([], []))
                self.assertEqual(engine.calls, [])
                self.assertEqual(analysis["regions"][0]["status"], "ocr_unsicher")

    def test_obvious_mixed_consonant_noise_does_not_start_ollama(self):
        with patch.object(ocr_language.models, "ensure_server") as server:
            self.assertEqual(ocr_language.Plausibility()("en", ["XWQ QXX!"]), [False])
        server.assert_not_called()

    def test_certain_ocr_does_not_start_ollama_and_bergamot_can_translate_local_accept(self):
        confirmed = candidate("WAIT HERE!", 10)
        ordinary = candidate("Come on!", 100)
        ordinary.pop("ocr_review_required")
        analysis = {"language": "en", "regions": [ordinary]}
        check = Mock(return_value=[True])
        page.finish_ocr_review(analysis, check)
        check.assert_not_called()
        analysis["regions"].append(confirmed)
        page.finish_ocr_review(analysis, check)
        check.assert_called_once_with("en", ["WAIT HERE!"])
        ctx = context.ChapterContext({1: analysis}, job_settings(), [])
        engine = Mock()
        engine.translate.return_value = ["Komm schon!", "Warte hier!"]
        self.assertEqual(ctx.translate(engine, 1, analysis), (["Komm schon!", "Warte hier!"], []))
