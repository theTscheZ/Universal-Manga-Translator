"""Only bounded fitting and exact verified text participate in render fallbacks."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from manga_translator import bubble_lettering, ocr, render


FONTS = Path(__file__).resolve().parents[1] / ".assets" / "fonts"


class RenderFallbackTests(TestCase):
    def setUp(self):
        if not (FONTS / "ComicNeue-Regular.ttf").is_file():
            self.skipTest("Project fonts are not installed.")

    def test_short_dialogue_keeps_source_rows_pitch_and_center(self):
        gray = np.full((150, 260), 255, np.uint8)
        for y in (35, 55, 75):
            for x in range(100, 160, 10):
                gray[y:y+12, x:x+6] = 0
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        region = ocr.Region((0, 0, 260, 150), np.full_like(gray, 255))
        reading = ocr.Reading("en", "One two three", 0, [(100, y, 60, 12) for y in (35, 55, 75)], False)
        with patch.object(render, "_draw_lines", wraps=render._draw_lines) as draw:
            result = render.replace(rgb, gray, region, reading, "Auf die **Plätze**", FONTS)
        self.assertEqual(result[0], "übersetzt")
        layout = draw.call_args.args[1]
        self.assertEqual(len(layout), 3)
        self.assertEqual([line[2] - layout[0][2] for line in layout], [0, 20, 40])
        bounds = render._placement_bounds(layout)
        self.assertAlmostEqual((bounds[0][1] + bounds[-1][3]) / 2, 61, delta=2)
        self.assertTrue(all(a[3] < b[1] for a, b in zip(bounds, bounds[1:])))

    def test_low_dots_do_not_shrink_a_line_between_ellipses(self):
        gray = np.full((36, 210), 255, np.uint8)
        for x in range(60, 150, 12):
            gray[8:27, x:x+7] = 0
        gray[24:27, 24:34] = gray[24:27, 170:180] = 0
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        region = ocr.Region((0, 0, 210, 36), np.full_like(gray, 255), detected_text=True)
        reading = ocr.Reading("en", "... wait ...", 0,
                              [(24, 24, 10, 3), (60, 8, 92, 19), (170, 24, 10, 3)], False)
        with patch.object(render, "_draw_lines", wraps=render._draw_lines) as draw:
            result = render.replace(rgb, gray, region, reading, "... Halt ...", FONTS)
        self.assertEqual(result[0], "übersetzt")
        bounds = render._placement_bounds(draw.call_args.args[1])
        self.assertEqual(len(bounds), 1)
        self.assertAlmostEqual(bounds[0][3] - bounds[0][1], 19, delta=2)

    def test_irregular_gaps_do_not_define_a_paragraph(self):
        ink = np.zeros((90, 60), bool)
        for top in (5, 20, 72):
            ink[top:top+10, 10:50:5] = True
        self.assertIsNone(render.source_lines(ink, render._words("Drei Wörter hier")))

    def test_confirmed_rows_respect_upright_type_and_local_emphasis(self):
        ink = np.zeros((70, 180), bool)
        for x in range(40, 140, 12):
            ink[25:43, x:x+6] = True
        safe = np.full(ink.shape, 255, np.uint8)
        region = ocr.Region((0, 0, 180, 70), safe)
        found = bubble_lettering.Candidate(ink, ink, safe, 18)
        rgb = np.repeat(safe[:, :, None], 3, axis=2)
        with patch.object(render, "_draw_lines", wraps=render._draw_lines) as draw:
            result = bubble_lettering.replace(rgb, region, found, "Nur **heute**", FONTS)
        self.assertEqual(result[:2], ("übersetzt", "Regular"))
        runs = [font.getname()[1] for line, _, _ in draw.call_args.args[1] for _, _, font in line]
        self.assertEqual(runs, ["Regular", "Bold"])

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
