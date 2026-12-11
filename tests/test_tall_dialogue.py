"""Preserve complete short balloons and reread tall display lettering locally."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image

from manga_translator import ocr, page, render


ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class TallDialogueTests(TestCase):
    def test_tall_geometry_prompts_consensus_crop_and_keeps_stop(self):
        image = Image.new("RGB", (133, 291), "white")
        region = ocr.Region((0, 0, *image.size), np.full((291, 133), 255, np.uint8))
        words = [(52, 96, 39, 19), (45, 120, 54, 20), (43, 144, 59, 19), (34, 167, 76, 20)]
        reading = ocr.Reading("en", "OK~~~~~~~~", 0, words, False)
        with patch.object(page.baberu, "read", side_effect=["OK-ST~~~~OP THERE!", "OK-ST~~~OP THERE!"]) as read:
            self.assertEqual(page._restore_tall_read(image, reading, reading.text, region, ASSETS), "OK- STOP THERE!")
            self.assertLess(read.call_args_list[0].args[0].height, image.height / 2)
        with patch.object(page.baberu, "read", side_effect=["OK-STOP THERE!", "OK-GO HOME!"]):
            self.assertIsNone(page._restore_tall_read(image, reading, reading.text, region, ASSETS))

    def test_tall_shout_keeps_three_rows_and_readable_font(self):
        if not (ASSETS / "fonts" / "ComicNeue-Regular.ttf").is_file():
            self.skipTest("Project fonts are not installed.")
        gray = np.full((291, 133), 255, np.uint8)
        words = [(52, 96, 39, 19), (45, 120, 54, 20), (43, 144, 59, 19), (34, 167, 76, 20)]
        for x, y, w, h in words:
            gray[y:y+h, x:x+w] = 0
        region = ocr.Region((0, 0, 133, 291), np.full_like(gray, 255))
        reading = ocr.Reading("en", "OK- STOP THERE!", 0, words, False)
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        with patch.object(render, "_draw_lines", wraps=render._draw_lines) as draw:
            self.assertEqual(render.replace(rgb, gray, region, reading, "OKAY— STOOOPP DA!", ASSETS / "fonts")[0],
                             "übersetzt")
        placements = draw.call_args.args[1]
        self.assertEqual(len(placements), 3)
        self.assertGreaterEqual(min(font.size for runs, _, _ in placements for _, _, font in runs), 18)

    def test_missing_rim_glyph_is_never_partially_repainted(self):
        gray = np.full((88, 43), 255, np.uint8)
        mask = np.zeros_like(gray)
        mask[:, 4:42] = 255
        word = (8, 39, 26, 8)
        gray[39:47, 8:34] = 40
        gray[39:47, 36:39] = 50
        mask[39:47, 36:39] = 0
        region = ocr.Region((0, 0, 43, 88), mask)
        reading = ocr.Reading("en", "HARS", 0, [word], False)
        self.assertIsNotNone(render.tiny_uncovered_rim(gray, region, reading, 155))
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        before = rgb.copy()
        self.assertEqual(render.replace(rgb, gray, region, reading, "HART", ASSETS / "fonts",
                                        allow_rim_clip=True)[0], "tinte_am_rand")
        np.testing.assert_array_equal(rgb, before)

    def test_legacy_partial_bubble_is_not_repainted(self):
        image = Image.new("RGB", (50, 100), "white")
        proposal = {"status": "offen", "box": [5, 50, 30, 30], "original": "I give!",
                    "region_slice": [5, 20, 30, 60], "reason": "Nur sicher lokalisierte Zeilen erkannt; Randtinte bleibt stehen"}
        with patch.object(render, "replace") as replace:
            painted, rows, _ = page.typeset(image, {"regions": [proposal], "extended": True},
                                            ["Ich gebe auf!"], True, ASSETS / "fonts")
        self.assertEqual(rows[0]["status"], "tinte_am_rand")
        np.testing.assert_array_equal(np.asarray(painted), np.asarray(image))
        replace.assert_not_called()
