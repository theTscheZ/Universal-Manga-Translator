"""Complete narrow lettering at an art contact only after full source consensus."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image

from manga_translator import bubble_lettering, contact_dialogue, ocr, page


ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class ContactDialogueTests(TestCase):
    def test_only_strokes_continuing_outside_the_letter_zone_are_protected(self):
        dark = np.zeros((50, 80), bool)
        zone = np.zeros_like(dark)
        zone[5:46, 2:48] = True
        for x in range(10, 71):
            dark[42-x//2:49-x//2, x] = True
        dark[10:22, 12:16] = True
        kept = contact_dialogue._crossing_strokes(dark, zone, 14)
        self.assertTrue(kept[25, 40])
        self.assertFalse(kept[10:22, 12:16].any())
        self.assertFalse(contact_dialogue._crossing_strokes(dark & zone, zone, 14).any())

    def test_inward_frame_requires_clear_gap_and_complete_reading(self):
        gray = np.full((120, 110), 255, np.uint8)
        gray[:, :6] = 0
        gray[56:60, :13] = 0
        region = ocr.Region((0, 0, 110, 120), (gray > 0).astype(np.uint8))
        ink = np.zeros_like(gray, bool)
        ink[35:48, 17:85] = ink[58:71, 14:75] = True
        gray[ink] = 0
        candidate = bubble_lettering.Candidate(ink, ink.copy(), region.mask, 13)
        with patch.object(bubble_lettering, "row_candidate", return_value=candidate), patch.object(
                page.plain_dialogue, "_witness", return_value=["Bring it", "back!"]) as witness, patch.object(
                bubble_lettering, "confirm", return_value="Bring it back!") as confirm:
            def accepted():
                return page._confirmed_interior(gray, region, "Bring it back!", ASSETS, "tesseract")

            self.assertTrue(accepted())
            confirm.return_value = None
            self.assertFalse(accepted())
            confirm.return_value = "Bring it back!"
            witness.return_value = ["Bring", "back!"]
            self.assertFalse(accepted())
            witness.return_value = ["Bring it", "back!"]
            gray[59, 13] = 0
            self.assertFalse(accepted())
            gray[59, 13] = 255
            candidate.erase[58, 12] = True
            self.assertFalse(accepted())

    def test_crossbar_runs_from_erase_guard_into_word_box(self):
        reading = ocr.Reading("en", "BRING IT", 0., [(20, 20, 50, 12), (5, 40, 80, 12)], False)
        region = ocr.Region((0, 0, 90, 80), np.full((80, 90), 255, np.uint8))
        gray = np.full_like(region.mask, 255)
        gray[40, 1:10] = 60
        for view in (gray, gray[:, ::-1]):
            self.assertTrue(contact_dialogue.clipped_row(view, region, reading))
        gray[40, 3] = 255
        self.assertFalse(contact_dialogue.clipped_row(gray, region, reading))

    def test_inward_wall_step_blocks_stale_partial_readings_on_either_side(self):
        for edge in (slice(0, 2), slice(-2, None)):
            gray = np.full((80, 90), 255, np.uint8)
            mask = np.full_like(gray, 255)
            words = [(20, 20, 50, 12), (6, 40, 78, 12)]
            reading = ocr.Reading("en", "BRING IT", 0., words, False)
            region = ocr.Region((0, 0, 90, 80), mask)
            gray[40:42, edge] = 0
            self.assertFalse(contact_dialogue.clipped_row(gray, region, reading))
            mask[40:42, edge] = 0
            self.assertTrue(contact_dialogue.clipped_row(gray, region, reading))
            proposal = dict(status="offen", box=list(region.box), original=reading.text,
                            text_confirmed=True, reading=vars(reading))
            image = Image.fromarray(gray).convert("RGB")
            with patch.object(ocr, "detect", return_value=[region]):
                out, [record], _ = page.typeset(image, {"regions": [proposal]}, ["Bring es"],
                                                True, ASSETS / "fonts", force_text_at_edge=True)
            self.assertEqual(record["status"], "tinte_am_rand")
            self.assertEqual(out.tobytes(), image.tobytes())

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

    def test_existing_confirmed_cache_with_one_stray_edge_box(self):
        if not (ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf").is_file():
            self.skipTest("Project fonts are not installed.")
        gray = np.full((130, 65), 255, np.uint8)
        mask = np.full_like(gray, 255)
        words = [(12, 10, 22, 14), (10, 30, 21, 13), (6, 48, 44, 14), (-1, 64, 7, 26),
                 (15, 68, 38, 15), (3, 87, 7, 14), (17, 87, 36, 14)]
        for index, (x, y, w, h) in enumerate(words):
            if index == 3:
                x, y, w, h = 2, 68, 4, 14
            gray[y:y+h, x:x+w:3] = 15
            if index < 2:
                gray[y:y+h, x+w:x+w+9] = 12
                mask[y:y+h, x+w:] = 0
        gray[:, 60] = 8
        parent = ocr.Region((0, 0, 65, 130), mask, extra_outline=True)
        sliced = page._slice_region(parent, (0, 0, 65, 111))
        original = "OW WO OWO!! I GIVE, I GIVE"
        reading = ocr.Reading("en", original, 0., words, False)
        self.assertIsNone(contact_dialogue.candidate(gray, sliced, reading, 155))
        candidate = contact_dialogue.candidate(gray, sliced, reading, 155, allow_position_repair=True)
        self.assertTrue(candidate.repaired_positions)
        # Keep the fourth-row 'I' in the erase mask; ignoring the bad box would
        # validate the row geometry but leave that source glyph behind.
        self.assertTrue(candidate.erase[70, 2])
        self.assertTrue(candidate.erase[15, 37])
        self.assertTrue(candidate.erase[34, 34])
        image = Image.fromarray(gray).convert("RGB")
        analysis = {"regions": [dict(status="offen", box=sliced.box, region_slice=parent.box,
                                    original=original, edge_sliver=True, text_confirmed=True,
                                    reading=dict(language="en", text=original, confidence=0.,
                                                 words=words, vertical=False))]}
        with (patch.object(ocr, "detect", return_value=[parent]),
              patch.object(contact_dialogue.baberu, "read", side_effect=AssertionError("unexpected OCR"))):
            output, [record], _ = page.typeset(image, analysis,
                ["Aua, aua, aua!! Ich gebe auf, ich gebe auf!"], True, ASSETS / "fonts",
                force_text_at_edge=True)
        self.assertEqual(record["cleanup"], "rand_erzwungen")
        self.assertIn("lokal übermalt", record["replacement_warning"])
        np.testing.assert_array_equal(np.asarray(output)[:, 59:], np.asarray(image)[:, 59:])
        np.testing.assert_array_equal(np.asarray(output)[105:], np.asarray(image)[105:])

    def test_edge_box_repair_refuses_multiple_or_ambiguous_boxes(self):
        words = [(12, 10, 22, 14), (10, 30, 21, 13), (6, 48, 44, 14), (-1, 64, 7, 26),
                 (15, 68, 38, 15), (3, 87, 7, 14), (17, 87, 36, 14)]
        self.assertEqual(contact_dialogue._repair_edge_box(words, 65)[3], (0, 68, 6, 15))
        self.assertIsNone(contact_dialogue._repair_edge_box(words + [(60, 64, 7, 26)], 65))
        self.assertIsNone(contact_dialogue._repair_edge_box(words + [(18, 68, 18, 15)], 65))
