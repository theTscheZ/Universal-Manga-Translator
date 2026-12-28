"""Conservative Baberu retries on the same ink, without using Tesseract text."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image

from manga_translator import baberu_retry


class BaberuRetryTests(TestCase):
    def test_short_reply_requires_independent_final_line(self):
        from manga_translator.bubble_lettering import Candidate
        ink = np.zeros((45, 80), bool)
        ink[4:16, 5:75:3] = True
        ink[24:36, 20:60:3] = True
        found = Candidate(ink, ink, ~ink, 12)
        gray = np.where(ink, 0, 255).astype(np.uint8)
        old, new = "ARE YOU SON...?", "ARE YOU SUN...?"
        for line, expected in (("SUN...?", new), ("SON...?", ""), ("UN...?", "")):
            with patch.object(baberu_retry.baberu, "read", side_effect=[new, new, line, line]):
                self.assertEqual(baberu_retry.short_ending(gray, found, old, Path(".")), expected)
        with patch.object(baberu_retry.baberu, "read", return_value="ARE YOU SIN...?"):
            self.assertIsNone(baberu_retry.short_ending(gray, found, "ARE YOU SIX...!", Path(".")))

    def test_last_word_change_needs_line_confirmation(self):
        from manga_translator.bubble_lettering import Candidate
        ink = np.zeros((60, 110), bool)
        for y in (5, 24, 43):
            ink[y:y+10, 5:106:3] = True
        found = Candidate(ink, ink, ~ink, 10)
        gray = np.where(ink, 0, 255).astype(np.uint8)
        old = "THE NEXT TRAIN WILL TAKE US TO BERLIM"
        new = "THE NEXT TRAIN WILL TAKE US TO BERLIN"
        for line, expected in (("TO BERLIN", new), ("TO BERLIM", "")):
            with patch.object(baberu_retry.baberu, "read", side_effect=[new, new, line, line]):
                self.assertEqual(baberu_retry.final_line(gray, found, old, Path(".")), expected)
        with patch.object(baberu_retry.baberu, "read", return_value=new):
            self.assertIsNone(baberu_retry.final_line(gray, found, new.replace("NEXT", "NEST"), Path(".")))

    def test_heading_needs_two_line_and_two_word_reads(self):
        boxes = [(4, 4, 75, 12), (85, 4, 40, 12), (40, 24, 58, 12),
                 (105, 24, 32, 12), (50, 44, 49, 12), (105, 44, 32, 12)]
        gray = np.full((65, 145), 255, np.uint8)
        original = "Departnent List North Hall South Hall"
        line = "Department List"
        for word, expected in (("Department", original.replace("Departnent", "Department")),
                               ("Deployment", "")):
            with patch.object(baberu_retry.baberu, "read", side_effect=[line, line, word, word]):
                self.assertEqual(baberu_retry.list_heading(gray, boxes, original, Path(".")), expected)
        boxes[-1] = (85, 44, 32, 12)
        self.assertIsNone(baberu_retry.list_heading(gray, boxes, original, Path(".")))

    def test_mirrored_brackets_require_both_opposed_stems(self):
        gray = np.full((40, 90), 255, np.uint8)
        for x in (10, 70):
            gray[10:12, x:x+6] = gray[24:26, x:x+6] = 0
        gray[10:26, 10:12] = gray[10:26, 74:76] = 0
        self.assertTrue(baberu_retry.missing_brackets(gray, "* I ~ value"))
        self.assertFalse(baberu_retry.missing_brackets(gray, "* [ ~ value ]"))
        gray[:, 70:] = 255
        self.assertFalse(baberu_retry.missing_brackets(gray, "* I ~ value"))

    def test_numeric_rows_require_consensus_and_separate_digits(self):
        gray = np.full((48, 80), 255, np.uint8)
        for top in (5, 28):
            for x in (4, 10, 32, 38):
                gray[top:top+12, x:x+4] = 0
        lines = ["AB 23", "AB 23", "AB", "23", "23",
                 "54 km", "54 km", "54", "54", "km"]
        def verify(first, replies):
            with patch.object(baberu_retry.baberu, "read", side_effect=replies):
                return baberu_retry.numeric_rows(gray, gray < 155, first, Path("."))
        self.assertEqual(verify("AB 123 54 km", lines), "AB 23 54 km")
        self.assertIsNone(verify("AB 33 54 km", lines))
        self.assertIsNone(verify("AB 123 54 km", lines[:4]+["28"]))
        gray[5, 36:38] = 0
        self.assertIsNone(verify("AB 123 54 km", lines))

    def test_punctuation_loop_excludes_short_replies_and_text(self):
        self.assertTrue(baberu_retry.punctuation_loop(" [ ] " * 20))
        for value in ("...?!", "!? " * 10, "A" + "!" * 32, "1" * 40, "☆" * 30):
            self.assertFalse(baberu_retry.punctuation_loop(value))

    def test_missing_letter_requires_word_and_line_agreement(self):
        gray = np.full((28, 110), 255, np.uint8)
        for x in range(5, 65, 10):
            gray[5:20, x:x+5] = 0
        boxes = [(5, 5, 55, 15), (72, 5, 28, 15)]
        for word, row, expected in [("LETTER", "LETTER BOX", "LETTER BOX"),
                                    ("LETTER", "LETER BOX", ""),
                                    ("BETTER", None, None)]:
            with patch.object(baberu_retry.baberu, "read", side_effect=[word, row]):
                self.assertEqual(baberu_retry.missing_letter(gray, boxes, "LETER BOX", Path(".")), expected)
        with patch.object(baberu_retry.baberu, "read") as read:
            self.assertIsNone(baberu_retry.missing_letter(gray, boxes, "LETTER BOX", Path(".")))
            read.assert_not_called()

    def setUp(self):
        self.ink = np.zeros((185, 90), dtype=bool)
        for y in range(55, 140, 11):
            self.ink[y:y + 8, 8:84] = True
        self.crop = Image.new("RGB", (90, 185), "white")
        self.assets = Path(".")
        self.initial = "IF THE MESSENGER STAYED HERE YOU COU1D ASK FOR HELP."
        self.correct = "IF THE MESSENGER STAYED HERE YOU COULD ASK FOR HELP."

    def test_tight_consensus_corrects_even_a_stable_full_read(self):
        with patch.object(baberu_retry.baberu, "read", side_effect=[self.correct, self.correct]) as read:
            self.assertEqual(baberu_retry.retry(self.crop, self.ink, self.initial, True, self.assets),
                             (self.correct, "enger Ausschnitt", False))
        first_crop, second_crop = [call.args[0] for call in read.call_args_list]
        self.assertLess(first_crop.height, self.crop.height)
        self.assertGreater(second_crop.height, first_crop.height)

    def test_split_groups_when_tight_reads_disagree(self):
        first, second = "IF THE MESSENGER STAYED HERE", "YOU COULD ASK FOR HELP."
        reads = [self.initial, self.correct, first, first, second, second]
        with patch.object(baberu_retry.baberu, "read", side_effect=reads):
            self.assertEqual(baberu_retry.retry(self.crop, self.ink, self.initial, True, self.assets),
                             (self.correct, "Zeilengruppen", False))

    def test_disagreeing_crops_cannot_replace_the_text(self):
        with patch.object(baberu_retry.baberu, "read", side_effect=[self.initial, self.correct] * 3):
            self.assertEqual(baberu_retry.retry(self.crop, self.ink, self.initial, False, self.assets),
                             (None, None, True))

    def test_rejects_a_confident_omission(self):
        partial = "YOU COULD ASK FOR HELP."
        with patch.object(baberu_retry.baberu, "read", return_value=partial):
            self.assertEqual(baberu_retry.retry(self.crop, self.ink, self.initial, False, self.assets),
                             (None, None, True))

    def test_group_consensus_needs_ordered_anchors_and_complete_text(self):
        pieces = ["THE WINTER ROAD IS CLOSED.", "WE MUST WAIT FOR SPRING."]
        tight = " ".join(pieces)
        first = "THE WINTER PATH WAS FROZEN. WE MUST STAY FOR SPRING."
        self.assertTrue(baberu_retry._confirmed_groups(first, tight, pieces))
        for original, whole in [(first + " 1", tight), (first, tight[:-1]),
                                ("WINTER ROAD IS CLOSED. WE MAY GO ON BY THEN.", tight),
                                (first + " THE REST OF THE MESSAGE WAS LOST.", tight)]:
            self.assertFalse(baberu_retry._confirmed_groups(original, whole, pieces))

    def test_small_clear_dialogue_does_not_trigger_extra_inference(self):
        with patch.object(baberu_retry.baberu, "read") as read:
            self.assertEqual(baberu_retry.retry(self.crop, self.ink, "Go away!", True, self.assets),
                             (None, None, False))
        read.assert_not_called()

    def test_suspicious_short_contraction_rechecks_even_with_stable_decoder(self):
        ink = np.zeros((28, 90), dtype=bool)
        ink[1:12, 1:88] = ink[16:27, 1:88] = True
        crop = Image.new("RGB", (90, 28), "white")
        initial = "Can't off the rode."
        correct = "Cut off the road."
        self.assertTrue(baberu_retry.suspicious_english(initial))
        self.assertFalse(baberu_retry.suspicious_english(correct))
        with patch.object(baberu_retry.baberu, "read", return_value=correct) as read:
            self.assertEqual(baberu_retry.retry(crop, ink, initial, True, self.assets),
                             (correct, "enger Ausschnitt", False))
        self.assertEqual(read.call_count, 2)

    def test_grammar_trigger_does_not_rewrite_a_confirmed_uncommon_wording(self):
        actual = "He didn't down the drink."
        self.assertTrue(baberu_retry.suspicious_english(actual))
        with patch.object(baberu_retry.baberu, "read", return_value=actual):
            self.assertEqual(baberu_retry.retry(self.crop, self.ink, actual, True, self.assets),
                             (None, None, False))

    def test_unfamiliar_names_and_ordinary_quoted_dialogue_do_not_trigger(self):
        for text in ("Nuriel! Zaphkiel!", "WHOA!", "「Nuriel, no!",
                     "「He asked Nuriel whether Zaphkiel had already left for the coast.」",
                     "Nuriel asked if Zaphkiel had already left for the coast."):
            with self.subTest(text=text):
                self.assertFalse(baberu_retry.suspicious_english(text))
