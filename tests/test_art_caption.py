from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import art_caption, page


class ArtCaptionTests(TestCase):
    def setUp(self):
        y, x = np.indices((112, 150))
        gray = np.where(x < 80, 36, 138) + ((x+2*y) % 7)*6
        image = Image.fromarray(gray.astype(np.uint8))
        self.font = ImageFont.load_default(size=20)
        ImageDraw.Draw(image).multiline_text(
            (75, 56), "Close the\ncurtains,\nplease!", fill=0, align="center", anchor="mm",
            font=self.font, stroke_fill=255, stroke_width=3, spacing=8)
        self.gray = np.asarray(image)
        self.rgb = np.repeat(self.gray[:, :, None], 3, axis=2)
        self.box = (0, 0, *image.size)

    def test_isolated_rows_require_complete_dark_cores(self):
        candidate = art_caption.detect(self.gray, self.box)
        self.assertIsNotNone(candidate)
        self.assertEqual(len(candidate.rows), 3)
        self.assertTrue(candidate.erase[self.gray == 0].all())
        self.assertFalse(candidate.erase[:, :10].any())
        crossed = self.gray.copy()
        crossed[54:59] = 0
        self.assertIsNone(art_caption.detect(crossed, self.box))

    def test_failed_layout_and_dry_run_never_clear_the_source(self):
        found = art_caption.detect(self.gray, self.box)
        original = self.rgb.copy()
        with patch.object(art_caption.render, "_font", side_effect=lambda path, size: ImageFont.load_default(size=size)):
            for text, dry_run, expected in (("Kurz", False, "text_passt_nicht"),
                                             ("Bitte zieh zu", True, "übersetzt")):
                status, _, _ = art_caption.replace(self.rgb, found, text, Path("."), dry_run=dry_run)
                self.assertEqual(status, expected)
                np.testing.assert_array_equal(original, self.rgb)

    def test_do_not_release_fragments_across_a_crossed_middle_row(self):
        rows = [dict(box=[15, y, 120, 25], status="offen", glyph_mask="floating",
                     original="More", text_confirmed=True) for y in (10, 70)]
        gray = self.gray.copy()
        gray[54:59] = 0
        page._art_paragraphs(gray, self.rgb, rows, Path("."))
        self.assertTrue(all(r["status"] == "ocr_unsicher" for r in rows))
        self.assertTrue(all("text_confirmed" not in r for r in rows))

    def test_white_outline_must_not_cover_a_protected_line(self):
        found = art_caption.detect(self.gray, self.box)
        line = np.zeros_like(found.ink)
        line[:, 75] = True
        found.protected = line
        found.erase[line] = False
        self.rgb[line] = 0
        with patch.object(art_caption.render, "_font", side_effect=lambda path, size: ImageFont.load_default(size=size)):
            status, _, _ = art_caption.replace(self.rgb, found, "An der Tür", Path("."))
        self.assertEqual(status, "übersetzt")
        self.assertFalse(self.rgb[line].any())
