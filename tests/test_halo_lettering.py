"""A tilted knockout caption can be changed without erasing surrounding ink."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import dark_lettering, halo_lettering

ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class HaloLetteringTests(TestCase):
    def fixture(self):
        font_file = ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf"
        if not font_file.is_file():
            self.skipTest("Project fonts are not installed.")
        bg = Image.new("RGB", (380, 420), (210, 210, 210))
        draw = ImageDraw.Draw(bg)
        for x in range(10, bg.width, 7):
            draw.line((x, 0, x + 120, bg.height), fill=(66, 66, 66), width=1)
        overlay = Image.new("RGBA", (168, 102))
        draw = ImageDraw.Draw(overlay)
        font = ImageFont.truetype(str(font_file), 18)
        for y, line in enumerate(("I WAITED", "ALL DAY FOR", "THIS TRAIN ...")):
            draw.text((83, 14+y*20), line, font=font, anchor="mt", fill="black", stroke_width=3, stroke_fill="white")
        overlay = overlay.rotate(15, Image.Resampling.BICUBIC)
        bg.paste(overlay, (85, 100), overlay)
        return np.array(bg), (85, 100, 168, 102)

    def test_white_outline_on_angle_recovers_only_glyphs_and_draws_inside_safe_area(self):
        rgb, box = self.fixture()
        original = rgb.copy()
        candidate = dark_lettering.candidate_from_box(rgb, box)
        self.assertIsNotNone(candidate)
        self.assertTrue(candidate.light_halo)
        x, y, w, h = box
        gray = cv2.cvtColor(original[y:y+h, x:x+w], cv2.COLOR_RGB2GRAY)
        _, other, _, slope = halo_lettering.detect(gray)
        self.assertAlmostEqual(slope, -.27, delta=.06)
        with patch("manga_translator.outlined_text.baberu.read", side_effect=[
                "I WAITED ALL DAY FOR THIS TRAIN", "I waited all day for this train."]):
            self.assertEqual(dark_lettering.read(candidate, ASSETS), "I WAITED ALL DAY FOR THIS TRAIN")
        self.assertEqual(dark_lettering.replace(rgb, candidate, "Ich warte noch …", ASSETS / "fonts")[0],
                         "übersetzt")
        difference = (rgb != original).any(axis=2)
        self.assertFalse(difference[y:y+h, x:x+w][other].any())
        difference[y:y+h, x:x+w] = False
        self.assertFalse(difference.any())

    def test_nonletter_drawing_on_gray_has_no_halo_candidate(self):
        gray = np.full((105, 160), 215, dtype=np.uint8)
        for y in range(7, 100, 3):
            cv2.line(gray, (0, y), (159, y+5), 27, 1)
        self.assertIsNone(halo_lettering.detect(gray))
