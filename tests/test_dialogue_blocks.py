from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

from manga_translator import baberu, bubble_lettering, detector, dialogue_blocks, free_rows, ocr, page


def paragraph(gray, x, y, lines=3):
    for top in range(y, y+lines*17, 17):
        for left in range(x, x+50, 10):
            gray[top:top+10, left:left+3] = 0
            gray[top:top+3, left:left+7] = 0


class DialogueTests(TestCase):
    def test_caption_follows_short_baseline_letters_but_not_background_dots(self):
        gray = np.full((90, 150), 255, np.uint8)
        gray[6:20] = 100
        self.assertTrue(free_rows._mixed_background(gray, 35, 20, 98, 65, 12))
        gray[:20] = 255
        self.assertFalse(free_rows._mixed_background(gray, 35, 20, 98, 65, 12))
        paragraph(gray, 45, 50, 1)
        gray[51:60, 35:42] = gray[51:60, 25:32] = 0
        gray[57:60, 20:22] = 0
        gray[48:60, 94:96] = 0
        _, labels, stats, _ = cv2.connectedComponentsWithStats((gray < 115).astype(np.uint8))
        row = 45, 50, 92, 60, 12, [labels[50, x] for x in range(45, 95, 10)]
        left, top, right, bottom, _, ids = free_rows._baseline_ends(gray, labels, stats, row)
        self.assertEqual((left, top, right, bottom), (25, 48, 96, 60))
        self.assertNotIn(labels[57, 20], ids)

    def test_paired_columns_between_side_walls_ignore_exterior_hatching(self):
        gray = np.full((130, 170), 255, np.uint8)
        gray[:, 9:12] = gray[:, 158:161] = 0
        gray[::3, :10] = 0
        paragraph(gray, 26, 48, 4)
        paragraph(gray, 95, 14, 5)
        region = detector.rectangle((0, 0, 170, 130))
        [(columns, parts)] = dialogue_blocks.candidates(gray, region)
        self.assertTrue(columns)
        for (x, y, w, h), ink in parts:
            self.assertGreater(x, 12)
            self.assertLess(x+w, 158)
            np.testing.assert_array_equal(ink, gray[y:y+h, x:x+w] < 155)
        # A protrusion toward the text cannot be discarded as exterior art.
        gray[60:64, 11:17] = 0
        self.assertEqual(list(dialogue_blocks.candidates(gray, region)), [])

    def test_partial_outline_needs_a_continuous_path_outside_the_paragraph(self):
        gray = np.full((120, 120), 255, np.uint8)
        mask = np.full_like(gray, 255)
        paragraph(gray, 20, 32, 3)
        gray[:100, 4:6] = 0
        mask[:, 4:6] = 0
        mask[35:44, 4:6] = 255
        _, tags = cv2.connectedComponents(((gray < 155) & (mask > 0)).astype(np.uint8))
        ids = [tags[36, 4]]
        core = tags > 0
        core[:, :10] = False
        self.assertTrue(dialogue_blocks._outside_contour(gray, tags, ids, core, 10))
        crossed = gray.copy()
        crossed[33, 5:22] = 0
        self.assertFalse(dialogue_blocks._outside_contour(crossed, tags, ids, core, 10))
        gray[:30, 4:6] = 255
        self.assertFalse(dialogue_blocks._outside_contour(gray, tags, ids, core, 10))

    def test_leading_dash_needs_first_row_and_adjacent_letters(self):
        for y, accepted in ((24, True), (10, False), (41, False)):
            gray = np.full((90, 110), 255, np.uint8)
            paragraph(gray, 35, 20)
            gray[y:y+2, 17:33] = 0
            region = ocr.Region((0, 0, 110, 90), np.full_like(gray, 255))
            found = bubble_lettering.row_candidate(gray, region, split=True)
            self.assertEqual(bool(found.erase[y, 21]), accepted)
            if accepted:
                with patch.object(baberu, "read", side_effect=["—COME HERE", "COME HERE"]):
                    self.assertIsNone(bubble_lettering.confirm(found, None, Path(".")))

    def test_isolated_leading_row_requires_complete_read_and_no_other_owner(self):
        gray = np.full((130, 120), 255, np.uint8)
        paragraph(gray, 36, 57, 2)
        gray[40:50, 57:63] = 0
        region = detector.rectangle((20, 51, 80, 46))
        reading = ocr.Reading("en", "FOUND IT", 0., [(16, 6, 48, 10), (16, 23, 48, 10)], False)
        with patch.object(baberu, "read", return_value="I FOUND IT"):
            box, text = page._leading_row(gray, region, reading, [region], Path("."))
            self.assertEqual(text, "I FOUND IT")
            self.assertLess(box[1], 40)
            other = detector.rectangle((53, 38, 14, 14))
            self.assertIsNone(page._leading_row(gray, region, reading, [region, other], Path(".")))
        with patch.object(baberu, "read", return_value="I LOST IT"):
            self.assertIs(page._leading_row(gray, region, reading, [region], Path(".")), False)

    def test_distant_thin_contour_does_not_veto_paragraphs(self):
        paragraph(self.gray, 100, 8)
        paragraph(self.gray, 20, 80)
        cv2.line(self.gray, (50, 152), (63, 165), 0)
        pairs = list(dialogue_blocks.candidates(self.gray, self.region))
        self.assertTrue(pairs)
        for _, parts in pairs:
            self.assertTrue(all(y+h < 152 for (_, y, _, h), _ in parts))
        self.gray[152:165, 50:54] = 0
        self.assertFalse(list(dialogue_blocks.candidates(self.gray, self.region)))

    def test_overlapping_baselines_need_two_balloon_interiors(self):
        gray = np.full((100, 160), 255, np.uint8)
        mask = np.zeros_like(gray)
        cv2.ellipse(mask, (48, 54), (47, 43), 0, 0, 360, 255, -1)
        cv2.circle(mask, (118, 42), 36, 255, -1)
        paragraph(gray, 24, 40, 2)
        paragraph(gray, 95, 37, 1)
        region = ocr.Region((0, 0, 160, 100), mask)
        pair = dialogue_blocks.lobe_pair(gray, region)
        self.assertIsNotNone(pair)
        self.assertEqual(sum(m.sum() for _, m in pair), (gray < 155).sum())
        with patch.object(baberu, "read", side_effect=["COME BACK", "COME BACK", "YES!", "YES!", "YES!"]):
            result = page._separate_dialogue(gray, region, Path("."), True)
            self.assertEqual([text for _, text in result], ["YES!", "COME BACK"])
        with patch.object(baberu, "read", side_effect=["COME BACK", "COME BACK", "YES!", "NO!"]):
            self.assertIsNone(page._separate_dialogue(gray, region, Path("."), True))
        mask[:] = 255
        self.assertIsNone(dialogue_blocks.lobe_pair(gray, region))

    def setUp(self):
        self.gray = np.full((180, 190), 255, np.uint8)
        self.region = ocr.Region((0, 0, 190, 180), np.full_like(self.gray, 255))

    def test_confirmed_labels_must_explain_the_entire_strip(self):
        labels = [SimpleNamespace(box=(x, 30, 50, 20), angle=0, glyph_height=10) for x in (10, 125)]
        for label in labels:
            paragraph(self.gray, label.box[0], 35, 1)
        strip = detector.rectangle((7, 33, 174, 14))
        self.assertTrue(page._separate_labels(strip, self.gray, labels))
        self.assertFalse(page._separate_labels(strip, self.gray, labels[:1]))
        self.gray[35:42, 87:89] = 0
        self.assertFalse(page._separate_labels(strip, self.gray, labels))

    def test_screen_dots_are_not_trailing_punctuation(self):
        yy, xx = np.indices(self.gray.shape)
        self.gray[(xx % 6 < 2) & (yy % 6 < 2)] = 70
        self.gray[72:74, 90:92] = 0
        self.gray[72:74, 99:101] = 0
        _, labels, stats, _ = cv2.connectedComponentsWithStats((self.gray < 115).astype(np.uint8))
        dots = free_rows._screen_dots(self.gray, labels, stats, (30, 60, 110, 80), 20)
        self.assertIn(labels[72, 84], dots)
        self.assertNotIn(labels[72, 90], dots)
        self.assertNotIn(labels[72, 99], dots)

    def test_fullwidth_reading_and_confirmed_word_boundary(self):
        crop = SimpleNamespace(ocr_image=np.zeros((30, 80)), display_ink=None, expected_letters=None)
        with (patch.object(free_rows.ImageOps, "expand", return_value=crop.ocr_image),
              patch.object(baberu, "read", side_effect=["ＴＵＲＮＢＡＣＫ", "TURN BACK", "TURN BACK"])):
            self.assertEqual(free_rows.read(crop, Path(".")), "TURN BACK")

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

    def test_short_diagonal_reply_needs_matching_punctuation_in_three_views(self):
        paragraph(self.gray, 99, 32)
        paragraph(self.gray, 21, 86, 1)
        for third in ("TRY!", "TRY?", "DRY!"):
            with patch.object(baberu, "read", side_effect=["TRY!", "TRY!", third, "AGAIN", "AGAIN"]):
                result = page._separate_dialogue(self.gray, self.region, Path("."), True)
            if third == "TRY!":
                self.assertEqual([text for _, text in result], ["AGAIN", "TRY!"])
            else:
                self.assertIsNone(result)

    def test_single_stem_needs_both_bars_and_clear_interior(self):
        gray = np.full((90, 90), 255, np.uint8)
        region = ocr.Region((0, 0, 90, 90), np.full_like(gray, 255))
        gray[38:52, 44:46] = 0
        gray[38:40, 41:49] = 0
        self.assertIsNone(bubble_lettering.single_candidate(gray, region))
        gray[50:52, 41:49] = 0
        found = bubble_lettering.single_candidate(gray, region)
        self.assertIsNotNone(found)
        for readings in (["I"]*3, ["I", "I", "!"], ["1"]*3):
            with patch.object(baberu, "read", side_effect=readings):
                self.assertEqual(bubble_lettering.read_single(found, gray, Path(".")),
                                 "I" if readings == ["I"]*3 else None)
        gray[55:58, 44:46] = 0
        self.assertIsNone(bubble_lettering.single_candidate(gray, region))

    def test_short_word_on_same_row_is_not_a_reply(self):
        paragraph(self.gray, 99, 32)
        paragraph(self.gray, 21, 66, 1)
        self.assertFalse(list(dialogue_blocks.candidates(self.gray, self.region)))

    def test_sparse_replies_need_a_wide_break_inside_a_contour(self):
        for x, y in ((90, 30), (40, 105)):
            paragraph(self.gray, x, y, 1)
            self.gray[y:y+10, x+30:x+50] = 255
            self.gray[y:y+10, x+3:x+6] = 0
        [(_, pair)] = dialogue_blocks.candidates(self.gray, self.region)
        self.assertEqual(len(pair), 2)
        rectangle = detector.rectangle(self.region.box)
        self.assertFalse(list(dialogue_blocks.candidates(self.gray, rectangle)))

    def test_fused_row_is_kept_and_an_unassigned_word_blocks_partial_masks(self):
        paragraph(self.gray, 40, 25, 2)
        paragraph(self.gray, 60, 110, 3)
        self.gray[127:137, 60:112] = 255
        self.gray[127:137, 60:63] = 0
        self.gray[127:130, 60:112] = 0
        paragraph(self.gray, 116, 127, 1)
        [(_, parts)] = dialogue_blocks.candidates(self.gray, self.region)
        self.assertEqual(sum(mask.sum() for _, mask in parts), (self.gray < 155).sum())
        self.gray[161:171, 75:80] = 0
        self.assertFalse(list(dialogue_blocks.candidates(self.gray, self.region)))

    def test_screen_connected_to_tall_art_uses_the_inner_balloon(self):
        mask = self.region.mask.copy()
        mask[:70, :65] = 0
        parent = ocr.Region(self.region.box, mask)
        child = ocr.Region((75, 0, 100, 145), mask[:145, 75:175].copy())
        paragraph(self.gray, 94, 31)
        self.assertEqual(list(ocr._nested_balloons(self.gray, [parent], [child])), [parent])
        self.gray[90:150, 43:47] = 0
        self.assertEqual(list(ocr._nested_balloons(self.gray, [parent], [child])), [child])

    def test_offset_paragraphs_preserve_top_to_bottom_order(self):
        paragraph(self.gray, 22, 16)
        paragraph(self.gray, 59, 100)
        with patch.object(baberu, "read", side_effect=["FIRST", "FIRST", "LAST", "LAST"]):
            result = page._separate_dialogue(self.gray, self.region, Path("."), True)
            self.assertEqual([text for _, text in result], ["FIRST", "LAST"])
            self.assertLessEqual(result[0][0][1]+result[0][0][3], result[1][0][1])

    def test_staggered_rows_can_share_a_baseline_band_without_sharing_ink(self):
        paragraph(self.gray, 80, 20, 3)
        paragraph(self.gray, 19, 63, 3)
        pair = dialogue_blocks.staggered_pair(self.gray, self.region)
        self.assertIsNotNone(pair)
        self.assertEqual(sum(mask.sum() for _, mask in pair), (self.gray < 155).sum())
        with patch.object(baberu, "read", side_effect=["FIRST", "FIRST", "SECOND", "SECOND"]):
            result = page._separate_dialogue(self.gray, self.region, Path("."), True)
        self.assertEqual([text for _, text in result], ["FIRST", "SECOND"])
        self.gray[140:152, 47:51] = 0
        self.assertIsNone(dialogue_blocks.staggered_pair(self.gray, self.region))

    def test_staggered_rows_reject_shared_punctuation(self):
        paragraph(self.gray, 71, 20, 3)
        paragraph(self.gray, 19, 63, 3)
        self.assertIsNotNone(dialogue_blocks.staggered_pair(self.gray, self.region))
        self.gray[61:63, 68] = 0
        self.assertIsNone(dialogue_blocks.staggered_pair(self.gray, self.region))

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

    def test_narrow_stem_after_word_space_is_not_lost(self):
        paragraph(self.gray, 30, 42, 1)
        paragraph(self.gray, 87, 42, 1)
        self.gray[42:52, 84] = 0
        [candidate] = free_rows.detect(self.gray)
        self.assertTrue(np.all(np.asarray(candidate.ocr_image)[4:14, 58] == 0))

    def test_crop_with_one_missing_letter_at_page_edge(self):
        paragraph(self.gray, 3, 42, 1)
        self.assertTrue(free_rows.adjacent_lettering(self.gray, (11, 40, 45, 14), 10))
        self.gray[42:52, :11] = 255
        self.assertFalse(free_rows.adjacent_lettering(self.gray, (11, 40, 45, 14), 10))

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
