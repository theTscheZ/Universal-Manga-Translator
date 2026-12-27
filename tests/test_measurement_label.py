"""Regression cases for a clipped measurement row on white paper."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from manga_translator import measurement_label as labels


class MeasurementTests(TestCase):
    def setUp(self):
        image = np.full((60, 350, 3), 255, np.uint8)
        for start in range(7, 330, 55):
            for left in range(start, start+45, 6):
                image[5:23, left:left+4] = 0
        for start in (7, 33, 59, 85):
            image[28:40, start:start+6] = 0
            image[28:40, start+9:start+15] = 0
        self.rgb = image
        self.box = (0, 0, 350, 35)
        self.label = labels.detect(image, self.box, extend=True)
        self.assertIsNotNone(self.label)

    def test_requires_cut_and_safe_paper(self):
        self.assertIsNotNone(labels.detect(self.rgb, self.label.box))
        self.assertIsNone(labels.detect(self.rgb, self.label.box, extend=True))
        self.rgb[28:40, 100:350] = 0
        self.assertIsNone(labels.detect(self.rgb, self.box, extend=True))

    def test_numbers_must_match_context_and_count(self):
        for first, pair, ok in [("14", "14kg", True), ("14", "19 kg", False), ("1", "1 kg", False)]:
            responses = [first, "kg", "15", "km", pair, "15 km"]
            with patch.object(labels.baberu, "read", side_effect=[s for s in responses for _ in range(2)]):
                result = labels._read_line(self.label.values, None, True)
                self.assertEqual(bool(result), ok)

    def test_changed_units_leave_every_pixel_intact(self):
        before = self.rgb.copy()
        status, _, _ = labels.replace(self.rgb, self.label, "Angabe 14 m", "14 kg", None)
        self.assertEqual(status, "bildbereich_unsicher")
        np.testing.assert_array_equal(before, self.rgb)

    def test_conflict_or_overlap_blocks_release(self):
        for number, overlap in (("19", False), ("", True)):
            parent = dict(status="ocr_unsicher", box=self.box, original=number,
                          baberu_recheck_status="kein_konsens")
            records = [parent]
            if overlap:
                records.append(dict(box=(10, 38, 40, 10)))
            with patch.object(labels, "read", return_value=("Some text", "14 kg")):
                labels.recover(self.rgb, records, None)
            self.assertEqual(parent["status"], "ocr_unsicher")
