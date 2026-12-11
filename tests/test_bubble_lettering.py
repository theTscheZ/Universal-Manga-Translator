from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from manga_translator import bubble_lettering, ocr


class BubbleLetteringTests(TestCase):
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
