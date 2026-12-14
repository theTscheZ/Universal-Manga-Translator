"""Koharu mapping, SFX and real local preview inference."""

import importlib.util
import shutil
import tempfile
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

import numpy as np

from manga_translator import koharu, ocr_preview
from tests.test_detection import ASSETS, sample


class KoharuTests(TestCase):
    def test_letterbox_mapping_and_effects_are_opt_in(self):
        dets = np.array([[.25, .30, .20, .10], [.25, .70, .20, .10],
                         [.85, .30, .20, .10], [.25, .5, .15, .09]], np.float32)
        labels = np.array([[3, -8, -8, -8, 8], [-8, 3, -8, -8, 8],
                           [-8, 3, -8, -8, 8], [-1.4, -8, -8, -8, 8]], np.float32)
        masks = np.full((4, 8, 8), -1, np.float32)
        trace = []
        args = (dets, labels, masks, (1000, 500), 1.92, [], trace)
        regions = koharu._decode(*args)
        self.assertEqual(len(regions), 1)
        self.assertEqual(regions[0].box, (136, 236, 228, 128))
        self.assertTrue(any("Soundeffekt bleibt" in item["reason"] for item in trace))
        self.assertTrue(any("Modellschwelle" in item["reason"] for item in trace))
        extras = koharu._decode(*args, translate_sfx=True)
        self.assertEqual(len(extras), 2)
        self.assertTrue(extras[1].known_sound_effect)

    def test_sfx_line_does_not_veto_a_larger_dialogue_group(self):
        effect = (20, 20, 40, 15)
        self.assertTrue(koharu._mostly_effect(effect, [effect]))
        self.assertFalse(koharu._mostly_effect((19, 19, 42, 60), [effect]))

    @skipUnless(koharu.model_path(ASSETS).is_file() and importlib.util.find_spec("onnxruntime")
                and shutil.which("tesseract"), "Optionales Koharu-Modell fehlt")
    def test_real_model_recovers_open_dialogue_through_preview(self):
        # The independent flat-paper detector now finds this caption too.
        # Isolate the actual Koharu fallback so that the test still proves
        # it can recover the dialogue without that earlier proposal.
        with (tempfile.TemporaryDirectory() as temp,
              patch("manga_translator.outlined_text._isolated_text", return_value=[])):
            path = Path(temp) / "comic.png"
            sample().save(path)
            _, _, base = ocr_preview.analyze(path, 1, "en", ASSETS)
            _, _, result = ocr_preview.analyze(path, 1, "en", ASSETS, koharu_detector=True)
        self.assertNotIn("gate", str(base["regions"]).casefold())
        self.assertTrue(any("gate" in r.get("original", "").casefold()
                            and r.get("detector") == "koharu" and r["status"] == "offen"
                            for r in result["regions"]), result["regions"])
        self.assertTrue(any(r["accepted"] for r in result["comic_detector_trace"]))
        self.assertIn(result.get("koharu_backend"), {"cuda", "cpu"})
