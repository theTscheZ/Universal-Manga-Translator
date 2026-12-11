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
