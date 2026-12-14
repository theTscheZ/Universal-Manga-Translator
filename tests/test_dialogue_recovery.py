"""Synthetic regressions for independent reads, geometry and replay."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import baberu, baberu_retry, context, dark_lettering, ocr, outlined_text, page


ASSETS = Path(__file__).resolve().parents[1] / ".assets"
FONTS = ASSETS / "fonts"


class DialogueRecoveryTests(TestCase):
    def test_stretched_hint_needs_same_page_evidence_and_preserves_input(self):
        records = [{"original": "Don't open it!"}, {"original": "DOOO OOO OON'T"},
                   {"original": "OPEN III IT!"}, {"original": "HEEEEY"}]
        layout = context.bubble_layout(records)
        self.assertEqual(layout[1]["unstretched_text"], "DON'T")
        self.assertEqual(layout[2]["unstretched_text"], "OPEN IT!")
        self.assertNotIn("unstretched_text", layout[3])
        self.assertEqual(layout[1]["text"], records[1]["original"])
        self.assertTrue(ocr.vocalization("GEH YAHAH AHHAH"))
        self.assertFalse(ocr.vocalization("GO AWAY!"))

    def test_local_repetition_retains_word_order_only_with_a_complete_reference(self):
        records = [{"original": "Don't open it!", "panel": 1}, {"original": "DOOO OON'T", "panel": 2},
                   {"original": "OPEN III IT!", "panel": 2}]
        answer = ["Mach es nicht auf!", "Nicht", "Öffne es!"]
        context._repeated_line(context.bubble_layout(records), answer)
        self.assertEqual(" ".join(answer[1:]), answer[0])
        records[-1]["panel"] = 3
        other = ["Mach es nicht auf!", "Nicht", "Öffne es!"]
        context._repeated_line(context.bubble_layout(records), other)
        self.assertEqual(other[1:], ["Nicht", "Öffne es!"])

    def test_small_tall_text_recovers_a_single_dropped_letter(self):
        image = Image.new("RGB", (95, 250), "white")
        region = ocr.Region((0, 0, *image.size), np.full((250, 95), 255, np.uint8))
        reading = ocr.Reading("en", "When he spit in half", 0,
                              [(15, 70, 50, 16), (18, 90, 60, 16), (22, 110, 50, 16)], False)
        for last, expected in (("When he split in half", "When he split in half"), ("Then he split in half", None)):
            with patch.object(baberu, "read", side_effect=["When he split in half", last]):
                self.assertEqual(page._restore_tall_read(image, reading, reading.text, region, ASSETS), expected)

    def test_isolated_aside_must_agree_in_both_views(self):
        image = Image.new("RGB", (110, 140), "white")
        ink = np.zeros((140, 110), bool)
        ink[20:30, 12:90] = ink[35:45, 24:80] = ink[82:107, 47:98] = True
        original = "I'M LATE. FIM WHOA WHO RAM!"
        for last, expected in (("PUT IT DOWN!", "I'M LATE. PUT IT DOWN!"), ("PULL IT DOWN!", "")):
            with patch.object(baberu, "read", side_effect=["I'M LATE."]*2 + ["PUT IT DOWN!", last]):
                self.assertEqual(baberu_retry.separated_blocks(image, ink, original, ASSETS), expected)

    def test_replay_does_not_reinstate_a_rejected_read_or_shift_following_ids(self):
        image = Image.new("RGB", (320, 320), "white")
        entry = dict(box=[10, 10, 84, 105], status="offen", original="AN UNSTABLE SENTENCE.",
                     text_confirmed=True, ocr_local_confirmed=True)
        for extra in ({"baberu_recheck_status": "kein_konsens"}, {}):
            analysis = {"regions": [{**entry, **extra}, {**entry, "original": "Max"}]}
            result, records, _ = page.typeset(image, analysis, ["Ein Fantasiesatz.", "Max"], True, FONTS,
                                               force_text_at_edge=True, transcript=[{"uncertain": not extra}, {}])
            self.assertEqual(result.tobytes(), image.tobytes())
            self.assertEqual([r["status"] for r in records], ["ocr_unsicher", page.UNCHANGED])

    def test_missing_word_positions_recovered_only_with_matching_rows(self):
        image = Image.new("RGB", (300, 360), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(FONTS / "ComicNeue-Bold.ttf"), 18)
        draw.text((105, 118), "ENOUGH", font=font, anchor="mm", fill="black")
        region = ocr.Region((40, 55, 130, 130), np.full((130, 130), 255, np.uint8))
        for last, expected in (("ENOUGH", "offen"), ("THOUGH", "ocr_unsicher")):
            with (patch.object(ocr, "detect", return_value=[region]),
                  patch.object(ocr, "positions", return_value=([], False)),
                  patch.object(baberu, "read", side_effect=["ENOUGH"]*3 + [last])):
                analysis = page.recognize(image, "en", True, "", ASSETS, False, extended=True)
                record, = analysis["regions"]
                self.assertEqual(record["status"], expected)
                if expected == "offen":
                    self.assertEqual(record["glyph_mask"], "rows")
                    result, [entry], _ = page.typeset(image, analysis, ["Genug!"], True, FONTS)
                    self.assertEqual(entry["status"], "übersetzt")
                    self.assertNotEqual(image.tobytes(), result.tobytes())

    def test_overlapping_word_boxes_do_not_erase_either_wall(self):
        source = np.full((380, 300, 3), 255, np.uint8)
        local = source[70:260, 20:140]
        local[:, 9:11] = 0
        local[:, 105:107] = 0
        local[:, 107:] = 83
        for y in (16, 76, 136):
            for x in (11, 35, 60, 85):
                local[y:y+34, x:x+12] = 0
        local[16:19, 96:105] = 0
        record = dict(box=[20, 70, 120, 190], status="offen", text_confirmed=True, detector="koharu",
                      original="WAAA AAAI IIT!", reading=dict(language="en", text="WAAA AAAI IIT!",
                      confidence=0, vertical=False, words=[[1, 0, 130, 65], [12, 72, 92, 40],
                      [14, 132, 87, 42], [67, 74, 69, 108]]))
        for force in (False, True):
            out, [result], _ = page.typeset(Image.fromarray(source), {"regions": [record]}, ["Waaaarte!"],
                                             True, FONTS, force_text_at_edge=force)
            self.assertIn("schrift_getrennt", result["cleanup"])
            edited = np.array(out)[70:260, 20:140]
            np.testing.assert_array_equal(edited[:, :11], local[:, :11])
            np.testing.assert_array_equal(edited[:, 105:], local[:, 105:])
            self.assertFalse(np.array_equal(edited, local))

    def test_tiny_caption_uses_compact_fit_only_when_requested(self):
        image = Image.new("RGB", (240, 240), "white")
        ImageDraw.Draw(image).rectangle((55, 55, 94, 60), fill="black")
        record = dict(box=[50, 50, 50, 16], status="offen", text_confirmed=True, detector="koharu",
                      original="EXAMPLE", reading=dict(language="en", text="EXAMPLE",
                      confidence=0, vertical=False, words=[[5, 5, 40, 6]]))
        with patch.object(ocr, "detect", return_value=[]):
            for force in (False, True):
                out, [result], _ = page.typeset(image, {"regions": [record]}, ["Kampfschrei"],
                                                 True, FONTS, force_text_at_edge=force)
                self.assertEqual(result["status"], "übersetzt" if force else "text_passt_nicht")
                self.assertEqual(out.tobytes() == image.tobytes(), not force)

    def test_white_menu_rows_recover_short_words_without_the_pointer(self):
        image = Image.new("L", (230, 240), 0)
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(FONTS / "ComicNeue-Bold.ttf"), 20)
        for i, label in enumerate(["Jump", "Run", "Leave"]):
            draw.text((58, 60+40*i), label, font=font, fill=255)
        draw.polygon([(32, 63), (43, 69), (32, 75)], fill=255)
        rows = list(outlined_text._white_list(np.asarray(image), 10))
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row.box[0] > 44 for row in rows))
        with patch.object(baberu, "read", return_value="Run"):
            self.assertEqual(outlined_text.read(rows[1], ASSETS), "Run")

    def test_black_letter_cores_remain_separate_from_bright_art(self):
        image = Image.new("RGB", (180, 90), "black")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(FONTS / "ComicNeue-BoldItalic.ttf"), 22)
        for y, line in ((15, "WHERE"), (42, "NEXT")):
            draw.text((30, y), line, font=font, fill="black", stroke_fill="white", stroke_width=2)
        draw.line((140, 0, 140, 90), fill="white", width=4)
        found = dark_lettering.outlined_candidate(np.array(image), (0, 0, *image.size))
        self.assertIsNotNone(found)
        self.assertFalse(found.erase[:, 137:].any())
        self.assertFalse(found.safe[:, 137:].any())
