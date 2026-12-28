"""Coverage of bracket headings, nearby print and subtle slant."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from manga_translator import baberu_retry, page, render


class ParagraphTests(TestCase):
    def test_heading_must_match_body_and_cover_both_brackets(self):
        gray = np.full((100, 160), 255, np.uint8)
        for x in (10, 90):
            gray[10:12, x:x+6] = gray[24:26, x:x+6] = 0
        gray[10:26, 10:12] = gray[10:26, 94:96] = 0
        gray[13:23, 24:80:4] = 0
        for y in (35, 57, 79):
            gray[y:y+13, 10:150:3] = 0
        rest = "All trains return to the station."
        first = "* I Note "+rest
        for head, body, valid in (("* [Note]", rest, True), ("* [Notes]", rest, False),
                                  ("* [Note]", rest[:-1], False), ("* Note]", rest, False)):
            with patch.object(baberu_retry, "_agree", side_effect=[head, body]):
                result = baberu_retry.bracket_note(gray, first, None)
                if valid:
                    self.assertEqual(result, (head+" "+body, (10, 10, 86, 16)))
                else:
                    self.assertIsNone(result)

    def test_leaning_stems_distinguish_direction_and_weight(self):
        for thickness in (2, 4):
            ink = np.zeros((28, 240), bool)
            for y in range(20):
                for x in range(8, 226, 14):
                    start = x-y//6
                    ink[y+3, start:start+thickness] = True
            self.assertAlmostEqual(render._leaning_stems(ink), thickness/20)
            self.assertIsNone(render._leaning_stems(ink[:, ::-1]))
        self.assertIsNone(render._leaning_stems(np.repeat(ink[5:6], 20, axis=0)))

    def test_label_needs_another_line_on_paper(self):
        gray = np.full((100, 160), 255, np.uint8)
        label = SimpleNamespace(box=(10, 30, 120, 25), glyph_height=12, paper=255, angle=0)
        self.assertFalse(page._nearby_print(label, gray))
        gray[12:25, 20:90:10] = 0
        gray[12:25, 21:91:10] = 0
        self.assertTrue(page._nearby_print(label, gray))
        label.angle = 12
        self.assertFalse(page._nearby_print(label, gray))

    def test_colored_corner_needs_matching_group_reads(self):
        rgb = np.full((125, 220, 3), 255, np.uint8)
        rgb[:20, :15] = [30, 70, 120]
        for y in (10, 35, 60, 85):
            rgb[y:y+15, 30:188:3] = 0
        first = "The road around the lake"
        second = "is closed until next week."
        text = first+" "+second
        for last in (second, "is closed until next year."):
            with patch.object(baberu_retry, "_agree", side_effect=[text, first, last]):
                self.assertEqual(page._rim_consensus(rgb, text, None), text if last == second else "")
