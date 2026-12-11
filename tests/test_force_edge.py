"""Opt-in edge replacement only touches adjacent artwork with confirmed geometry."""

from json import dumps
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from manga_translator import chapter, ocr, page
from manga_translator.desktop_service import text_stage_status
from manga_translator.jobs import job_settings


ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class ForceEdgeTests(TestCase):
    def setUp(self):
        pixels = np.full((80, 120, 3), 255, np.uint8)
        mask = np.full((80, 120), 255, np.uint8)
        mask[:, :12] = 0
        # A long stroke runs outside the bubble and crosses the original word.
        pixels[4:76, 11] = 0
        pixels[30:44, 12:15] = 0
        pixels[30:44, 19:21] = 0
        pixels[30:32, 11:21] = 0
        pixels[42:44, 11:21] = 0
        pixels[30:44, 26:29] = 0
        self.image = Image.fromarray(pixels)
        self.region = ocr.Region((0, 0, 120, 80), mask)
        self.proposal = dict(status="offen", original="HI", box=self.region.box,
                             reading=dict(language="en", text="HI", confidence=95,
                                          words=[(11, 30, 18, 14)], vertical=False),
                             text_confirmed=True)

    def typeset(self, *, force=False, dry=False, **proposal):
        analysis = {"regions": [{**self.proposal, **proposal}]}
        with patch.object(ocr, "detect", return_value=[self.region]):
            return page.typeset(self.image, analysis, ["Hallo!"], False, ASSETS / "fonts",
                                force_text_at_edge=force, dry_run=dry)[:2]

    def test_strict_default_preserves_original_but_opt_in_erases_only_adjacent_stroke(self):
        original = np.asarray(self.image)
        strict, rows = self.typeset()
        self.assertEqual(rows[0]["status"], "tinte_am_rand")
        np.testing.assert_array_equal(np.asarray(strict), original)
        forced, rows = self.typeset(force=True)
        self.assertEqual(rows[0]["status"], "übersetzt")
        self.assertEqual(rows[0]["cleanup"], "rand_erzwungen")
        self.assertIn("lokal übermalt", rows[0]["replacement_warning"])
        changed = np.any(np.asarray(forced) != original, axis=2)
        self.assertTrue(changed[35, 11])
        self.assertTrue(changed[35, 14])
        self.assertTrue(np.all(np.asarray(forced)[30:44, 11:29] == 255))
        self.assertFalse(changed[:27, :12].any())
        self.assertFalse(changed[47:, :12].any())

    def test_saved_render_uses_the_switch_and_reports_the_overpaint(self):
        analysis = {"language": "en", "seconds": {}, "regions": [self.proposal]}
        draft = {"translations": ["Hallo!"], "transcript": [], "tight": False, "timing": 0.0}
        settings = job_settings(force_text_at_edge=True)
        with (TemporaryDirectory() as work, patch.object(ocr, "detect", return_value=[self.region])):
            path = Path(work) / "render.png"
            rendered = chapter._typeset_page(lambda: self.image, analysis, draft, 1, "source.png",
                                             settings, path, ASSETS)
            with Image.open(path) as png:
                self.assertEqual(png.getpixel((11, 35)), (255, 255, 255))
            [record] = rendered["regions"]
            self.assertEqual(record["cleanup"], "rand_erzwungen")
            self.assertIn("Zeichnung am Rand lokal übermalt", text_stage_status(self.proposal, record, "Hallo!"))
            queue = Mock()
            queue.pages.return_value = [{"number": 1, "name": "source.png", "result": dumps(rendered)}]
            report = chapter._report(queue, {"id": 1, "token": "test"}, settings, .01)
            self.assertEqual(report["status"], "completed_with_warnings")
            self.assertEqual(report["totals"]["forced_edge"], 1)
            self.assertEqual(report["totals"]["uncertain"], 0)

    def test_confirmation_and_dry_run_are_respected(self):
        for proposal in ({"text_confirmed": False, "contact_dialogue": True},
                         {"position_warning": "unclear positions"}):
            with self.subTest(proposal=proposal):
                image, rows = self.typeset(force=True, **proposal)
                self.assertEqual(rows[0]["status"], "tinte_am_rand")
                self.assertEqual(image.tobytes(), self.image.tobytes())
        dry, rows = self.typeset(force=True, dry=True)
        self.assertEqual(rows[0]["cleanup"], "rand_erzwungen")
        self.assertEqual(dry.tobytes(), self.image.tobytes())

    def test_falls_back_when_contact_dialogue_cannot_separate_the_ink(self):
        with patch.object(page.contact_dialogue, "candidate", return_value=None):
            strict, rows = self.typeset(contact_dialogue=True)
            self.assertEqual(rows[0]["status"], "tinte_am_rand")
            result, rows = self.typeset(contact_dialogue=True, force=True)
        self.assertEqual(rows[0]["cleanup"], "rand_erzwungen")
        self.assertNotEqual(result.tobytes(), strict.tobytes())

    def test_rejects_misaligned_word_geometry(self):
        reading = {**self.proposal["reading"], "words": [(11, 30, 18, 14), (80, 30, 18, 14)]}
        result, rows = self.typeset(force=True, contact_dialogue=True, reading=reading)
        self.assertEqual(rows[0]["status"], "tinte_am_rand")
        self.assertEqual(result.tobytes(), self.image.tobytes())
