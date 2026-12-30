"""Word agreement and protected margins for monochrome paragraphs."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from manga_translator import plain_dialogue as pd


class PlainDialogueTests(TestCase):
    def setUp(self):
        image = Image.new("RGB", (192, 154), "white")
        draw = ImageDraw.Draw(image)
        draw.polygon([(0, 136), (20, 153), (0, 153)], fill=(32, 48, 96))
        for y in range(10, 140, 27):
            for x in range(30, 165, 12):
                draw.rectangle((x, y+5, x+4, y+16), fill="black")
            draw.line((31, y, 31, y+21), fill="black", width=2)
        self.rgb = np.array(image)
        self.row = dict(status="ocr_unsicher", detector="koharu", baberu_recheck_status="kein_konsens",
                        box=[0, 0, 192, 154], original="Shall we leave befcre the first train at dawn today?")

    def test_descenders_and_colored_corner(self):
        found = pd.detect(self.rgb)
        self.assertEqual(len(found.lines), 5)
        self.assertTrue(found.mask.erase[found.mask.letters].all())
        art = self.rgb[:, :, 0] != self.rgb[:, :, 2]
        self.assertFalse(found.mask.erase[art].any())
        self.assertFalse(found.mask.safe[art].any())

    def test_crossing_stroke_is_not_a_text_line(self):
        self.rgb[:, 80:82] = 0
        self.assertIsNone(pd.detect(self.rgb))

    def test_votes_never_invent_unseen_words_or_numbers(self):
        self.assertEqual(pd._vote("Old hlgh road.", "OId high road.", "Old high road."), "Old high road.")
        self.assertIsNone(pd._vote("Old hlgh road.", "Old hlgh road.", "Old high road."))
        self.assertIsNone(pd._vote("Road 4", "Road 5", "Road 4"))
        self.assertIsNone(pd._vote("One word", "One", "One more word"))

    def test_two_views_per_disputed_line_only(self):
        lines = ["Shall we", "leave before", "the first", "train at", "dawn today?"]
        with patch.object(pd, "_witness", return_value=lines), patch.object(
                pd.baberu, "read", side_effect=[lines[0], "leave befcre", *lines[1:]]) as reader:
            pd.review(self.rgb, [self.row], Path("."), "tesseract")
        self.assertEqual(reader.call_count, 6)
        self.assertEqual(self.row["original"], " ".join(lines))
        self.assertEqual(self.row["glyph_mask"], "plain_paragraph")

    def test_incomplete_check_or_sound_effect_stays_untouched(self):
        effect = dict(self.row, sound_effect=True)
        with patch.object(pd, "_witness", return_value=["one line"]) as check:
            pd.review(self.rgb, [self.row, effect], Path("."), "tesseract")
        self.assertEqual(check.call_count, 1)
        self.assertEqual(self.row["status"], "ocr_unsicher")
        self.assertNotIn("glyph_mask", effect)

    def test_existing_dialogue_blocks_a_second_replacement(self):
        other = dict(box=[25, 16, 110, 30], status="offen")
        with patch.object(pd, "_witness") as check:
            pd.review(self.rgb, [self.row, other], Path("."), "tesseract")
        check.assert_not_called()
        self.assertEqual(self.row["status"], "ocr_unsicher")

    def test_isolated_disagreement_requires_visible_gap_and_matching_word(self):
        image = Image.new("L", (90, 18), 255)
        draw = ImageDraw.Draw(image)
        for x in (0, 10, 20, 42, 52, 62, 72, 82):
            draw.rectangle((x, 0, x+7, 17), fill=0)
        check = lambda im: pd._word_retry(im, "Try latef!", "Try luter!", "Try later!", Path("."))
        with patch.object(pd.baberu, "read", side_effect=["later", "larger"]) as read:
            self.assertEqual(check(image), "Try later!")
            self.assertIsNone(check(image))
            self.assertIsNone(check(Image.new("L", image.size, 0)))
            self.assertEqual(read.call_count, 2)

    def fragments(self):
        return [dict(detector="koharu", status="offen", text_confirmed=True, panel=2,
                     original="Shall we leave befcre the first train at,", box=[0, 0, 192, 116]),
                dict(detector="free_rows", status="offen", text_confirmed=True, panel=2,
                     original="dawn today.", glyph_mask="floating", box=[20, 114, 152, 40])]

    def test_fragments_recognized_once_with_complete_mask(self):
        rows = self.fragments()
        expected = "Shall we leave before the first train at dawn today?"
        with patch.object(pd, "confirm", return_value=expected):
            pd.review(self.rgb, rows, Path("."), "tesseract")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["original"], expected)
        self.assertEqual(rows[0]["box"], [0, 0, 192, 154])
        self.assertEqual(rows[0]["glyph_mask"], "plain_paragraph")

    def test_never_join_separate_panels_effects_or_crossing_art(self):
        for values in (dict(panel=3), dict(sound_effect=True), dict(position_warning=True),
                       dict(text_confirmed=False), dict(box=[10, 127, 165, 25])):
            rows = self.fragments()
            rows[1].update(values)
            self.assertIsNone(pd.joined_block(self.rgb, rows, 1))
        self.rgb[113:115, :] = 0
        self.assertIsNone(pd.joined_block(self.rgb, self.fragments(), 1))

    def test_saved_fragments_retry_only_on_request_and_protect_art(self):
        from manga_translator import page
        analysis = dict(regions=self.fragments())
        fonts = Path(__file__).resolve().parents[1] / ".assets" / "fonts"
        with patch.object(page, "_partial_end_marks", return_value={0, 1}), patch.object(
                page.free_rows, "detect", return_value=[type("Candidate", (), {"box": (20, 114, 152, 40)})()]):
            for force in (False, True):
                result, records, _ = page.typeset(Image.fromarray(self.rgb), analysis,
                    ["Nehmen wir den ersten Zug,", "morgen früh?"], False, fonts, force_text_at_edge=force)
                self.assertEqual([r["status"] for r in records], ["übersetzt" if force else "tinte_am_rand"]*2)
                art = self.rgb[:, :, 0] == 32
                self.assertTrue(np.array_equal(np.asarray(result)[art], self.rgb[art]))

    def test_long_line_halves_need_independent_word_agreement(self):
        image = Image.new("L", (330, 18), 255)
        draw = ImageDraw.Draw(image)
        for x in range(0, 330, 7):
            if x != 161:
                draw.rectangle((x, 0, x+5, 16), fill=0)
        expected = "Our little boat sailed away!"
        with patch.object(pd.baberu, "read", side_effect=["Our little boat", "sailed away!",
                                                         "Our big boat", "sailed away!"]):
            self.assertEqual(pd._halves(image, expected, Path(".")), expected)
            self.assertIsNone(pd._halves(image, expected, Path(".")))

    def test_staggered_pair_requires_both_transcripts(self):
        rgb = np.full((196, 370, 3), 255, np.uint8)
        for left, top, count in [(20, 15, 2), (196, 72, 3)]:
            for y in range(top, top+count*26, 26):
                for x in range(left, left+132, 11):
                    rgb[y:y+17, x:x+6] = 0
        row = dict(self.row, box=[0, 0, 370, 196], original="Can you see it? It is over there.")
        rows = [row]
        with patch.object(pd, "confirm", side_effect=["Can you see it?", "It is over here."]):
            pd._recover_blocks(rgb, rows, Path("."), "tesseract")
        self.assertEqual(rows, [row])
        with patch.object(pd, "confirm", side_effect=["Can you see it?", "It is over there."]):
            pd._recover_blocks(rgb, rows, Path("."), "tesseract")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["paired_paragraph"] for r in rows))
        self.assertLessEqual(sum(rows[0]["box"][::2]), rows[1]["box"][0])

    def test_dense_print_suppresses_fragment_but_not_regular_dialogue(self):
        rgb = np.full((400, 600, 3), 255, np.uint8)
        for y in range(10, 380, 17):
            for x in range(10, 580, 9):
                rgb[y:y+11, x:x+4] = 0
        rows = [dict(box=[240, 150, 70, 45], status="offen", glyph_mask="floating", text_confirmed=True),
                dict(box=[10, 10, 550, 330], status="offen", detector="koharu")]
        pd._protect_fragments(rgb, rows)
        self.assertEqual(rows[0]["status"], "ocr_unsicher")
        self.assertNotIn("text_confirmed", rows[0])
        self.assertEqual(rows[1]["status"], "offen")

    def test_outline_with_unclaimed_letters_stays_whole(self):
        rows = [dict(box=[x, 25, 80, 32], status="offen", glyph_mask="outline") for x in (100, 182)]
        rgb = np.full((80, 360, 3), 255, np.uint8)
        pd._protect_fragments(rgb, rows)
        self.assertTrue(all(r["status"] == "offen" for r in rows))
        rgb[33:48, 42:90:2] = 0
        pd._protect_fragments(rgb, rows)
        self.assertTrue(all(r["status"] == "ocr_unsicher" for r in rows))

    def test_fill_missing_lines_only_around_matching_middle_text(self):
        rgb = np.full((220, 280, 3), 255, np.uint8)
        for y in (70, 99, 128):
            for x in range(40, 240, 12):
                rgb[y:y+18, x:x+6] = 0
        rows = [dict(panel=1, status="offen", box=[30, 10, 220, 41]),
                dict(panel=1, status="offen", box=[30, 90, 220, 35], detector="koharu",
                     text_confirmed=True, original="waiting at the", reading={"language":"en"}),
                dict(panel=1, status="offen", box=[30, 160, 220, 40])]
        lines = ["I will be", "waiting at the", "station."]
        with patch.object(pd, "_witness", return_value=lines), patch.object(
                pd.baberu, "read", side_effect=lines) as reader:
            rows[1]["original"] = "a different text"
            pd._fill_line_gaps(rgb, rows, Path("."), "tesseract")
            reader.assert_not_called()
            rows[1]["original"] = lines[1]
            pd._fill_line_gaps(rgb, rows, Path("."), "tesseract")
        self.assertEqual(rows[1]["original"], " ".join(lines))
        self.assertEqual(rows[1]["box"], [30, 51, 220, 109])
