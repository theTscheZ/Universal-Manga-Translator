"""Rectangular detector bounds should not turn adjacent line art into text."""

from pathlib import Path
from unittest import TestCase

import numpy as np

from manga_translator import detector, ocr, open_ink, render


FONTS = Path(__file__).resolve().parents[1] / ".assets" / "fonts"


class OpenInkTests(TestCase):
    def test_light_dots_allow_layout_but_only_anchored_punctuation_is_removed(self):
        gray = np.full((50, 90), 255, np.uint8)
        gray[6:16:3, 10:70:5] = 204
        gray[20:30, 14:75:3] = 0
        gray[20:30, 74:76] = 0
        gray[32:34, 74:76] = 0
        gray[:, 85:87] = 50
        ink = (gray < 155) & (np.indices(gray.shape)[0] < 30)
        ink[:, 80:] = False
        isolated = (ink, ink.copy(), gray >= 218)
        reading = ocr.Reading("en", "WHO?", 0, [(14, 20, 65, 16)], False)
        _, erase, safe = open_ink.light_screen(gray, isolated, reading)
        self.assertTrue(safe[6, 10])
        self.assertFalse(erase[6, 10])
        self.assertTrue(erase[32, 74])
        self.assertFalse(erase[:, 85:].any())
        self.assertFalse(safe[:, 85:87].any())
        reading.text = "WHO"
        self.assertFalse(open_ink.light_screen(gray, isolated, reading)[1][32, 74])

    def setUp(self):
        if not (FONTS / "ComicNeue-Regular.ttf").is_file():
            self.skipTest("Project fonts are not installed.")

    def test_detector_box_preserves_frame_and_replaces_all_verified_letters(self):
        gray = np.full((145, 105), 255, np.uint8)
        gray[:60, :8] = 0                  # Art overlapping a padded word box
        gray[:, 97:99] = 0                 # Panel divider
        glyphs = np.zeros_like(gray, dtype=bool)
        for y in (16, 61, 105):
            for x in (20, 43, 65):
                glyphs[y:y+24, x:x+9] = True
        gray[glyphs] = 0
        source = np.repeat(gray[:, :, None], 3, axis=2)
        region = detector.rectangle((0, 0, gray.shape[1], gray.shape[0]))
        reading = ocr.Reading("en", "NOO OOO WAY", 90, [(2, 14, 78, 28), (18, 60, 59, 26),
                              (18, 104, 59, 26)], False, ["NOO", "OOO", "WAY"])
        allowed = render._word_areas(region, reading)
        chosen, erase, _ = open_ink.separate(gray, allowed, reading, 155)
        np.testing.assert_array_equal(chosen, glyphs)
        self.assertTrue(erase[glyphs].all())
        painted = source.copy()
        dry = render.replace(painted, gray, region, reading, "AUF KEINEN FALL", FONTS,
                             allow_rim_clip=True, dry_run=True)
        np.testing.assert_array_equal(painted, source)
        written = render.replace(painted, gray, region, reading, "AUF KEINEN FALL", FONTS, allow_rim_clip=True)
        self.assertEqual(dry, written)
        self.assertEqual(written[0], "übersetzt")
        self.assertIn("schrift_getrennt", written[2])
        np.testing.assert_array_equal(painted[:60, :8], source[:60, :8])
        np.testing.assert_array_equal(painted[:, 97:99], source[:, 97:99])

        # A detached accidental stroke cluster is not an entire known word.
        reading.word_texts[0] = "MISSINGLETTERS"
        untouched = source.copy()
        failed = render.replace(untouched, gray, region, reading, "AUF KEINEN FALL", FONTS, allow_rim_clip=True)
        self.assertEqual(failed[0], "tinte_am_rand")
        np.testing.assert_array_equal(untouched, source)
