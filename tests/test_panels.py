import unittest

import cv2
import numpy as np

from manga_translator.ocr import Region
from manga_translator.panels import reading_order


class PanelTests(unittest.TestCase):
    def test_staggered_frames_complete_right_panel_before_left(self):
        image = np.full((400, 440), 255, np.uint8)
        cv2.rectangle(image, (14, 14), (203, 378), 0, 4)
        cv2.rectangle(image, (229, 30), (426, 376), 0, 4)
        left = Region((40, 35, 40, 25), None)
        top = Region((270, 70, 40, 25), None)
        bottom = Region((285, 265, 40, 25), None)
        self.assertEqual(reading_order(image, [left, top, bottom], True),
                         [(1, top), (1, bottom), (2, left)])
        self.assertEqual(reading_order(image, [left, top, bottom], False),
                         [(1, left), (2, top), (2, bottom)])
