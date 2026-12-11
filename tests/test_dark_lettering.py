"""Dark open caption recovery retains neighboring speed lines."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import dark_lettering

ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class DarkLetteringTests(TestCase):
    def fixture(self):
        font_file = ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf"
        if not font_file.is_file():
            self.skipTest("Project fonts are not installed.")
        image = Image.new("RGB", (380, 420), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(font_file), 21)
        for i, caption in enumerate(("THE STORM", "IS GETTING", "CLOSER NOW")):
            draw.text((45, 50 + i*22), caption, fill="black", font=font)
        for i in range(6):
            draw.line(((190, 51 + i*12), (177, 42+i*12)), fill="black", width=1)
        return np.array(image), (36, 47, 159, 78)

    def test_seed_supports_masked_dual_pass_and_retains_rays(self):
        rgb, box = self.fixture()
        before = rgb.copy()
        candidate = dark_lettering.candidate_from_box(rgb, box)
        self.assertIsNotNone(candidate)
        self.assertFalse(candidate.erase[:, -15:].any())
        with patch("manga_translator.outlined_text.baberu.read", side_effect=[
                "THE STORM IS GETTING CLOSER NOW", "The storm is getting closer now."]):
            self.assertEqual(dark_lettering.read(candidate, ASSETS), "THE STORM IS GETTING CLOSER NOW")
        self.assertEqual(dark_lettering.replace(rgb, candidate, "Der Sturm kommt näher.", ASSETS / "fonts")[0],
                         "übersetzt")
        np.testing.assert_array_equal(rgb[:, 177:], before[:, 177:])
        self.assertTrue(np.any(rgb != before))

    def test_ignores_art_without_regular_text_rows(self):
        rgb, box = self.fixture()
        rgb[:, :170] = 255
        self.assertIsNone(dark_lettering.candidate_from_box(rgb, box))
