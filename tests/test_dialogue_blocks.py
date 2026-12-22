from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import cv2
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

    def test_diagonal_one_line_reply_requires_two_confirmations(self):
        paragraph(self.gray, 99, 32)
        paragraph(self.gray, 21, 86, 1)
        with patch.object(baberu, "read", side_effect=["ANSWER", "ANSWER", "QUESTION", "QUESTION"]):
            pair = page._separate_dialogue(self.gray, self.region, Path("."), True)
        self.assertEqual([text for _, text in pair], ["QUESTION", "ANSWER"])
        with patch.object(baberu, "read", side_effect=["ANSWER", "OTHER"]):
            self.assertIsNone(page._separate_dialogue(self.gray, self.region, Path("."), True))

    def test_short_word_on_same_row_is_not_a_reply(self):
        paragraph(self.gray, 99, 32)
        paragraph(self.gray, 21, 66, 1)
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

    def test_joined_contour_requires_ink_in_both_interiors(self):
        mask = np.zeros_like(self.gray)
        cv2.ellipse(mask, (53, 105), (32, 44), 0, 0, 360, 255, -1)
        cv2.ellipse(mask, (114, 68), (36, 45), 0, 0, 360, 255, -1)
        region = ocr.Region(self.region.box, mask)
        paragraph(self.gray, 34, 91, 1)
        self.assertFalse(dialogue_blocks.joined_interiors(self.gray, region))
        paragraph(self.gray, 93, 58, 1)
        self.assertTrue(dialogue_blocks.joined_interiors(self.gray, region))
        cv2.ellipse(mask, (82, 88), (69, 65), 0, 0, 360, 255, -1)
        self.assertFalse(dialogue_blocks.joined_interiors(self.gray, region))

    def test_outlined_fragment_with_nearby_glyphs_is_distinguished_from_plain_dialogue(self):
        gray = np.full((125, 175), 65, np.uint8)
        box = (46, 61, 47, 10)
        gray[56:76, 43:96] = 255
        paragraph(gray, *box[:2], 1)
        self.assertFalse(free_rows.adjacent_lettering(gray, box, 10))
        gray[37:54, 43:96] = 255
        paragraph(gray, 46, 40, 1)
        self.assertTrue(free_rows.adjacent_lettering(gray, box, 10))
        gray[gray == 65] = 255
        self.assertFalse(free_rows.adjacent_lettering(gray, box, 10))
