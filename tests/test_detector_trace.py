"""Comic-detector raw diagnostics explain decisions without changing OCR input."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from manga_translator import detector, page


class DetectorTraceTests(TestCase):
    def test_detector_reports_distinct_rejections_and_preserves_output(self):
        gray = np.full((1024, 1024), 255, dtype=np.uint8)
        gray[150:320, 420:590] = 135
        gray[420:590, 420:505] = 183
        net = Mock()
        net.forward.return_value = np.array([[
            [200, 200, 90, 50, .90, 1],
            [202, 202, 90, 50, .85, 1],
            [630, 230, 35, 40, .20, 1],
            [730, 235, 35, 40, .09, 1],
            [505, 230, 40, 35, .91, 1],
            [505, 500, 60, 36, .92, 1],
            [800, 200, 6, 6, .93, 1],
            [200, 500, 70, 40, .94, 1],
        ]], dtype=np.float32)
        existing = [detector.rectangle((130, 430, 140, 140))]
        trace = []
        with patch.object(detector, "_load", return_value=net):
            original = detector.proposals(gray, existing, Path("."))
            diagnostic = detector.proposals(gray, existing, Path("."), diagnostics=trace)
        self.assertEqual([r.box for r in diagnostic], [r.box for r in original])
        self.assertEqual(len(diagnostic), 1)
        self.assertEqual(len(trace), 7)
        reasons = {entry["reason"] for entry in trace}
        for fragment in ("Modellschwelle", "unterdrückt", "heller Hintergrund",
                         "ungleichmäßig", "zu klein", "abgedeckt", "weitergegeben"):
            self.assertTrue(any(fragment in reason for reason in reasons), reasons)
        accepted, = (entry for entry in trace if entry["accepted"])
        self.assertEqual(accepted["box"], [155, 175, 90, 50])

    def test_page_only_exposes_trace_for_preview(self):
        image = Image.new("RGB", (80, 80), "white")
        def collect(_gray, _regions, _assets, *, diagnostics=None):
            if diagnostics is not None:
                diagnostics.append({"reason": "test"})
            return []
        with patch.object(detector, "proposals", side_effect=collect):
            preview = page.recognize(image, "en", True, "", Path("."), False,
                                     comic_detector=True, diagnostics=True)
            regular = page.recognize(image, "en", True, "", Path("."), False, comic_detector=True)
        self.assertEqual(preview["comic_detector_trace"], [{"reason": "test"}])
        self.assertNotIn("comic_detector_trace", regular)
        disabled = page.recognize(image, "en", True, "", Path("."), False, diagnostics=True)
        self.assertIsNone(disabled["comic_detector_trace"])
