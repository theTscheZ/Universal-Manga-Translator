from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from manga_translator import baberu, detector, dialogue_blocks, free_rows, ocr, page


def paragraph(gray, x, y, lines=3):
    for top in range(y, y+lines*17, 17):
        for left in range(x, x+50, 10):
            gray[top:top+10, left:left+3] = 0
            gray[top:top+3, left:left+7] = 0


class DialogueTests(TestCase):
    def setUp(self):
        self.gray = np.full((180, 190), 255, np.uint8)
        self.region = ocr.Region((0, 0, 190, 180), np.full_like(self.gray, 255))

    def test_horizontal_order_and_no_partial_confirmation(self):
        paragraph(self.gray, 15, 55)
        paragraph(self.gray, 82, 20)
        for rtl in (True, False):
            with patch.object(baberu, "read", side_effect=["NORTH", "NORTH", "EAST", "EAST"]):
                result = page._separate_dialogue(self.gray, self.region, Path("."), rtl)
                expected = ["EAST", "NORTH"] if rtl else ["NORTH", "EAST"]
                self.assertEqual([text for _, text in result], expected)
        with patch.object(baberu, "read", side_effect=["NORTH", "NORTH", "EAST", "WEST"]):
            self.assertFalse(page._separate_dialogue(self.gray, self.region, Path("."), True))

    def test_aligned_word_spaces_do_not_split(self):
        paragraph(self.gray, 15, 30)
        paragraph(self.gray, 70, 30)
        self.assertFalse(list(dialogue_blocks.candidates(self.gray, self.region)))

    def test_offset_paragraphs_preserve_top_to_bottom_order(self):
        paragraph(self.gray, 22, 16)
        paragraph(self.gray, 59, 100)
        with patch.object(baberu, "read", side_effect=["FIRST", "FIRST", "LAST", "LAST"]):
            result = page._separate_dialogue(self.gray, self.region, Path("."), True)
            self.assertEqual([text for _, text in result], ["FIRST", "LAST"])
            self.assertLessEqual(result[0][0][1]+result[0][0][3], result[1][0][1])

    def test_nested_balloon_pair_needs_two_text_interiors(self):
        children = [detector.rectangle((x, 25, 70, 105)) for x in (10, 104)]
        paragraph(self.gray, 20, 50)
        self.assertEqual(list(ocr._nested_balloons(self.gray, [self.region], children)), [self.region])
        paragraph(self.gray, 115, 50)
        self.assertEqual(list(ocr._nested_balloons(self.gray, [self.region], children)), children)

    def test_narrow_internal_stem_is_present_in_ocr_image(self):
        paragraph(self.gray, 30, 42, 1)
        self.gray[42:52, 48] = 0
        [candidate] = free_rows.detect(self.gray)
        self.assertTrue(np.all(np.asarray(candidate.ocr_image)[4:14, 22] == 0))
