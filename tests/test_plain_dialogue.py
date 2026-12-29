"""Word agreement and protected margins for monochrome paragraphs."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from manga_translator import plain_dialogue as pd


class PlainDialogueTests(TestCase):
    def setUp(self):
        image = Image.new("RGB", (192, 154), "white")
        draw = ImageDraw.Draw(image)
        draw.polygon([(0, 136), (20, 153), (0, 153)], fill=(32, 48, 96))
        for y in range(10, 140, 27):
            for x in range(30, 165, 12):
                draw.rectangle((x, y+5, x+4, y+16), fill="black")
            draw.line((31, y, 31, y+21), fill="black", width=2)
        self.rgb = np.array(image)
        self.row = dict(status="ocr_unsicher", detector="koharu", baberu_recheck_status="kein_konsens",
                        box=[0, 0, 192, 154], original="Shall we leave befcre the first train at dawn today?")

    def test_descenders_and_colored_corner(self):
        found = pd.detect(self.rgb)
        self.assertEqual(len(found.lines), 5)
        self.assertTrue(found.mask.erase[found.mask.letters].all())
        art = self.rgb[:, :, 0] != self.rgb[:, :, 2]
        self.assertFalse(found.mask.erase[art].any())
        self.assertFalse(found.mask.safe[art].any())

    def test_crossing_stroke_is_not_a_text_line(self):
        self.rgb[:, 80:82] = 0
        self.assertIsNone(pd.detect(self.rgb))

    def test_votes_never_invent_unseen_words_or_numbers(self):
        self.assertEqual(pd._vote("Old hlgh road.", "OId high road.", "Old high road."), "Old high road.")
        self.assertIsNone(pd._vote("Old hlgh road.", "Old hlgh road.", "Old high road."))
        self.assertIsNone(pd._vote("Road 4", "Road 5", "Road 4"))
        self.assertIsNone(pd._vote("One word", "One", "One more word"))

    def test_two_views_per_disputed_line_only(self):
        lines = ["Shall we", "leave before", "the first", "train at", "dawn today?"]
        with patch.object(pd, "_witness", return_value=lines), patch.object(
                pd.baberu, "read", side_effect=[lines[0], "leave befcre", *lines[1:]]) as reader:
            pd.review(self.rgb, [self.row], Path("."), "tesseract")
        self.assertEqual(reader.call_count, 6)
        self.assertEqual(self.row["original"], " ".join(lines))
        self.assertEqual(self.row["glyph_mask"], "plain_paragraph")

    def test_incomplete_check_or_sound_effect_stays_untouched(self):
        effect = dict(self.row, sound_effect=True)
        with patch.object(pd, "_witness", return_value=["one line"]) as check:
            pd.review(self.rgb, [self.row, effect], Path("."), "tesseract")
        self.assertEqual(check.call_count, 1)
        self.assertEqual(self.row["status"], "ocr_unsicher")
        self.assertNotIn("glyph_mask", effect)

    def test_existing_dialogue_blocks_a_second_replacement(self):
        other = dict(box=[25, 16, 110, 30], status="offen")
        with patch.object(pd, "_witness") as check:
            pd.review(self.rgb, [self.row, other], Path("."), "tesseract")
        check.assert_not_called()
        self.assertEqual(self.row["status"], "ocr_unsicher")
