"""Fit dialogue in the true body of an asymmetric balloon."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

from manga_translator import ocr, page


ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class OffCenterDialogueTests(TestCase):
    def test_confirmed_tall_balloon_uses_source_rows_instead_of_tail_center(self):
        # The detector retains the tall tail, but its center is not a valid
        # place for German. The original five lines all sit in the upper body.
        width, height = 79, 324
        mask = np.zeros((height, width), np.uint8)
        cv2.rectangle(mask, (2, 4), (76, 134), 255, cv2.FILLED)
        cv2.rectangle(mask, (38, 132), (41, 322), 255, cv2.FILLED)
        gray = np.where(mask > 0, 255, 170).astype(np.uint8)
        words = [(11,18,59,18), (7,41,68,18), (11,64,59,18), (14,87,53,18), (20,110,42,18)]
        for x, y, w, h in words:
            gray[y+2:y+h-2, x+2:x+w-2:4] = 24
        image = Image.fromarray(gray).convert("RGB")
        region = ocr.Region((0, 0, width, height), mask)
        source = "THE ONLY ONE WE CAN TRULY RELY ON!"
        reading = dict(language="en", text=source, confidence=95, words=words, vertical=False)
        proposal = dict(status="offen", box=region.box, original=source, reading=reading)
        german = "Du bist der Einzige, auf den man sich verlassen kann!!"
        with patch.object(ocr, "detect", return_value=[region]):
            default, [record], _ = page.typeset(image, {"regions": [proposal]}, [german],
                                                 True, ASSETS / "fonts")
            self.assertEqual(record["status"], "text_passt_nicht")
            self.assertEqual(default.tobytes(), image.tobytes())
            proposal["text_confirmed"] = True
            with patch.object(page.render, "_draw_lines", wraps=page.render._draw_lines) as draw:
                output, [record], _ = page.typeset(image, {"regions": [proposal]}, [german],
                                                    True, ASSETS / "fonts")
            self.assertGreaterEqual(min(font.size for runs, _, _ in draw.call_args.args[1] for _, _, font in runs),
                                    11)
        self.assertEqual(record["status"], "übersetzt")
        self.assertEqual(record["german"], german)
        self.assertTrue(record["tight_typesetting"])
        self.assertNotEqual(output.tobytes(), image.tobytes())
        changed = np.any(np.asarray(output) != np.asarray(image), axis=2)
        self.assertFalse(changed[136:].any())
        self.assertFalse(changed[mask == 0].any())
