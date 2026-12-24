from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import ImageFont

from manga_translator import bubble_lettering, ocr


class BubbleLetteringTests(TestCase):
    def test_paired_labels_require_two_lobes_and_a_matching_joint_read(self):
        gray = np.full((40, 82), 255, np.uint8)
        mask = np.full_like(gray, 255)
        region = ocr.Region((0, 0, 82, 40), mask)
        for start in (6, 48):
            for x in range(start, start+30, 6):
                gray[14:26, x:x+5] = 0
        self.assertFalse(bubble_lettering.paired_labels(gray, region))
        mask[:11, 38:44] = mask[29:, 38:44] = 0
        parts = bubble_lettering.paired_labels(gray, region)
        self.assertEqual(len(parts), 2)
        for combined, count in (("NORTH SOUTH", 2), ("MOUTH SOUTH", 0)):
            replies = ["NORTH"]*4 + ["SOUTH"]*4 + [combined]*2
            with patch.object(bubble_lettering.baberu, "read", side_effect=replies):
                pair = bubble_lettering.read_label_pair(gray, region, "MORTH SOUTH", Path("."))
            self.assertEqual(len(pair), count)
        gray[17:23, 35:49] = 0
        self.assertFalse(bubble_lettering.paired_labels(gray, region))

    def test_condensed_type_retains_height_and_checks_the_full_footprint(self):
        ink = np.zeros((28, 54), bool)
        ink[8:20, 7:47] = True
        found = bubble_lettering.Candidate(ink, ink, np.ones_like(ink), 12)
        with patch.object(bubble_lettering.render, "_font", return_value=ImageFont.load_default(size=48)):
            glyphs = bubble_lettering._condensed_word(found, "Winter", Path("."))
            left, top, right, bottom = glyphs.getbbox()
            self.assertGreaterEqual(bottom-top, 11)
            self.assertLessEqual(right-left, 40)
            found.safe[:, 27] = False
            self.assertIsNone(bubble_lettering._condensed_word(found, "Winter", Path(".")))

    def test_detector_label_keeps_surrounding_frame(self):
        gray = np.full((24, 44), 255, np.uint8)
        region = ocr.Region((0, 0, 44, 24), np.full_like(gray, 255), detected_text=True)
        gray[:, :3] = 0
        gray[:, -3:] = 0
        for x in range(5, 40, 6):
            gray[6:18, x:x+5] = 0
        gray[13, 3:5] = 135
        found = bubble_lettering.dense_label(gray, region)
        self.assertFalse(found.erase[:, :4].any())
        self.assertTrue(found.erase[6:18, 5:10].all())
        with patch.object(bubble_lettering.baberu, "read", return_value="SPRING"):
            self.assertEqual(bubble_lettering.compact_capitals(gray, region, "SPRIMG", Path(".")), "SPRING")
        gray[13, 3:5] = 0
        self.assertIsNone(bubble_lettering.dense_label(gray, region))

    def test_punctuation_and_screen_dots_on_opposite_sides_of_wall(self):
        gray = np.full((80, 120), 255, np.uint8)
        region = ocr.Region((0, 0, 120, 80), np.full_like(gray, 255), detected_text=True)
        gray[10:71:20, 86:88] = 0
        gray[:, 94:96] = 0
        gray[::4, 100::4] = 0
        for y in (10, 30, 50):
            gray[y:y+12, 16:83:4] = 0
        found = bubble_lettering.row_candidate(gray, region)
        self.assertTrue(found.erase[30, 86])
        self.assertFalse(found.erase[:, 94:].any())
        self.assertFalse(found.safe[:, 94:].any())

    def test_dense_capitals_require_agreement_at_multiple_paddings(self):
        gray = np.full((52, 60), 255, np.uint8)
        region = ocr.Region((0, 0, 60, 52), np.full_like(gray, 255))
        for x in range(13, 49, 6):
            gray[20:32, x:x+5] = 0
        with patch.object(bubble_lettering.baberu, "read", return_value="SPRING"):
            self.assertEqual(bubble_lettering.compact_capitals(gray, region, "SPRIMG", Path(".")), "SPRING")
        with patch.object(bubble_lettering.baberu, "read", side_effect=["SPRING", "SPRING", "SPRINT"]):
            self.assertEqual(bubble_lettering.compact_capitals(gray, region, "SPRIMG", Path(".")), "")
        gray[:, 14:17] = 255
        gray[:, 20:23] = 255
        gray[:, 26:29] = 255
        self.assertIsNone(bubble_lettering.compact_capitals(gray, region, "SPRIMG", Path(".")))

    def test_long_split_paragraph_requires_three_complete_reads(self):
        ink = np.zeros((104, 120), bool)
        for y in range(5, 96, 15):
            ink[y:y+10, 5:115:3] = True
        found = bubble_lettering.Candidate(ink, ink, ~ink, 10)
        text = "The traveler followed a winding path down the hillside and stopped beside the river to rest for a moment."
        with patch.object(bubble_lettering.baberu, "read", return_value=text) as read:
            self.assertIsNone(bubble_lettering.confirm(found, None, Path(".")))
            read.reset_mock()
            self.assertEqual(bubble_lettering.confirm(found, None, Path("."), paragraph=True), text)
            self.assertEqual(read.call_count, 3)
        with patch.object(bubble_lettering.baberu, "read", side_effect=[text, text, text[:-6]]):
            self.assertIsNone(bubble_lettering.confirm(found, None, Path("."), paragraph=True))

    def setUp(self):
        self.gray = np.full((110, 75), 255, dtype=np.uint8)
        self.region = ocr.Region((5, 5, 35, 100), np.full((100, 35), 255, dtype=np.uint8), extra_outline=True)
        self.gray[5:105, 4] = 0  # Straight edge of neighboring panel outside the bubble
        self.gray[5:105, 37] = 0  # Adjacent curve/rule protected in the rectangle
        for y in (41, 52):
            for x in (11, 16, 23, 28):
                self.gray[y:y+7, x:x+3] = 0

    def test_candidate_keeps_both_rows_and_leaves_art_unselected(self):
        found = bubble_lettering.candidate(self.gray, self.region, open_rim=True)
        self.assertIsNotNone(found)
        self.assertEqual(int(found.letters.sum()), 2 * 4 * 3 * 7)
        self.assertFalse(found.erase[:, 32].any())
        self.assertFalse(found.safe[:, 31:34].any())
        self.assertFalse(found.safe[:, 0].any())

    def test_rim_fallback_requires_real_straight_panel_rule(self):
        self.gray[:, 4] = 255
        self.assertIsNone(bubble_lettering.candidate(self.gray, self.region, open_rim=True))

    def test_disagreeing_visual_read_cannot_replace_confirmed_original(self):
        found = bubble_lettering.candidate(self.gray, self.region)
        with patch.object(bubble_lettering.baberu, "read", side_effect=["COME BACK!", "COME NOW!"]):
            self.assertIsNone(bubble_lettering.confirm(found, "Come back!", Path(".")))
        with patch.object(bubble_lettering.baberu, "read", side_effect=["Come back!", "COME BACK!"]):
            self.assertEqual(bubble_lettering.confirm(found, "Come back!", Path(".")), "Come back!")

    def test_one_row_is_not_enough_evidence(self):
        self.gray[52:59, 5:35] = 255
        self.assertIsNone(bubble_lettering.candidate(self.gray, self.region, open_rim=True))

    def test_halftone_dots_do_not_hide_complete_letter_rows(self):
        y, x = np.indices(self.gray.shape)
        paper = self.gray == 255
        self.gray[paper] = np.where((x + y) % 3 == 0, 164, 222)[paper]
        found = bubble_lettering.candidate(self.gray, self.region)
        self.assertIsNotNone(found)
        self.assertTrue(found.textured)
        self.assertEqual(int(found.letters.sum()), 2 * 4 * 3 * 7)
        self.assertFalse(found.erase[:, 32].any())
        with patch.object(bubble_lettering.baberu, "read", return_value="COME BACK!"):
            self.assertEqual(bubble_lettering.confirm(found, "Come back!", Path(".")), "Come back!")
