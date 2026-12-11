"""Only bounded fitting and exact verified text participate in render fallbacks."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from manga_translator import ocr, render


FONTS = Path(__file__).resolve().parents[1] / ".assets" / "fonts"


class RenderFallbackTests(TestCase):
    def setUp(self):
        if not (FONTS / "ComicNeue-Regular.ttf").is_file():
            self.skipTest("Project fonts are not installed.")

    def test_long_text_uses_inner_margin_then_readable_font_floor(self):
        gray = np.full((36, 78), 255, np.uint8)
        gray[8:26, 11:23] = 0
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        original = rgb.copy()
        region = ocr.Region((0, 0, 78, 36), np.full_like(gray, 255))
        reading = ocr.Reading("en", "Original!", 0, [(11, 8, 12, 18)], False)
        with (patch.object(render, "_word_breaks", return_value=()),
              patch.object(render, "_draw_lines", wraps=render._draw_lines) as draw):
            dry = render.replace(rgb, gray, region, reading, "Zurückbleiben!", FONTS, dry_run=True)
            np.testing.assert_array_equal(rgb, original)
            self.assertEqual(render.replace(rgb, gray, region, reading, "Zurückbleiben!", FONTS), dry)
        self.assertEqual(dry[0], "übersetzt")
        self.assertTrue(dry[2].endswith("+enger_satz"))
        sizes = [font.size for runs, _, _ in draw.call_args.args[1] for _, _, font in runs]
        self.assertTrue(all(9 <= size < 14 for size in sizes))
        np.testing.assert_array_equal(rgb[[0, -1]], original[[0, -1]])
        np.testing.assert_array_equal(rgb[:, [0, -1]], original[:, [0, -1]])

    def test_confirmed_text_can_leave_small_rim_overlap_and_still_render(self):
        gray = np.full((100, 125), 255, np.uint8)
        gray[24:30, :11] = 0
        gray[49:61, 40:73] = 0
        original = np.repeat(gray[:, :, None], 3, axis=2)
        region = ocr.Region((0, 0, 125, 100), np.full_like(gray, 255))
        reading = ocr.Reading("en", "Orig inal", 0, [(0, 24, 11, 6), (40, 49, 33, 12)], False)
        dry = render.replace(original.copy(), gray, region, reading, "Na gut!", FONTS)
        self.assertEqual(dry[0], "tinte_am_rand")
        painted = original.copy()
        status, _, method = render.replace(painted, gray, region, reading, "Na gut!", FONTS, allow_rim_clip=True)
        self.assertEqual(status, "übersetzt")
        self.assertIn("+rand_geclippt", method)
        np.testing.assert_array_equal(painted[:, :2], original[:, :2])
        self.assertFalse(np.array_equal(painted, original))

        # A mostly obscured word is not a small remainder.
        reading.words[0] = (0, 24, 3, 6)
        untouched = original.copy()
        status, _, _ = render.replace(untouched, gray, region, reading, "Na gut!", FONTS, allow_rim_clip=True)
        self.assertEqual(status, "tinte_am_rand")
        np.testing.assert_array_equal(untouched, original)
