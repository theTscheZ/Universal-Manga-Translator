"""Dark open caption recovery retains neighboring speed lines."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import dark_lettering, detector, ocr, page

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

    def test_compact_two_line_caption_preserves_border_and_rays(self):
        font_file = ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf"
        if not font_file.is_file():
            self.skipTest("Project fonts are not installed.")
        image = Image.new("RGB", (380, 420), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(font_file), 16)
        draw.text((40, 54), "THE STORM", fill="black", font=font)
        draw.text((57, 68), "CLOSER...!!", fill="black", font=font)
        for i in range(6):
            draw.line(((140, 49 + i * 6), (135, 44 + i * 6)), fill="black", width=1)
        before = np.array(image)
        # Different ONNX builds may move the crop by one pixel. In the tight
        # version, the first letter still has a single clear background column.
        glyph_start = int(np.where(before[54:69, :130, 0] < 118)[1].min())
        for start in (33, glyph_start - 1):
            with self.subTest(start=start):
                rgb = before.copy()
                candidate = dark_lettering.candidate_from_box(rgb, (start, 49, 139 - start, 39))
                self.assertIsNotNone(candidate)
                self.assertFalse(candidate.erase[:, -6:].any())
                self.assertFalse(candidate.erase[:, 0].any())
                self.assertEqual(dark_lettering.replace(rgb, candidate, "Ein Sturm?!", ASSETS / "fonts")[0],
                                 "übersetzt")
                np.testing.assert_array_equal(rgb[:, 134:], before[:, 134:])
                np.testing.assert_array_equal(rgb[:, start], before[:, start])

    def test_rerender_cached_position_only_record_keeps_complete_caption(self):
        font_file = ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf"
        if not font_file.is_file():
            self.skipTest("Project fonts are not installed.")
        image = Image.new("RGB", (380, 420), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(font_file), 16)
        draw.text((40, 54), "THE STORM", fill="black", font=font)
        draw.text((57, 68), "CLOSER...!!", fill="black", font=font)
        for i in range(6):
            draw.line(((140, 49 + i * 6), (135, 44 + i * 6)), fill="black", width=1)
        rgb = np.asarray(image)
        box = (33, 49, 106, 39)
        region = detector.rectangle(box)
        original = "THE STORM CLOSER...!!"
        words = [(7, 7, 97, 13), (23, 22, 75, 12)]
        reading = ocr.Reading("en", original, 0., words, False)
        self.assertIsNotNone(dark_lettering.positioned_candidate(rgb, region, reading))
        incomplete = ocr.Reading("en", original, 0., words + [(102, 9, 3, 5)], False)
        self.assertIsNone(dark_lettering.positioned_candidate(rgb, region, incomplete))
        cached = {"extended": True, "regions": [{
            "box": box, "status": "offen", "detector": "koharu", "original": original,
            "text_confirmed": True, "reading": vars(reading),
        }]}
        with patch.object(page.render, "replace", return_value=("tinte_am_rand", None, None)):
            output, report, _ = page.typeset(image, cached, ["Der Sturm naht!"], True, ASSETS / "fonts")
        self.assertEqual(report[0]["cleanup"], "schwarze_glyphenmaske")
        np.testing.assert_array_equal(np.asarray(output)[:, 134:], rgb[:, 134:])

    def test_does_not_accept_an_arbitrary_two_line_subset_in_a_tall_box(self):
        rgb, _ = self.fixture()
        rgb[92:140, :150] = 255
        self.assertIsNone(dark_lettering.candidate_from_box(rgb, (36, 47, 159, 110)))
