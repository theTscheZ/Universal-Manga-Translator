"""Only right-to-left stepped captions start in their upper-right lobe."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

from manga_translator import ocr, render


FONTS = Path(__file__).resolve().parents[1] / ".assets" / "fonts"


class SteppedCaptionTests(TestCase):
    def setUp(self):
        self.mask = np.zeros((204, 160), np.uint8)
        self.mask[4:133, 82:156] = 255
        self.mask[62:200, 4:104] = 255

    def test_only_stable_rectangular_lobes_activate_stepped_typesetting(self):
        self.assertTrue(render._stepped_caption(self.mask))
        self.assertFalse(render._stepped_caption(np.full_like(self.mask, 255)))
        oval = cv2.ellipse(np.zeros_like(self.mask), (80, 102), (76, 96), 0, 0, 360, 255, cv2.FILLED)
        self.assertFalse(render._stepped_caption(oval))
        self.assertFalse(render._stepped_caption(np.fliplr(self.mask)))

    def test_draw_starts_in_top_right_then_flows_to_lower_left_without_touching_art(self):
        gray = np.where(self.mask > 0, 255, 25).astype(np.uint8)
        gray[84:95, 31:90] = 0
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        original = rgb.copy()
        region = ocr.Region((0, 0, 160, 204), self.mask)
        reading = ocr.Reading("en", "Original", 0.0, [(31, 84, 59, 11)], False)
        text = "Ein freundlicher junger Mann, der äußerst gut aussah."
        with patch.object(render, "_draw_lines", wraps=render._draw_lines) as draw:
            self.assertEqual(render.replace(rgb, gray, region, reading, text, FONTS)[0], "übersetzt")
        lines = draw.call_args.args[1]
        first_runs, first_x, first_y = lines[0]
        self.assertTrue(first_runs[0][0].startswith("Ein"))
        self.assertGreater(first_x, 82)
        self.assertLessEqual(first_y, 66)
        self.assertLess(lines[-1][1], 82)
        self.assertTrue(np.array_equal(rgb[self.mask == 0], original[self.mask == 0]))
