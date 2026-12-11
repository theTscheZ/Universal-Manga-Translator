"""Complete narrow lettering at an art contact only after full source consensus."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image

from manga_translator import contact_dialogue, ocr


ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class ContactDialogueTests(TestCase):
    def fixture(self):
        gray = np.full((130, 65), 255, np.uint8)
        mask = np.ones_like(gray, np.uint8) * 255
        words = [(8, 24 + 18*i, 26 if i < 2 else 43, 13) for i in range(5)]
        for i, (x, y, w, h) in enumerate(words):
            gray[y:y+h, x:x+w:3] = 15
            if i < 2:
                gray[y:y+h, x+w:x+w+9] = 12
                mask[y:y+h, x+w:] = 0
        # A long dark art stroke outside the word extension must survive.
        gray[:, 59:63] = 10
        region = ocr.Region((0, 0, 65, 130), mask, extra_outline=True)
        return gray, region, ocr.Reading("en", "OWO WOW OWO!! I GIVE, I GIVE", 0., words, False)

    def test_requires_full_independent_reads_with_the_clean_excerpt(self):
        gray, region, reading = self.fixture()
        found = contact_dialogue.candidate(gray, region, reading, 155)
        self.assertIsNotNone(found)
        image = Image.fromarray(gray).convert("RGB")
        expected = "OWO WOW OWO!! I GIVE, I GIVE"
        with patch.object(contact_dialogue.baberu, "read", side_effect=[expected, expected]) as read:
            self.assertEqual(contact_dialogue.full_read(image, region, found, "OWO!! I GIVE, I GIVE", ASSETS),
                             expected)
            self.assertEqual(read.call_count, 2)
            self.assertNotEqual(read.call_args_list[0].args[0].size, read.call_args_list[1].args[0].size)
        with patch.object(contact_dialogue.baberu, "read", side_effect=[expected, "WO!! I GIVE, I GIVE"]):
            self.assertIsNone(contact_dialogue.full_read(image, region, found, "OWO!! I GIVE, I GIVE", ASSETS))

    def test_only_local_overlap_is_overpainted(self):
        if not (ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf").is_file():
            self.skipTest("Project fonts are not installed.")
        gray, region, reading = self.fixture()
        found = contact_dialogue.candidate(gray, region, reading, 155)
        self.assertIsNotNone(found)
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        original = rgb.copy()
        expected = "AUA! AUA! AUA! ICH GEBE AUF!"
        self.assertEqual(contact_dialogue.replace(rgb, region, found, expected, ASSETS / "fonts", dry_run=True)[0],
                         "übersetzt")
        np.testing.assert_array_equal(rgb, original)
        status, _, method = contact_dialogue.replace(rgb, region, found, expected, ASSETS / "fonts")
        self.assertEqual((status, method), ("übersetzt", "lokal_uebermalt"))
        np.testing.assert_array_equal(rgb[:16], original[:16])
        np.testing.assert_array_equal(rgb[113:], original[113:])
        np.testing.assert_array_equal(rgb[:, 59:], original[:, 59:])
        self.assertFalse(np.array_equal(rgb[:, 34:43], original[:, 34:43]))

    def test_ordinary_or_many_interrupted_rows_do_not_trigger(self):
        gray, region, reading = self.fixture()
        region.extra_outline = False
        self.assertIsNone(contact_dialogue.candidate(gray, region, reading, 155))
        region.extra_outline = True
        x, y, w, h = reading.words[2]
        gray[y:y+h, x+w:x+w+8] = 0
        region.mask[y:y+h, x+w:] = 0
        self.assertIsNone(contact_dialogue.candidate(gray, region, reading, 155))
