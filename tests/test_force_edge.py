"""Opt-in edge replacement only touches adjacent artwork with confirmed geometry."""

from json import dumps
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import chapter, ocr, page
from manga_translator.desktop_service import text_stage_status
from manga_translator.jobs import job_settings


ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class ForceEdgeTests(TestCase):
    def test_overlapping_positions_keep_wall_and_include_trailing_dots(self):
        raw = np.zeros((80, 90), bool)
        inside = np.ones_like(raw)
        inside[:, :8] = False
        raw[:, 5:7] = True
        for top in (10, 30, 50):
            raw[top:top+10, 12:64:5] = True
        raw[58:60, 67:69] = True
        boxes = [(10, 7, 54, 25), (10, 26, 54, 25), (10, 48, 54, 14)]
        footprint = np.zeros_like(raw)
        footprint[5:65, 6:66] = True
        erase = page.render._isolated_rows(raw, inside, boxes, footprint)
        self.assertFalse(erase[:, :8].any())
        self.assertTrue(erase[raw & inside].all())
        raw[13:16, 7:13] = True
        self.assertIsNone(page.render._isolated_rows(raw, inside, boxes, footprint))

    def test_tight_detector_can_use_closed_paper_but_not_another_line(self):
        image = Image.new("L", (180, 160), 180)
        draw = ImageDraw.Draw(image)
        draw.ellipse((41, 22, 139, 138), fill=255, outline=0, width=3)
        for x in range(63, 119, 10):
            draw.rectangle((x, 74, x+5, 85), fill=0)
        region = page.detector.rectangle((59, 70, 63, 20))
        reading = ocr.Reading("en", "Original", 90, [(4, 4, 56, 12)], False)
        self.assertIsNone(page._enclosing_balloon(np.array(image), region, reading))
        region = page.detector.rectangle((59, 62, 63, 36))
        reading.words = [(4, 12, 56, 12)]
        balloon, local = page._enclosing_balloon(np.array(image), region, reading)
        self.assertEqual(balloon.box[0]+local.words[0][0], 63)
        draw.rectangle((84, 49, 98, 58), fill=0)
        self.assertIsNone(page._enclosing_balloon(np.array(image), region, reading))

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

    def test_tall_artwork_in_an_old_word_list_is_not_overpainted(self):
        boxes = [(11, 30, 5, 14), (18, 30, 4, 14), (26, 30, 3, 14),
                 (31, 30, 6, 14), (41, 12, 12, 56)]
        draw = ImageDraw.Draw(self.image)
        draw.rectangle((32, 30, 35, 43), fill="black")
        draw.line((42, 12, 52, 67), fill="black", width=3)
        original = np.array(self.image)
        result, rows = self.typeset(force=True, reading=dict(self.proposal["reading"], words=boxes))
        self.assertNotEqual(rows[0]["status"], "übersetzt")
        np.testing.assert_array_equal(np.asarray(result), original)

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

    def test_existing_success_with_clipping_is_retried_without_painting_first(self):
        # This thinner intrusion passes the ordinary clipping guard.
        pixels = np.array(self.image)
        pixels[32:42, 12] = 255
        self.image = Image.fromarray(pixels)
        strict, rows = self.typeset()
        self.assertIn("rand_geclippt", rows[0]["cleanup"])
        self.assertEqual(strict.getpixel((11, 35)), (0, 0, 0))
        result, rows = self.typeset(force=True)
        self.assertEqual(rows[0]["cleanup"], "rand_erzwungen")
        self.assertEqual(result.getpixel((11, 35)), (255, 255, 255))

    def test_saved_edges_can_use_parent_margin_but_not_partial_legacy_rows(self):
        self.region = ocr.Region((0, 0, 120, 80), self.region.mask, extra_outline=True)
        reading = {**self.proposal["reading"], "words": [(0, 3, 18, 14)]}
        args = {"region_slice": self.region.box, "box": (11, 27, 105, 50), "reading": reading}
        safe, rows = self.typeset(force=True, **args, edge_sliver=True)
        self.assertEqual(rows[0]["cleanup"], "rand_erzwungen")
        self.assertEqual(safe.getpixel((11, 35)), (255, 255, 255))
        self.assertEqual(safe.getpixel((11, 15)), self.image.getpixel((11, 15)))
        partial, rows = self.typeset(force=True, **args, reason="Nur sicher lokalisierte Zeilen")
        self.assertEqual(rows[0]["status"], "tinte_am_rand")
        self.assertIn("nur einen Teil", rows[0]["replacement_warning"])
        self.assertEqual(partial.tobytes(), self.image.tobytes())

    def test_large_colored_display_words_are_isolated_from_varied_art(self):
        image = Image.new("RGB", (410, 355), (210, 170, 110))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 409, 100), fill=(200, 247, 179))
        draw.rectangle((0, 252, 409, 354), fill=(190, 218, 254))
        draw.line((0, 120, 400, 290), fill=(39, 78, 70), width=7)
        draw.line((20, 0, 40, 350), fill=(26, 80, 71), width=9)
        font = ImageFont.truetype(str(ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf"), 103)
        boxes = []
        for label, (x, y), color in (("AND", (105, 50), (36, 20, 123)),
                                        ("DEVIL!", (83, 159), (21, 86, 148))):
            draw.text((x+7, y+10), label, font=font, fill=(21, 26, 29), stroke_width=4)
            draw.text((x, y), label, font=font, fill=color, stroke_fill="white", stroke_width=4)
            left, top, right, bottom = draw.textbbox((x,y), label, font=font, stroke_width=6)
            boxes.append((left, top, right-left, bottom-top))
        pixels, gray = page._pixels(image)
        region = page.detector.rectangle((0, 0, 410, 355))
        reading = ocr.Reading("en", "AND DEVIL!", 95, boxes, False)
        result = page.render.replace_at_edge(pixels, gray, region, reading, "UND DER TEUFEL!",
                                              ASSETS / "fonts")
        self.assertEqual(result[2], "rand_erzwungen")
        self.assertFalse(np.array_equal(pixels, np.array(image)))
        np.testing.assert_array_equal(pixels[:, :65], np.array(image)[:, :65])
        np.testing.assert_array_equal(pixels[:50], np.array(image)[:50])
        # Do not silently erase isolated lookalikes for an incomplete reading.
        source = np.array(image)
        reading.text = "DEVIL!"
        self.assertIsNone(page.render.replace_at_edge(source, gray, region, reading, "TEUFEL!",
                                                       ASSETS / "fonts"))
        np.testing.assert_array_equal(source, np.array(image))

    def test_force_accepts_larger_overlap_when_it_is_shallow_and_word_local(self):
        pixels = np.full((80, 120, 3), 255, np.uint8)
        mask = np.full((80, 120), 255, np.uint8)
        mask[:, :23] = 0
        # The boundary crosses these verified glyphs. A continuous adjacent
        # ink stroke is outside it, but only its immediate overlap is erased.
        pixels[12:72, 21] = 0
        pixels[31:43, 19:29] = 0
        pixels[31:43, 33:35] = 0
        self.image = Image.fromarray(pixels)
        self.region = ocr.Region((0, 0, 120, 80), mask)
        reading = {**self.proposal["reading"], "words": [(18, 30, 18, 14)]}
        strict, rows = self.typeset(reading=reading)
        self.assertEqual(rows[0]["status"], "tinte_am_rand")
        self.assertEqual(strict.tobytes(), self.image.tobytes())
        result, rows = self.typeset(force=True, reading=reading)
        self.assertEqual(rows[0]["cleanup"], "rand_erzwungen")
        self.assertEqual(result.getpixel((21, 36)), (255, 255, 255))
        self.assertEqual(result.getpixel((21, 15)), (0, 0, 0))
        self.assertEqual(result.getpixel((21, 70)), (0, 0, 0))

    def test_force_recovers_small_overhang_in_existing_detector_checkpoint(self):
        image = np.full((90, 150, 3), 255, np.uint8)
        image[:, 75:] = (232, 223, 204)
        image[32:44, 99:105] = 15
        image[32:44, 109:111] = 15
        image[8:78, 118] = 8
        self.image = Image.fromarray(image)
        # Allow drawing only in a right-edge extension of the original
        # detector rectangle derived from the cached word positions.
        reading = {**self.proposal["reading"], "words": [(80, 30, 18, 14)]}
        box = (15, 0, 90, 80)
        with patch.object(page.render, "replace", return_value=("tinte_am_rand", None, None)):
            output, rows = self.typeset(force=True, detector="koharu", box=box, reading=reading)
            self.assertEqual(rows[0]["cleanup"], "rand_erzwungen")
            self.assertGreater(min(output.getpixel((110, 40))), 190)
            self.assertEqual(output.getpixel((118, 40)), (8, 8, 8))
            too_large = {**reading, "words": [(80, 30, 38, 14)]}
            unchanged, rows = self.typeset(force=True, detector="koharu", box=box, reading=too_large)
            self.assertEqual(rows[0]["status"], "tinte_am_rand")
            self.assertEqual(unchanged.tobytes(), self.image.tobytes())
