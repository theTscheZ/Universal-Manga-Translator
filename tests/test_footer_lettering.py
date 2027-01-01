"""Condensed footer text must be localized from visible letter shapes only."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from manga_translator import footer_lettering


class FooterLetteringTests(TestCase):
    def fixture(self):
        image = np.full((28, 320, 3), (176, 21, 20), dtype=np.uint8)
        for word in range(7):
            for glyph in range(8):
                x = 5 + word*45 + glyph*5
                image[6:23, x:x+3] = 255
        return image

    def test_clipped_word_is_remeasured_before_voting(self):
        image = self.fixture()
        found = footer_lettering.candidate_from_box(image, (0, 0, 307, 28))
        self.assertTrue(found.expanded)
        self.assertEqual(found.words[-1], (275, 313))
        self.assertIsNone(footer_lettering.candidate_from_box(image[:, :307], (0, 0, 307, 28)))

    def test_strong_geometry_and_chromatic_background_required(self):
        image = self.fixture()
        box = (0, 0, 320, 28)
        candidate = footer_lettering.candidate_from_box(image, box)
        self.assertIsNotNone(candidate)
        self.assertEqual(len(candidate.words), 7)
        image[~candidate.ink] = 15
        self.assertIsNone(footer_lettering.candidate_from_box(image, box))

    def test_overlapping_image_reads_must_cover_every_word(self):
        candidate = footer_lettering.candidate_from_box(self.fixture(), (0, 0, 320, 28))
        reads = ["There is a"] * 2 + ["a ship coming"] * 2 + ["coming toward us!"] * 2
        with patch.object(footer_lettering.baberu, "read", side_effect=reads):
            result = footer_lettering.read(candidate, Path("."))
        self.assertEqual(result, "There is a ship coming toward us!")

    def test_conflicting_image_reads_do_not_manufacture_text(self):
        candidate = footer_lettering.candidate_from_box(self.fixture(), (0, 0, 320, 28))
        reads = iter(["There is a"] * 2 + ["a ship sailing"] * 2 + ["coming toward us!"] * 2)
        with patch.object(footer_lettering.baberu, "read", side_effect=lambda *args: next(reads, "")):
            result = footer_lettering.read(candidate, Path("."))
        self.assertEqual(result, "")

    def test_independent_context_can_settle_one_conflict(self):
        candidate = footer_lettering.candidate_from_box(self.fixture(), (0, 0, 320, 28))
        reads = ["There is a"] * 2 + ["a ship sailing"] * 2 + ["coming toward us!"] * 2
        # A new crop includes the disputed word in a different context.
        reads += ["ship coming toward"] * 2
        with patch.object(footer_lettering.baberu, "read", side_effect=reads):
            result = footer_lettering.read(candidate, Path("."))
        self.assertEqual(result, "There is a ship coming toward us!")
