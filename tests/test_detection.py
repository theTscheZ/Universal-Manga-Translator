"""Regression cases for small, grey and unframed dialogue."""

import shutil
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator.detector import model_path
from manga_translator.ocr import Reading, Region
from manga_translator.page import recognize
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
        # Isolated dialogue is also available without the optional model.
        self.assertEqual(self.recognize(extended=True), [
            "The lamp is gone.", "Wait here!", "The gate is still open. We have time to leave.",
        ])

    @unittest.skipUnless(model_path(ASSETS).is_file(), "Optionaler Comic-Textdetektor fehlt")
    def test_comic_detector_recovers_unframed_dialogue_and_ignores_art(self):
        self.assertEqual(self.recognize(extended=True, comic=True), [
            "The lamp is gone.", "Wait here!", "The gate is still open. We have time to leave.",
        ])


if __name__ == "__main__":
    unittest.main()
