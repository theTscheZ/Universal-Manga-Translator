"""Speech split between an interjection and a line, and joined balloon interiors."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

from manga_translator import context, ocr, plain_dialogue, render


class BalloonTests(TestCase):
    @staticmethod
    def compact_bubble():
        image = np.full((90, 80, 3), 255, np.uint8)
        image[:, 4:6] = image[:, 74:76] = 0
        for top in (10, 30, 50, 70):
            for x in range(10, 72, 8):
                image[top:top+10, x:x+4] = 0
        # A gray bridge joins a glyph to the vertical contour.
        image[53:55, 6:10] = 145
        return image

    def test_compact_mask_keeps_wall_and_erases_bridge(self):
        image = self.compact_bubble()
        block = plain_dialogue.rim_paragraph(image)
        self.assertEqual(len(block.lines), 4)
        self.assertFalse(block.mask.erase[:, :6].any())
        self.assertFalse(block.mask.erase[:, 74:].any())
        self.assertTrue(block.mask.erase[53:55, 6:14].all())
        self.assertFalse(block.mask.safe[:, :6].any())
        image[:, 35:39] = 0
        self.assertIsNone(plain_dialogue.rim_paragraph(image))

    def test_missing_continuation_needs_both_engines_and_unoccupied_line_start(self):
        image = self.compact_bubble()
        source = "THE NEW LIGHT- IS TOO BRIGHT."
        row = dict(status="offen", original=source, text_confirmed=True,
                   reading={"words": [[46, 50, 16, 10]]})
        witness = ["THE NEW", "LIGHT-", "HOUSE IS", "TOO BRIGHT."]
        with patch.object(plain_dialogue, "_witness", return_value=witness), patch.object(
                plain_dialogue.baberu, "read") as read:
            occupied = dict(row, reading={"words": [[10, 50, 55, 10]]})
            plain_dialogue._review_rim(image, occupied, Path("."), None)
            read.assert_not_called()
            rejected = dict(row)
            read.side_effect = ["BULB IS", "THE NEW", "LIGHT-"]
            plain_dialogue._review_rim(image, rejected, Path("."), None)
            self.assertEqual(rejected["status"], "ocr_unsicher")
            read.side_effect = ["HOUSE IS", "THE NEW", "LIGHT-"]
            plain_dialogue._review_rim(image, row, Path("."), None)
        self.assertEqual(row["original"], "THE NEW LIGHTHOUSE IS TOO BRIGHT.")
        self.assertEqual(row["glyph_mask"], "rim_paragraph")
        self.assertNotIn("reading", row)

    def test_verified_paragraph_requires_complete_matching_words(self):
        row = dict(original="Can we see the stars tonight?")
        with patch.object(plain_dialogue, "_witness") as witness:
            witness.return_value = ["Can we", "see", "stars", "tonight?"]
            plain_dialogue._review_rim(self.compact_bubble(), row, Path("."), None)
            self.assertNotIn("rim_verified", row)
            witness.return_value[1] = "see the"
            plain_dialogue._review_rim(self.compact_bubble(), row, Path("."), None)
            self.assertTrue(row["rim_verified"])

    def test_incomplete_cached_positions_do_not_allow_partial_replacement(self):
        image = self.compact_bubble()
        words = [[10, top, 60, 10] for top in (10, 30, 50, 70)]
        row = dict(box=[0, 0, 80, 90], text_confirmed=True, reading=dict(language="en", words=words))
        self.assertFalse(plain_dialogue.incomplete_positions(image, row))
        words[2] = [50, 50, 20, 10]
        self.assertTrue(plain_dialogue.incomplete_positions(image, row))
        row["corrected"] = True
        self.assertFalse(plain_dialogue.incomplete_positions(image, row))

    def test_short_prefix_needs_shared_paper_and_independent_reading(self):
        image = np.full((112, 200, 3), 255, np.uint8)
        for left, top, count in [(80, 22, 4), (30, 65, 14)]:
            for x in range(left, left+count*10, 10):
                image[top:top+22, x:x+6] = 0
        row = dict(box=[10, 56, 180, 48], status="offen", detector="koharu", text_confirmed=True,
                   original="Come here!", reading={"text": "Come here!"})
        with patch.object(plain_dialogue, "_witness", return_value=["HEY!", "Come here!"]), patch.object(
                plain_dialogue.baberu, "read", return_value="HEY!") as reader:
            def recover():
                plain_dialogue._leading_shout(image, [row], row, Path("."), None)
            image[50:52] = 0
            recover()
            reader.assert_not_called()
            image[50:52] = 255
            reader.return_value = "WHY!"
            recover()
            self.assertEqual(row["original"], "Come here!")
            reader.return_value = "HEY!"
            recover()
            self.assertEqual(row["original"], "HEY! Come here!")
            self.assertNotIn("reading", row)

    def test_colored_area_and_tail_are_excluded_from_both_lobes(self):
        source = np.full((180, 220, 3), (255, 215, 187), np.uint8)
        for y in (50, 130):
            cv2.ellipse(source, (144, y), (70, 46), 0, 0, 360, (255,255,255), -1)
        source[48:52, :90] = 255
        words = [(114, 28, 62, 18), (101, 53, 86, 18), (90, 120, 110, 18)]
        for x,y,w,h in words:
            source[y:y+h, x:x+w:4] = 0
        reading = Mock(vertical=False, words=words)
        mask, boxes = render._paper_layout(source, np.full(source.shape[:2], 255, np.uint8), reading)
        self.assertFalse(mask[:, :60].any())
        self.assertEqual(len(boxes), 2)
        self.assertTrue(70 < boxes[0][3] < 120)
        self.assertEqual(boxes[0][3], boxes[1][1])

    def test_bergamot_repetition_only_removed_when_confirmed(self):
        engine = Mock()
        engine.translate.return_value = ["Oh ja"]
        self.assertEqual(context._short_dialogue(engine, "Oh yes!", "Oh **ja! Ja!**", False), "Oh **ja!**")
        self.assertEqual(context._short_dialogue(engine, "Oh yes! Yes!", "Oh ja! Ja!", False), "Oh ja! Ja!")
        engine.translate.return_value = ["Los"]
        self.assertEqual(context._short_dialogue(engine, "Run!", "Lauf! Los!", False), "Lauf! Los!")

    def test_article_stammer_uses_translated_initial(self):
        engine = Mock()
        engine.translate.return_value = ["Ein Geist!"]
        self.assertEqual(context._short_dialogue(engine, "A... A ghost!", "A... Ein Geist!", True),
                         "E... Ein Geist!")

    def test_local_echo_does_not_duplicate_a_single_interjection(self):
        engine = Mock()
        for source in ("Ah! Ah, stay!", "Ah! Ah! Stay!"):
            self.assertEqual(context._short_dialogue(engine, source, "Ah! Ah! Bleib!", False),
                             "Ah! Ah! Bleib!")
        self.assertEqual(context._short_dialogue(engine, "AH! STAY!", "Ah! Ah! Bleib!", False), "Ah! Bleib!")
        engine.translate.assert_not_called()

    def test_vowel_loop_retries_only_runaway_copies(self):
        engine = Mock()
        engine.translate.return_value = ["Los"]
        self.assertEqual(context._short_dialogue(engine, "Goooooo!", "G"+"o"*28+"!", False), "Los!")
        engine.translate.assert_called_once_with("en", ["Go"])
        self.assertEqual(context._short_dialogue(engine, "Goooooo!", "Looooos!", False), "Looooos!")
