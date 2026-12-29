"""Dark open caption recovery retains neighboring speed lines."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import dark_lettering, detector, ocr, page

ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class DarkLetteringTests(TestCase):
    def test_partial_punctuation_protects_connected_sentence_only(self):
        gray = np.full((80, 120), 255, np.uint8)
        gray[44:54, 80:82] = 0
        gray[56:59, 80:82] = 0
        mask = np.zeros((24, 60), bool)
        mask[16:19, 50:52] = True
        box = (30, 40, 60, 24)
        found = dark_lettering.Candidate(box, None, mask, None, 12)
        rows = [dict(box=[10, 10, 100, 34], panel=1, original="Once inside,", status="offen"),
                dict(box=box, panel=1, original="run.", status="offen", glyph_mask="floating")]
        self.assertEqual(page._partial_end_marks(gray, rows, {box: found}), {0, 1})
        rows[0]["panel"] = 2
        self.assertEqual(page._partial_end_marks(gray, rows, {box: found}), {1})
        mask[4:14, 50:52] = True
        self.assertFalse(page._partial_end_marks(gray, rows, {box: found}))

    def test_fragment_order_and_whole_crop_must_support_same_reading(self):
        image = np.full((110, 220, 3), 165, np.uint8)
        for reread, natural, accepted in (
                ("A quiet street", "A quiet street", True),
                ("Street quiet", "Street quiet", False),
                ("A quiet street", "A quiet stream", False)):
            records = [dict(box=[64, 15, 70, 25], status="offen", glyph_mask="floating",
                            original="quiet", text_confirmed=True),
                       dict(box=[60, 43, 82, 26], status="ocr_unsicher", original="street")]
            with patch.object(dark_lettering, "screened_caption", return_value=object()), \
                    patch.object(dark_lettering, "read", return_value=reread), \
                    patch.object(page.baberu, "read", return_value=natural):
                page._screen_fragments(image, records, ASSETS)
            if accepted:
                self.assertEqual(len(records), 1)
                self.assertEqual(records[0]["glyph_mask"], "screen")
                self.assertEqual(records[0]["original"], natural)
            else:
                self.assertEqual(len(records), 2)
                self.assertTrue(all(r["status"] == "ocr_unsicher" for r in records))
                self.assertNotIn("text_confirmed", records[0])

    def test_screened_caption_preserves_gradient_and_rejects_crossing_rule(self):
        y, x = np.indices((78, 140))
        background = np.where((2*x+y) % 7 < 3, 92, 178)+y//2
        image = Image.fromarray(background.astype(np.uint8)).convert("RGB")
        font = ImageFont.load_default(size=20)
        draw = ImageDraw.Draw(image)
        draw.multiline_text((70, 39), "Close the\ncurtains.", font=font, anchor="mm",
                            align="center", spacing=7, fill="black", stroke_width=3, stroke_fill="white")
        box = (0, 0, *image.size)
        rgb = np.array(image)
        found = dark_lettering.screened_caption(rgb, box)
        self.assertIsNotNone(found)
        self.assertTrue(found.erase[rgb[:, :, 0] != background].all())
        dark_lettering._phase_fill(rgb, found.erase, found.screen_periods)
        self.assertLess(np.abs(rgb[:, :, 0].astype(float)-background)[found.erase].mean(), 8)
        np.testing.assert_array_equal(rgb[:, :, 0][~found.erase], background[~found.erase])
        draw.line((2, 39, 137, 39), fill="black", width=3)
        self.assertIsNone(dark_lettering.screened_caption(np.asarray(image), box))

    def test_normal_paper_and_random_texture_are_not_repeating_screens(self):
        rng = np.random.default_rng(128)
        noise = rng.normal(size=(80, 140))
        self.assertIsNone(dark_lettering._screen_period(noise, np.ones_like(noise, bool)))
        paper = np.full((80, 140, 3), 255, np.uint8)
        self.assertIsNone(dark_lettering.screened_caption(paper, (0, 0, 140, 80)))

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
