from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

from manga_translator import (baberu, context, dark_lettering, display_lettering,
                              footer_lettering, free_rows, jobs, ocr)
from manga_translator.translation import Bergamot


FONTS = Path(__file__).resolve().parents[1] / ".assets" / "fonts"


def example():
    gray = np.full((96, 210), 255, np.uint8)
    gray[:19] = np.where(np.arange(210) % 8 < 4, 0, 255)
    gray[77:] = gray[:19]
    for x in range(32, 160, 32):
        gray[23:73, x:x+9] = 0
        gray[23:32, x:x+24] = 0
        gray[45:54, x:x+22] = 0
    gray[23:58, 160:171] = 0
    gray[63:73, 160:171] = 0
    return gray, next(free_rows.detect(gray))


class DisplayTests(TestCase):
    def test_large_read_needs_the_entire_word_and_punctuation(self):
        gray, candidate = example()
        x, y, w, h = candidate.box
        self.assertEqual(display_lettering.background(gray[y:y+h, x:x+w], candidate.display_ink), "rays")
        for text, expected in (("TEST!", "TEST!"), ("TEST", ""), ("TESTS!", "")):
            with patch.object(baberu, "read", return_value=text):
                self.assertEqual(free_rows.read(candidate, Path(".")), expected)

    def test_display_rejects_art_and_preserves_surrounding_rays(self):
        gray, candidate = example()
        x, y, w, h = candidate.box
        pixels = cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
        art = pixels.copy()
        art[y:y+h, x:x+w] = 120
        self.assertEqual(display_lettering.replace(art, candidate, "HALT!", FONTS)[0], "bildbereich_unsicher")
        self.assertTrue((art[y:y+h, x:x+w] == 120).all())
        if not (FONTS / "ComicNeue-Bold.ttf").is_file():
            self.skipTest("Project fonts are not installed.")
        before = pixels.copy()
        for dry_run in (True, False):
            status, _, method = display_lettering.replace(pixels, candidate, "HALT!", FONTS, dry_run=dry_run)
            self.assertEqual((status, method), ("übersetzt", "großschrift_rays"))
            self.assertEqual(np.array_equal(before, pixels), dry_run)
            self.assertTrue(np.array_equal(before[:20], pixels[:20]))
            self.assertTrue(np.array_equal(before[76:], pixels[76:]))

    def test_screen_restoration_changes_only_missing_pixels(self):
        gray = np.indices((50, 90)).sum(axis=0) % 2 * 90 + 100
        erase = np.zeros_like(gray, dtype=bool)
        erase[18:32, 25:65] = True
        source = np.repeat(gray.astype(np.uint8)[:, :, None], 3, axis=2)
        before = source.copy()
        source[erase] = 0
        dark_lettering._restore_screen(source, erase, 18)
        np.testing.assert_array_equal(source[~erase], before[~erase])
        self.assertGreater(source[erase].std(), 25)

    def test_sparse_colored_screen_keeps_phase_and_color(self):
        source = np.full((57, 91, 3), 255, dtype=np.uint8)
        source[1::4, 3::7] = (55, 80, 95)
        before = source.copy()
        erase = np.zeros(source.shape[:2], dtype=bool)
        erase[11:39, 20:72] = True
        source[erase] = 0
        dark_lettering._restore_screen(source, erase, 16)
        np.testing.assert_array_equal(source, before)

    def test_fine_print_requires_votes_and_preserves_unknown_positions(self):
        words = [np.array([[10*i+2, 10*i+8]]) for i in range(8)]
        row = np.zeros((22, 80), np.uint8)
        reads = ["A B", "B C", "C D", "D E", "E F", "F G", "G H",
                 "A B C", "F G X", "Y", "Z"]
        with patch.object(baberu, "read", side_effect=reads):
            self.assertEqual(footer_lettering._fine_line(row, words, Path(".")), "A B C D E F G […]")

    def test_interrupted_question_preserves_three_regions(self):
        analysis = {"language": "en", "regions": [
            {"status": "offen", "original": text, "glyph_mask": "floating", "box": box}
            for text, box in [("WHA-", [160, 20, 40, 20]), ("WHAT AM I", [150, 100, 60, 40]),
                              ("DOING?!?", [40, 122, 80, 25])]]}
        ctx = context.ChapterContext({1: analysis}, jobs.job_settings(), [])
        engine = Mock()
        engine.translate.side_effect = [["WHA-", "Was bin ich", "Tun?!?"], ["Was mache ich denn?!?"]]
        self.assertEqual(ctx.translate(engine, 1, analysis)[0], ["Wa-", "Was mache", "ich denn?!?"])

    def test_cough_is_a_sound_only_when_isolated(self):
        self.assertTrue(ocr.vocalization("COUGH OUGHGH"))
        self.assertFalse(ocr.vocalization("I have a cough"))

    def test_local_glossary_keeps_the_verb_at_the_end(self):
        settings = jobs.job_settings(glossary=[{"source": "Gate", "target": "Portal"}])
        chapter = context.ChapterContext({}, settings, [])
        engine = Mock(spec=Bergamot)
        engine.translate.return_value = ["Tor"]
        for _ in range(2):
            self.assertEqual(chapter._apply_terms(engine, "en", "I want to open the gate.",
                                                  "Ich möchte das Tor öffnen."), "Ich möchte das Portal öffnen.")
        engine.translate.assert_called_once_with("en", ["Gate"])

    def test_incomplete_or_uncertain_translations_stay_unresolved(self):
        settings = jobs.job_settings(glossary=[{"source": "Gate", "target": "Portal"}])
        chapter = context.ChapterContext({}, settings, [])
        for german in ("", "[unleserlich]"):
            self.assertEqual(chapter._apply_terms(Mock(), "en", "GATE?", german), german)

    def test_compound_requires_agreement_of_both_nouns(self):
        engine = Mock(spec=Bergamot)
        engine.translate.return_value = ["Wachs Puppe", "Wachs", "Puppe"]
        check = context.ChapterContext._check_compound
        self.assertEqual(check(engine, "Is that a wax doll?", "Ist das eine Wachspfuppe?"),
                         "Ist das eine Wachspuppe?")
        engine.translate.return_value = ["Wachs Figur", "Wachs", "Puppe"]
        self.assertEqual(check(engine, "Is that a wax doll?", "Ist das eine Wachsprobe?"),
                         "Ist das eine Wachsprobe?")
