"""Baberu is the only transcription source; positions are a separate safety gate."""

import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw

from manga_translator import ocr, page


class BaberuDefaultTests(unittest.TestCase):
    def recognize(self, baberu_texts, boxes, check=None, source="en", *, exhaustive=False,
                  extra_outline=False):
        image = Image.new("RGB", (240, 160), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((50, 45, 70, 56), fill="black")
        draw.rectangle((90, 45, 113, 56), fill="black")
        region = ocr.Region((20, 20, 185, 110), np.full((110, 185), 255, np.uint8),
                            extra_outline=extra_outline)
        with patch.object(page.ocr, "detect", return_value=[region]), \
             patch.object(page.panels, "reading_order", return_value=[(1, region)]), \
             patch.object(page.ocr, "positions", return_value=(boxes, False)), \
             patch.object(page.baberu, "read", side_effect=baberu_texts):
            return page.recognize(image, source, True, "", Path("."), False,
                                  diagnostics=True, baberu_plausibility=check, exhaustive=exhaustive)["regions"][0]

    def test_primary_uses_baberu_text_and_keeps_real_geometry(self):
        rectangles = [(30, 25, 21, 12), (70, 25, 24, 12)]
        record = self.recognize(["Wait here!", "Wait here!"], rectangles)
        self.assertEqual(record["status"], "offen")
        self.assertEqual(record["reader"], "baberu")
        self.assertEqual(record["original"], "Wait here!")
        self.assertTrue(record["text_confirmed"])
        self.assertEqual(record["reading"]["words"], rectangles)
        self.assertEqual(record["reading"]["word_texts"], ["Wait", "here!"])

    def test_clear_read_needs_only_one_baberu_call(self):
        rectangles = [(30, 25, 21, 12), (70, 25, 24, 12)]
        first = page.baberu.ReadText("Wait here!", 5.0)
        record = self.recognize([first], rectangles)
        self.assertTrue(record["text_confirmed"])
        self.assertEqual(record["original"], first)
        self.assertEqual(record["reading"]["words"], rectangles)

    def test_malformed_long_latin_quote_rechecks_local_ink_despite_high_margin(self):
        bad = page.baberu.ReadText("「We follim the arven when win una read of thid this smokly", 5.)
        good = "We follow the river when we can see through this smoke."
        checker = Mock(return_value=[True])
        boxes = [(30, 25, 21, 12), (70, 25, 24, 12)]
        result = self.recognize([bad, bad, good, good], boxes, checker)
        self.assertEqual(result["status"], "offen")
        self.assertEqual(result["original"], good)
        self.assertEqual(result["baberu_first_pass"], bad)
        self.assertEqual(result["baberu_retry"], "enger Ausschnitt")
        self.assertTrue(result["text_confirmed"])

    def test_unrepaired_malformed_quote_remains_under_local_review(self):
        bad = page.baberu.ReadText("「We follim the arven when win una read of thid this smokly", 5.)
        unrelated = "She has been staying with her friend for a fortnight."
        checker = Mock(return_value=[False])
        result = self.recognize([bad, bad, unrelated, unrelated], [], checker)
        self.assertEqual(result["status"], "ocr_unsicher")
        self.assertEqual(result["original"], bad)
        self.assertNotIn("reading", result)
        self.assertEqual(checker.call_count, 1)
        self.assertEqual(result["baberu_recheck_status"], "kein_konsens")
        self.assertNotIn("ocr_local_confirmed", result)

    def test_selective_check_keeps_uncertain_blanks_unsafe_and_special_shapes_on_full_path(self):
        rectangles = [(30, 25, 21, 12), (70, 25, 24, 12)]
        for margin, boxes, options in [
            (.2, rectangles, {}),
            (5., [], {}),
            (5., rectangles + [(100, 25, 12, 12)], {}),
            (5., rectangles, {"extra_outline": True}),
            (5., rectangles, {"exhaustive": True}),
        ]:
            with self.subTest(margin=margin, boxes=boxes, options=options):
                first = page.baberu.ReadText("Wait here!", margin)
                check = Mock(return_value=[False])
                result = self.recognize([first, "STAY THERE!"], boxes, check, **options)
                check.assert_called_once_with("en", ["Wait here!"])
                self.assertEqual(result["status"], "ocr_unsicher")
                self.assertNotIn("reading", result)

    def test_blank_baberu_does_not_fall_back_to_tesseract(self):
        record = self.recognize([""], [(30, 25, 90, 12)])
        self.assertEqual(record["status"], "ocr_unsicher")
        self.assertNotIn("original", record)
        self.assertNotIn("reading", record)

    def test_no_geometry_does_not_hide_locally_confirmed_text(self):
        checker = Mock(return_value=[True])
        record = self.recognize(["WAIT HERE!", "STAY THERE!"], [], checker)
        checker.assert_called_once_with("en", ["WAIT HERE!"])
        self.assertEqual(record["status"], "ocr_unsicher")
        self.assertTrue(record["text_confirmed"])
        self.assertIn("Positionen", record["reason"])
        self.assertNotIn("reading", record)

    def test_weak_tesseract_crop_cannot_erase_unlocated_letters(self):
        record = self.recognize(["Wait here!", "Wait here!"], [(30, 25, 21, 12)])
        self.assertEqual(record["status"], "ocr_unsicher")
        self.assertTrue(record["text_confirmed"])
        self.assertIn("Positionen", record["reason"])
        self.assertNotIn("reading", record)

    def test_position_parser_ignores_confidence_and_text_columns(self):
        binary = np.full((100, 100), 255, np.uint8)
        binary[20:35, 10:60] = 0
        result = Mock(returncode=0, stdout=b"level\tleft\ttop\twidth\theight\tconf\ttext\n"
                                          b"5\t14\t14\t50\t15\tnot a score\tWRONG TESSERACT TEXT\n")
        with patch.object(ocr.subprocess, "run", return_value=result):
            self.assertEqual(ocr._position_boxes(binary, "", Path("."), "eng", 6), [(10, 20, 50, 15)])

    def test_auto_uses_baberu_script_not_tesseract(self):
        self.assertEqual(ocr.preferred_language(["HELLO", "I am here."]), "en")
        self.assertEqual(ocr.preferred_language(["こんにちは！", "そうだ。"]), "ja")
        self.assertEqual(ocr.preferred_language(["前面有危險！"]), "zh")
