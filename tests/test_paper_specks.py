from unittest import TestCase

import numpy as np

from manga_translator import render


class PaperSpeckTests(TestCase):
    def test_only_small_neutral_groups_inside_safe_area(self):
        image = np.full((28, 54, 3), 255, np.uint8)
        erase = np.zeros(image.shape[:2], bool)
        erase[10:18, 3:51] = True
        safe = np.ones_like(erase)
        image[8, 4:48:4] = 238
        image[18, 3:12] = 237
        image[18, 16] = (230, 245, 240)
        image[18, 20] = 160
        image[18:21, 25] = 235
        image[18, 30:32] = 235
        safe[18, 31] = False
        expected = erase.copy()
        expected[8, 4:48:4] = True
        np.testing.assert_array_equal(render._paper_specks(image, erase, safe), expected)

    def test_lone_dot_is_preserved(self):
        image = np.full((20, 20, 3), 255, np.uint8)
        image[9, 8] = 236
        erase = np.zeros(image.shape[:2], bool)
        erase[10:15] = True
        np.testing.assert_array_equal(render._paper_specks(image, erase, ~erase), erase)
