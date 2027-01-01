"""Regression cases for automatic recovery in densely lettered chapters."""
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from manga_translator import context, page, plain_dialogue as pd, render


class ChapterLayoutTests(TestCase):
    def test_isolated_diagonal_call_requires_real_ink_slope(self):
        image = np.full((100, 64), 255, np.uint8)
        row = dict(status="offen", box=[0, 0, 64, 100], reading={"words": [[8, 24, 48, 36]]},
                   original="CRACK!", text_confirmed=True)
        for x in range(8, 56, 6):
            image[32:48, x:x+3] = 0
        page._protect_slanted_calls(image, [row])
        self.assertEqual(row["status"], "offen")
        image.fill(255)
        for x in range(8, 56, 6):
            image[51-x//2:60-x//2, x:x+3] = 0
        page._protect_slanted_calls(image, [row])
        self.assertEqual(row["status"], "ocr_unsicher")
        self.assertNotIn("text_confirmed", row)

    def test_interrupted_word_needs_matching_nearby_continuation(self):
        left = dict(text="Br-...", box=[100, 10, 40, 50])
        right = dict(text="Broken glass?", box=[32, 12, 50, 60])
        self.assertEqual(context._interrupted_prefix(left, right, "Kaputtes Glas?"), "Ka-...")
        self.assertIsNone(context._interrupted_prefix(left, dict(right, text="Why?"), "Warum?"))
        self.assertIsNone(context._interrupted_prefix(left, dict(right, box=[0, 250, 50, 60]), "Freunde?"))

    def test_keep_syllable_lettering_when_only_case_changed(self):
        self.assertTrue(page.unchanged_translation("KA-RA-TE-!!!", "Ka-ra-te-!!!"))
        self.assertFalse(page.unchanged_translation("KA-RA-TE-!!!", "Ka-ra-te?"))

    def test_initial_needs_both_gap_and_line_consensus(self):
        block = SimpleNamespace(mask=SimpleNamespace(height=10), patch=np.zeros((32, 104), np.uint8),
                                lines=[(0, 0, 90, 12), (0, 16, 104, 30)])
        witness = ["Go to the", "station today"]
        row = dict(original="Go to the tation today", reading={"words": [[1, 16, 53, 12]]})
        self.assertFalse(pd._missing_initial(block, witness, row, None))
        row["reading"]["words"][0][0] = 10
        with patch.object(pd.baberu, "read", return_value="Station today"):
            self.assertTrue(pd._missing_initial(block, witness, row, None))
        self.assertEqual(row["original"], "Go to the Station today")
        self.assertNotIn("reading", row)

    def test_embedded_caption_never_displaces_known_dialogue(self):
        box = (0, 0, 180, 90)
        candidate = SimpleNamespace(box=(5, 6, 90, 55), display_ink=None, glyph_height=14)
        rejected = dict(box=box, original="ッ", status="ocr_unsicher")
        neighbor = dict(box=[25, 30, 75, 50], status="offen")
        with patch.object(page.free_rows, "read", return_value="Can we go now?"):
            page._embedded_rows([rejected, neighbor], {box: [candidate]}, None, False)
            self.assertEqual(rejected["status"], "ocr_unsicher")
            page._embedded_rows([rejected], {box: [candidate]}, None, False)
            self.assertEqual(rejected["box"], list(candidate.box))

    def test_tall_yell_and_narrow_text_respect_mask(self):
        fonts = Path(__file__).resolve().parents[1] / ".assets" / "fonts"
        paths = (fonts / "ComicNeue-Regular.ttf", fonts / "ComicNeue-Bold.ttf")
        if not paths[0].exists():
            self.skipTest("Project fonts required")
        reading = SimpleNamespace(words=[(14, 6+i*15, 16, 13) for i in range(9)], text="Heeeeeeee")
        safe = np.full((145, 44), 255, np.uint8)
        safe[:, :6] = 0
        lines = render._stacked_vowel(reading, [("Hallo", True)], safe, paths)
        self.assertEqual(len(lines), 9)
        mask = render._narrow_glyphs([("Unwetter", False)], safe, paths, 12)
        self.assertIsNotNone(mask)
        self.assertFalse(mask[:, :6].any())
        safe[:] = 0
        self.assertIsNone(render._stacked_vowel(reading, [("Hallo", True)], safe, paths))
        self.assertIsNone(render._narrow_glyphs([("Unwetter", False)], safe, paths, 12))
