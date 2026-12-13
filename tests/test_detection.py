"""Regression cases for small, grey and unframed dialogue."""

import shutil
import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator.detector import model_path
from manga_translator.ocr import Reading, Region
from manga_translator.page import _vocalization, recognize, typeset
from manga_translator.render import _nearby_letters, replace
from scripts.make_demo import FONT_DIR


ASSETS = FONT_DIR.parent


def sample():
    image = Image.new("RGB", (840, 1080), "#e1e4eb")
    draw = ImageDraw.Draw(image)
    draw.rectangle((24, 35, 816, 1045), fill="#fdfdfd", outline="#252d3b", width=5)
    draw.rounded_rectangle((62, 102, 319, 166), radius=14, fill="#a2a2a2", outline="#24212a", width=4)
    draw.rounded_rectangle((610, 290, 766, 331), radius=10, fill="white", outline="#252d3b", width=4)
    for position, text, size in (
        ((190, 134), "The lamp is gone.", 24), ((688, 310), "Wait here!", 20),
        ((410, 575), "The gate is still open.", 29), ((410, 614), "We have time to leave.", 29),
    ):
        font = ImageFont.truetype(str(FONT_DIR / "ComicNeue-Bold.ttf"), size)
        draw.text(position, text, font=font, anchor="mm", fill="#181821")
    draw.polygon([(90,860),(154,711),(221,857),(306,789),(410,991),(91,991)], fill="#525971")
    draw.text((174,889), "KRAK!", font=ImageFont.truetype(str(FONT_DIR / "ComicNeue-Bold.ttf"), 42),
              anchor="mm", fill="white")
    return image


class DetectionTests(unittest.TestCase):
    def test_preserve_original_lettering_and_reject_suspicious_short_edits(self):
        image = Image.new("RGB", (500, 700), "white")
        ImageDraw.Draw(image).rectangle((51, 51, 78, 64), fill="black")
        for original, german, expected in (
            ("DA!", "**Da!**", "unverändert"),
            ("DABU", "Dabj.", "kurztext_unsicher"),
            ("DABJ----", "Dabj.", "unverändert"),
        ):
            reading = Reading("en", original, 92, [(21, 21, 28, 14)], False)
            analysis = {"regions": [{"status": "offen", "box": [30, 30, 90, 60],
                                     "detector": "comic", "reading": vars(reading)}]}
            out, records, _ = typeset(image, analysis, [german], True, FONT_DIR)
            self.assertEqual(records[0]["status"], expected)
            np.testing.assert_array_equal(out, image)
        self.assertTrue(_vocalization("G Y A A A A H H H!"))
        self.assertFalse(_vocalization("DON'T SPLIT HIM!!!"))

    def test_disconnected_ocr_and_oversized_panels_cannot_erase_art(self):
        image = Image.new("RGB", (820, 1200), "white")
        draw = ImageDraw.Draw(image)
        draw.ellipse((140, 50, 230, 160), outline="black", width=4)
        for width, words in ((650, [(115, 15, 100, 120)]),
                             (260, [(12, 12, 40, 14), (150, 100, 40, 14)])):
            reading = Reading("en", "Some text", 95, words, False)
            analysis = {"regions": [{"status": "offen", "box": [30, 30, width, 160],
                                     "detector": "comic", "reading": vars(reading)}]}
            out, records, _ = typeset(image, analysis, ["Hallo!"], True, FONT_DIR)
            self.assertEqual(records[0]["status"], "bildbereich_unsicher")
            np.testing.assert_array_equal(out, image)

    def test_detached_uncertain_aside_is_reported_and_protected(self):
        image = Image.new("RGB", (480, 650), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((50, 50, 89, 61), fill="black")
        draw.rectangle((65, 98, 99, 107), fill="black")
        region = Region((30, 30, 115, 140), np.full((140, 115), 255, np.uint8))
        reading = Reading("en", "Stay!", 95, [(20, 20, 40, 12)], False, ["Stay!"], (35, 68, 35, 10))
        with patch("manga_translator.ocr.detect", return_value=[region]), \
                patch("manga_translator.ocr.readings", return_value=[reading]):
            analysis = recognize(image, "en", True, None, ASSETS, False)
            out, records, _ = typeset(image, analysis, ["Bleib!"], True, FONT_DIR)
        aside = next(r for r in records if r.get("detached"))
        self.assertEqual(aside["box"], [65, 98, 35, 10])
        self.assertEqual(aside["status"], "ocr_unsicher")
        self.assertIn("übersetzt", [r["status"] for r in records])
        np.testing.assert_array_equal(np.asarray(out)[90:], np.asarray(image)[90:])

    def test_layout_stays_near_off_center_text(self):
        gray = np.full((220, 180), 255, dtype=np.uint8)
        gray[35:48, 22:66] = 0
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        region = Region((0, 0, 180, 220), np.full_like(gray, 255))
        reading = Reading("en", "Wait!", 99, [(22, 35, 44, 13)], False)
        self.assertEqual(replace(rgb, gray, region, reading, "Halt!", FONT_DIR)[0], "übersetzt")
        self.assertTrue(np.any(rgb[:80, :95] < 128))
        self.assertTrue(np.all(rgb[80:] == 255))
        self.assertTrue(np.all(rgb[:, 95:] == 255))

    @unittest.skipUnless(model_path(ASSETS).is_file(), "Optionaler Comic-Textdetektor fehlt")
    def test_free_text_beside_art_and_both_dark_lettering_styles(self):
        image = Image.new("RGB", (820, 1200), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((40, 380, 780, 770), fill="black")
        font = ImageFont.truetype(str(FONT_DIR / "ComicNeue-BoldItalic.ttf"), 26)
        for x, lines, stroke in [(235, ["WHY ARE", "YOU HERE?"], 2), (610, ["GO AWAY!"], 0)]:
            for i, line in enumerate(lines):
                draw.text((x, 510 + i*32), line, anchor="mm", font=font, fill="black" if stroke else "white",
                          stroke_width=stroke, stroke_fill="white")
        draw.rectangle((40, 50, 780, 355), outline="black", width=3)
        draw.ellipse((535, 110, 680, 255), outline="black", width=4)
        for x in [570, 640]:
            draw.ellipse((x, 171, x+10, 187), fill="black")
        draw.text((220, 125), "JUST WAIT!", font=font, anchor="mm", fill="black")
        analysis = recognize(image, "en", True, shutil.which("tesseract"), ASSETS, False,
                             extended=True, comic_detector=True)
        sources = [r["original"] for r in analysis["regions"] if r["status"] == "offen"]
        translations = {"JUST WAIT!": "Warte!", "WHY ARE YOU HERE?": "Was willst du?", "GO AWAY!": "Hau ab!"}
        self.assertCountEqual(sources, translations)
        out, records, _ = typeset(image, analysis, [translations[s] for s in sources], True, FONT_DIR)
        self.assertEqual(sum(r["status"] == "übersetzt" for r in records), 3)
        np.testing.assert_array_equal(np.asarray(out)[:380, 310:], np.asarray(image)[:380, 310:])
        self.assertTrue(np.any(np.asarray(out)[500:550, 170:310] > 128))

    def test_long_word_is_not_shrunk_below_readable_size(self):
        gray = np.full((30, 50), 255, dtype=np.uint8)
        gray[12:19, 20:25] = 0
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        original = rgb.copy()
        region = Region((0, 0, 50, 30), np.full_like(gray, 255))
        reading = Reading("en", "Yes", 99, [(20, 12, 5, 7)], False)
        text = "Die **Donaudampfschifffahrtsgesellschaft** kommt."
        self.assertEqual(replace(rgb, gray, region, reading, text, FONT_DIR)[0], "text_passt_nicht")
        status, _, method = replace(rgb, gray, region, reading, text, FONT_DIR, tight=True)
        self.assertEqual(status, "text_passt_nicht")
        self.assertIsNone(method)
        np.testing.assert_array_equal(rgb, original)
        np.testing.assert_array_equal(rgb[[0, -1]], original[[0, -1]])
        np.testing.assert_array_equal(rgb[:, [0, -1]], original[:, [0, -1]])

    def test_adjacent_letters_are_recovered_without_touching_the_outline(self):
        ink = np.zeros((32, 40), dtype=bool)
        ink[12:20, 7:10] = True
        raw = ink.copy()
        raw[12:20, 13:15] = True  # Adjacent letter outside the OCR box.
        raw[12:20, 26:29] = True  # Distant ink.
        raw[12:20, 1:4] = True  # Component touches the edge exclusion.
        interior = np.zeros_like(ink)
        interior[2:-2, 2:-2] = True

        expected = ink.copy()
        expected[12:20, 13:15] = True
        np.testing.assert_array_equal(_nearby_letters(raw, ink, interior, 8, False), expected)

    def recognize(self, *, extended, comic=False):
        result = recognize(sample(), "en", True, shutil.which("tesseract"), ASSETS, False,
                           extended=extended, comic_detector=comic)
        return [region["original"] for region in result["regions"] if region["status"] == "offen"]

    def test_grey_caption_is_recovered_by_extended_geometry(self):
        self.assertEqual(self.recognize(extended=False), ["Wait here!"])
        self.assertEqual(self.recognize(extended=True), ["The lamp is gone.", "Wait here!"])

    @unittest.skipUnless(model_path(ASSETS).is_file(), "Optionaler Comic-Textdetektor fehlt")
    def test_comic_detector_recovers_unframed_dialogue_and_ignores_art(self):
        self.assertEqual(self.recognize(extended=True, comic=True), [
            "The lamp is gone.", "Wait here!", "The gate is still open. We have time to leave.",
        ])


if __name__ == "__main__":
    unittest.main()
