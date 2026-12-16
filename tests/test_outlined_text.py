"""Detect chromatic outline lettering without ordinary art or balloons."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import ocr, outlined_text, page

ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class OutlineTests(TestCase):
    def test_short_white_word_keeps_polarity_and_checks_glyph_count(self):
        image = Image.new("RGB", (410, 540), "black")
        for x in range(96, 156, 15):
            draw = ImageDraw.Draw(image)
            draw.line([(x, 82), (x, 96), (x+9, 96)], fill="white", width=3)
        candidates = outlined_text.detect(np.array(image))
        row, = [c for c in candidates if c.light_glyphs]
        self.assertEqual(row.paper, 0)
        for readings, expected in [(["WEST", "West"], "WEST"), (["WEST", "REST"], ""),
                                   (["WESTERN"], ""), (["WST"], "")]:
            with patch.object(outlined_text.baberu, "read", side_effect=readings):
                self.assertEqual(outlined_text.read(row, ASSETS), expected)

    def test_white_dialogue_is_reconstructed_inside_the_dark_balloon(self):
        if not (ASSETS / "fonts" / "ComicNeue-Bold.ttf").is_file():
            self.skipTest("Project fonts are not installed.")
        image = Image.new("RGB", (380, 420), "white")
        draw = ImageDraw.Draw(image)
        draw.ellipse((111, 73, 245, 255), fill="black")
        for y in (135, 159):
            for x in (154, 168, 182, 196):
                draw.line([(x, y), (x, y+12), (x+8, y+12)], fill="white", width=3)
        with patch.object(outlined_text.baberu, "read", return_value="COME HERE"):
            analysis = page.recognize(image, "en", True, "", ASSETS, False, extended=True)
        row, = [r for r in analysis["regions"] if r["status"] == "offen"]
        self.assertEqual(row["original"], "COME HERE")
        result, records, _ = page.typeset(image, analysis, ["Komm her"], True, ASSETS / "fonts")
        self.assertIn("übersetzt", [r["status"] for r in records])
        diff = np.any(np.asarray(result) != np.asarray(image), axis=2)
        self.assertTrue(diff.any())
        diff[120:186, 139:221] = False
        self.assertFalse(diff.any())

    def fixture(self):
        if not (ASSETS / "fonts" / "ComicNeue-Bold.ttf").is_file():
            self.skipTest("Project fonts are not installed.")
        image = Image.new("RGB", (380, 420), (74, 163, 183))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 100, 200), fill=(147, 30, 35))
        draw.ellipse((220, 22, 234, 40), fill=(250, 250, 250), outline=(25, 45, 93), width=4)
        draw.rectangle((291, 133, 320, 247), fill=(251, 250, 245))
        font = ImageFont.truetype(str(ASSETS / "fonts" / "ComicNeue-Bold.ttf"), 30)
        draw.text((43, 58), "THIS IS", fill="white", font=font, stroke_width=4, stroke_fill=(25, 45, 93))
        draw.text((56, 88), "A TEST", fill="white", font=font, stroke_width=4, stroke_fill=(25, 45, 93))
        return np.array(image)

    def banner_fixture(self, *, background=(78, 157, 205), stroke="white"):
        font_path = ASSETS / "fonts" / "ComicNeue-Bold.ttf"
        if not font_path.is_file():
            self.skipTest("Project fonts are not installed.")
        image = Image.new("RGB", (410, 550), background)
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(font_path), 16)
        x = 40
        for word in ("READ", "THIS", "BRAND", "NEW", "STORY", "NOW!"):
            draw.text((x, 24), word, font=font, fill=(194, 37, 46), stroke_width=2, stroke_fill=stroke)
            x += round(draw.textlength(word, font=font)) + 8
        # A separate red shape placed on cyan and pale decorative graphics.
        draw.rounded_rectangle((280, 150, 305, 176), radius=4, fill=(194, 37, 46),
                               outline="white", width=2)
        return image

    def test_recovers_small_warm_outlined_caption_without_accepting_art(self):
        image = self.banner_fixture()
        rgb = np.asarray(image)
        [candidate] = outlined_text.detect(rgb)
        self.assertTrue(candidate.banner_words)
        self.assertEqual(len(candidate.banner_words), 3)
        x, y, w, h = candidate.box
        self.assertTrue(30 <= x <= 40 and 20 <= y < 30 and w >= 210 and h < 36)
        self.assertEqual(outlined_text.detect(rgb, [ocr.Region(candidate.box, candidate.erase)]), [])
        self.assertEqual(outlined_text.detect(np.asarray(self.banner_fixture(stroke=(78, 157, 205)))), [])
        self.assertEqual(outlined_text.detect(np.asarray(self.banner_fixture(background=(40, 80, 51)))), [])

    def test_banner_preserves_layout_and_requires_agreeing_word_group_reads(self):
        image = self.banner_fixture()
        readings = ["READ THIS", "Read this", "BRAND NEW", "brand new", "STORY NOW!", "story now"]
        with (patch.object(outlined_text.baberu, "read", side_effect=readings),
              patch.object(ocr, "detect", return_value=[]),
              patch.object(ocr, "positions", side_effect=AssertionError("position OCR not needed here"))):
            analysis = page.recognize(image, "en", True, "", ASSETS, False, extended=True)
        [region] = analysis["regions"]
        self.assertEqual(region["status"], "offen")
        self.assertEqual(region["original"], "READ THIS BRAND NEW STORY NOW!")
        result, [record], _ = page.typeset(image, analysis, ["Lies jetzt diese neue Geschichte!"],
                                            True, ASSETS / "fonts")
        self.assertEqual(record["status"], "übersetzt")
        changed = np.any(np.asarray(result) != np.asarray(image), axis=2)
        x, y, w, h = region["box"]
        self.assertEqual(changed.sum(), changed[y:y+h, x:x+w].sum())
        self.assertGreater(changed.sum(), 0)
        candidate = outlined_text.detect(np.asarray(image))[0]
        with patch.object(outlined_text.baberu, "read",
                          side_effect=["READ THIS", "READ THESE"]):
            self.assertEqual(outlined_text.read(candidate, ASSETS), "")

    def test_detects_outline_cluster_but_not_graphics(self):
        rgb = self.fixture()
        [candidate] = outlined_text.detect(rgb)
        x, y, w, h = candidate.box
        self.assertTrue(x < 43 < x + w and y < 72 < y + h)
        self.assertEqual(candidate.erase.shape, (h, w))
        self.assertGreater(candidate.erase.sum(), 500)
        self.assertLess(float(candidate.erase.mean()), .6)
        self.assertFalse(candidate.erase[0].any())
        self.assertFalse(candidate.erase[:, -1].any())
        self.assertEqual(outlined_text.detect(rgb, [ocr.Region(candidate.box, candidate.erase)]), [])

    def test_requires_two_independent_baberu_transcriptions(self):
        [candidate] = outlined_text.detect(self.fixture())
        with patch.object(outlined_text.baberu, "read", side_effect=["THIS IS A TEST", "THAT IS A TEST"]):
            self.assertEqual(outlined_text.read(candidate, ASSETS), "")
        with patch.object(outlined_text.baberu, "read", side_effect=["THIS IS A TEST.", "This is a test"]):
            self.assertEqual(outlined_text.read(candidate, ASSETS), "THIS IS A TEST.")

    def test_masks_background_cleanup_and_new_strokes(self):
        rgb = self.fixture()
        before = rgb.copy()
        [candidate] = outlined_text.detect(rgb)
        args = (rgb, candidate, "Ein Test!", ASSETS / "fonts")
        self.assertEqual(outlined_text.replace(*args, dry_run=True)[0], "übersetzt")
        np.testing.assert_array_equal(rgb, before)
        self.assertEqual(outlined_text.replace(*args), ("übersetzt", "Bold", "kontur_maske"))
        x, y, w, h = candidate.box
        changed = np.any(rgb != before, axis=2)
        outside = changed.copy()
        outside[y:y+h, x:x+w] = False
        self.assertFalse(outside.any())
        self.assertTrue(changed.any())
        # Pixels changed outside the erase mask must be German lettering, not cleanup.
        outline = np.array(candidate.outline)
        untouched_strokes = rgb[y:y+h, x:x+w][changed[y:y+h, x:x+w] & ~candidate.erase]
        gray_distance = np.max(np.abs(untouched_strokes - outline), axis=1)
        self.assertGreater(np.count_nonzero(gray_distance == 0), 0)


    def test_outlined_letters_flow_through_page_ocr_and_typesetting_without_tesseract_text(self):
        image = Image.fromarray(self.fixture())
        with (patch.object(outlined_text, "read", return_value="THIS IS A TEST."),
              patch.object(ocr, "detect", return_value=[]),
              patch.object(ocr, "positions", side_effect=AssertionError("position OCR not needed here"))):
            analysis = page.recognize(image, "auto", True, "", ASSETS, False, extended=True)
            selected = [record for record in analysis["regions"] if record.get("detector") == "outlined"]
            self.assertEqual(len(selected), 1)
            self.assertEqual(selected[0]["status"], "offen")
            result, records, _ = page.typeset(image, analysis, ["Ein Test!"], True, ASSETS / "fonts")
        self.assertEqual(records[0]["status"], "übersetzt")
        self.assertNotEqual(result.tobytes(), image.tobytes())
