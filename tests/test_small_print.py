"""Single-line notes need intact paper and consistent punctuation in context."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image

from manga_translator import page, small_print


def strip(count=7):
    rgb = np.full((26, count*36+6, 3), 255, np.uint8)
    for i in range(count):
        for x in range(8+i*36, 34+i*36, 7):
            rgb[6:19, x:x+3] = 0
    return rgb


def candidate(rgb):
    return small_print.detect(rgb, (0, 0, rgb.shape[1], rgb.shape[0]))


class SmallPrintTests(TestCase):
    def test_all_window_lengths_include_every_word(self):
        for count in range(7, 19):
            rgb = strip(count)
            found = candidate(rgb)
            words = [chr(65+i)*3 for i in range(count)]
            # Encode the index in the first dark pixel of each word.
            for i, (start, _) in enumerate(found.words):
                found.image[6, start] = i+1

            def read(image, assets):
                first = np.asarray(image)[:, :, 0]
                ids = first[(first > 0) & (first < 255)]
                return " ".join(words[i-1] for i in ids)

            with patch.object(small_print.baberu, "read", read):
                self.assertEqual(small_print.read(found, None), " ".join(words))

    def test_numbers_and_overlap(self):
        found = candidate(strip())
        for mid, number, valid in (("red", "20~45.", True), ("red", "20-45.", False),
                                   ("red", "20~46.", False), ("blue", "20~45.", False)):
            texts = ["We sell red apples", f"{mid} apples for", "for around 20~45.", number]
            with patch.object(small_print.baberu, "read", side_effect=[t for t in texts for _ in range(2)]):
                self.assertEqual(bool(small_print.read(found, None)), valid)

    def test_reject_strokes_and_color(self):
        rgb = strip()
        rgb[1, 25:45] = 210
        self.assertIsNone(candidate(rgb))
        rgb = strip()
        rgb[:, :, 2] = 200
        self.assertIsNone(candidate(rgb))
        rgb = strip()
        rgb[12] = 0
        self.assertIsNone(candidate(rgb))

    def test_disagreeing_translation_preserves_paper_even_with_force(self):
        rgb = strip()
        proposal = dict(status="offen", box=candidate(rgb).box, glyph_mask="small_print",
                        text_confirmed=True, original="The price is between 12 and 15.")
        out, records, _ = page.typeset(Image.fromarray(rgb), {"regions": [proposal]},
                                       ["Es kostet 12 bis 16."], False, Path("."),
                                       force_text_at_edge=True)
        self.assertEqual(records[0]["status"], "zahlen_abweichend")
        np.testing.assert_array_equal(np.asarray(out), rgb)

    def test_complete_paragraph_or_no_change(self):
        image = np.vstack([strip(15)] * 3)
        parent = dict(box=[0, 0, image.shape[1], image.shape[0]], status="ocr_unsicher",
                      baberu_recheck_status="kein_konsens", original="unclear")
        for last in (None, "final line"):
            record = parent.copy()
            with patch.object(small_print, "read", side_effect=["first line", "next line", last]):
                small_print.recover(image, [record], None)
            if last:
                self.assertEqual(record["original"], "first line next line final line")
            else:
                self.assertEqual(record, parent)
        image[25, :] = 0
        self.assertIsNone(small_print.paragraph(image, parent["box"]))

    def test_terminal_apostrophe_is_visible_above_baseline(self):
        rgb = strip()
        rgb[6:10, 34:36] = 0
        found = candidate(rgb)
        self.assertTrue(small_print._terminal_quote(found, 0))
        self.assertFalse(small_print._terminal_quote(found, 1))
