"""Only clipped words may trigger an isolated, pixel-safe line retry."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from manga_translator import ocr, page


class PartialDialogueTests(TestCase):
    def fixture(self, touches_word):
        image = Image.new("RGB", (110, 108), "white")
        draw = ImageDraw.Draw(image)
        # Border-connected artwork beside the first line. The final two lines
        # are independently written on clean paper.
        draw.rectangle((10, 18, 19, 26), fill="black")
        draw.rectangle((33, 39, 43, 48), fill="black")
        draw.rectangle((52, 39, 61, 48), fill="black")
        draw.rectangle((33, 63, 43, 73), fill="black")
        draw.rectangle((52, 63, 61, 73), fill="black")
        first = (0, 8, 10, 9) if touches_word else (22, 8, 10, 9)
        boxes = [first, (23, 29, 11, 10), (42, 29, 10, 10), (23, 53, 11, 11), (42, 53, 10, 11)]
        region = ocr.Region((10, 10, 90, 90), np.full((90, 90), 255, np.uint8), extra_outline=True)
        return image, np.asarray(image.convert("L")), region, boxes

    def test_exact_unclipped_lines_get_a_second_crop_and_never_include_edge_art(self):
        image, gray, region, boxes = self.fixture(True)
        with patch.object(page.baberu, "read", side_effect=["I GIVE,I GIVE", "I GIVE, I GIVE"]) as read:
            clipped, reading = page._recover_clipped_dialogue(image, gray, region, boxes, Path("."))
        self.assertEqual(read.call_count, 2)
        self.assertEqual(reading.text, "I GIVE, I GIVE")
        self.assertGreater(clipped.box[1], 26)
        self.assertEqual(len(reading.words), 4)

    def test_unrelated_edge_ink_does_not_truncate_a_readable_bubble(self):
        image, gray, region, boxes = self.fixture(False)
        with patch.object(page.baberu, "read") as read:
            self.assertIsNone(page._recover_clipped_dialogue(image, gray, region, boxes, Path(".")))
        read.assert_not_called()


class MinorEdgeOverlapTests(TestCase):
    def fixture(self, broad=False):
        image = Image.new("RGB", (110, 108), "white")
        draw = ImageDraw.Draw(image)
        for y in (22, 43, 64):
            draw.rectangle((30, y + 10, 63, y + 20), fill="black")
        draw.rectangle((11, 33, 11, 49 if broad else 33), fill="black")
        gray = np.asarray(image.convert("L"))
        region = ocr.Region((10, 10, 90, 90), np.full((90, 90), 255, np.uint8), extra_outline=True)
        words = [(1, 21, 54, 20 if broad else 13), (20, 42, 34, 13), (20, 63, 34, 13)]
        return image, gray, region, ocr.Reading("en", "Wait, okay, I give!", 0., words, False)

    def test_tiny_intrusion_keeps_all_three_lines_in_the_tighter_crop(self):
        image, gray, region, reading = self.fixture()
        with patch.object(page.baberu, "read", return_value=reading.text) as read:
            clipped, updated = page._recover_minor_rim_dialogue(image, gray, region, reading, Path("."))
        self.assertEqual(read.call_count, 2)
        self.assertEqual(updated.text, reading.text)
        self.assertEqual(len(updated.words), len(reading.words))
        self.assertLess(clipped.box[1], 32)

    def test_render_preserves_rim_and_still_rejects_larger_intrusions(self):
        from manga_translator import render
        fonts = Path(__file__).resolve().parents[1] / ".assets" / "fonts"
        if not (fonts / "ComicNeue-Regular.ttf").is_file():
            self.skipTest("Project fonts are not installed.")
        image, gray, region, reading = self.fixture()
        original = np.array(image)
        pixels = original.copy()
        self.assertEqual(render.replace(pixels, gray, region, reading, "Ich gebe auf!", fonts)[0],
                         "tinte_am_rand")
        self.assertEqual(render.replace(pixels, gray, region, reading, "Ich gebe auf!", fonts,
                                        allow_edge_sliver=True)[0], "übersetzt")
        np.testing.assert_array_equal(pixels[:, :12], original[:, :12])
        self.assertFalse(np.array_equal(pixels, original))
        broad, broad_gray, region, reading = self.fixture(broad=True)
        pixels = np.array(broad)
        self.assertEqual(render.replace(pixels, broad_gray, region, reading, "Ich gebe auf!", fonts,
                                        allow_edge_sliver=True)[0], "tinte_am_rand")
        np.testing.assert_array_equal(pixels, np.array(broad))
