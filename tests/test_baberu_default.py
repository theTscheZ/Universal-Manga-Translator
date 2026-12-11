"""Baberu may supply dialogue, but not unverified cleanup geometry."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from manga_translator import baberu, desktop_service, page
from manga_translator.ocr import Reading, Region


class BaberuDefaultTests(TestCase):
    def recognize(self, legacy, replies, *, language="en", enabled=True):
        image = Image.new("RGB", (240, 160), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((50, 45, 70, 56), fill="black")
        draw.rectangle((130, 77, 165, 90), fill="black")
        region = Region((20, 20, 185, 110), np.full((110, 185), 255, np.uint8))
        with patch.object(page.ocr, "detect", return_value=[region]), \
             patch.object(page.panels, "reading_order", return_value=[(1, region)]), \
             patch.object(page.ocr, "readings", return_value=[legacy] if legacy else []), \
             patch.object(page.baberu, "read", side_effect=replies) as reader:
            records = page.recognize(image, language, True, "", Path("."), False,
                                     diagnostics=True, baberu_reader=enabled)["regions"]
        return records[0], reader.call_count

    def test_primary_uses_baberu_text_and_keeps_real_geometry(self):
        words = [(30, 25, 21, 12), (110, 57, 36, 14)]
        left = Reading("en", "Wait here.", 90., words, False, ["Wait", "here."])
        record, count = self.recognize(left, ["WAIT HERE!"])
        self.assertEqual(count, 1)
        self.assertEqual(record["reader"], "baberu")
        self.assertEqual(record["reading"]["text"], "WAIT HERE!")
        self.assertEqual(record["reading"]["words"], words)
        self.assertEqual(record["tesseract_original"], "Wait here.")

    def test_weak_tesseract_crop_cannot_erase_unlocated_letters(self):
        left = Reading("en", "SPLIT", 42., [(30, 25, 21, 12)], False)
        record, count = self.recognize(left, ["SPLIT HIM!", "SPLIT HIM!"])
        self.assertEqual(count, 2)
        self.assertEqual(record["baberu_original"], "SPLIT HIM!")
        self.assertEqual(record["status"], "ocr_unsicher")
        self.assertNotIn("reading", record)

    def test_blank_or_unavailable_baberu_falls_back_to_tesseract(self):
        left = Reading("en", "Wait here.", 91., [(30, 25, 21, 12)], False)
        record, _ = self.recognize(left, [ValueError("test model error")])
        self.assertEqual(record["original"], "Wait here.")
        self.assertEqual(record["status"], "offen")
        self.assertIn("baberu_error", record)
        korean = Reading("ko", "안녕", 92., [(30, 25, 21, 12)], False)
        record, count = self.recognize(korean, [], language="ko")
        self.assertEqual(count, 0)
        self.assertEqual(record["original"], "안녕")

    def test_desktop_snapshots_default_and_manual_override(self):
        service = desktop_service.DesktopService()
        settings = {"model": ""}
        with patch.object(baberu, "ready", return_value=True):
            automatic = service._options(settings, False)
            manual = service._options({**settings, "ocr_reader": "tesseract"}, False)
        self.assertTrue(automatic["baberu_reader"])
        self.assertFalse(manual["baberu_reader"])
