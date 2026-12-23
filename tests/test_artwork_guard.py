"""Regression cases for panel-sized masks, lettering and short exclamations."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import bubble_lettering, dark_lettering, ocr, page, render


ASSETS = Path(__file__).resolve().parents[1] / ".assets"


class ArtworkGuardTests(TestCase):
    def test_matching_stem_widths_share_density_but_keep_local_slant(self):
        first = ([.16]*9, [0.]*9, [.32]*9)
        second = ([.16]*6, [.2]*6, [.35]*6)
        heavy = ([.22]*6, [0.]*6, [.37]*6)
        for a, b, expected in ((first, second, "Regular"), (second, first, "Italic"),
                               (second, heavy, "BoldItalic")):
            with patch.object(render, "_strokes", side_effect=[a, b]):
                style, _ = render.dialogue_fonts(None, [], ASSETS / "fonts", None, sibling_ink=True)
                self.assertEqual(style, expected)

    def test_broken_outline_keeps_sparse_art_across_the_wall(self):
        gray = np.full((120, 150), 255, np.uint8)
        mask = np.full_like(gray, 255)
        mask[:, 53:55] = 0
        mask[35, 53:55] = 255
        region = ocr.Region((0, 0, 150, 120), mask, extra_outline=True)
        words = [(38, 20, 84, 13), (78, 42, 44, 13), (78, 64, 44, 13)]
        for _, y, _, h in words:
            gray[y:y+h, 78:122:3] = 0
        gray[20:32, 40:42] = 0
        reading = ocr.Reading("en", "SEE YOU SOON", 0., words, False)
        inside = page._dialogue_interior(gray, region, reading)
        self.assertFalse(inside.mask[:, :53].any())
        self.assertTrue(inside.mask[30, 80])
        self.assertTrue(region.mask[30, 40])
        gray[40:80, 10:50:3] = 0
        self.assertIs(page._dialogue_interior(gray, region, reading), region)

    def test_multiple_boxes_on_art_only_are_not_valid_word_positions(self):
        ink = np.zeros((60, 100), bool)
        ink[10:20, 10:50] = True
        stray = np.zeros_like(ink)
        stray[:, 90:] = True
        boxes = [(10, 10, 40, 10), (90, 15, 10, 20)]
        self.assertFalse(page._unplaced_strokes(ink, stray, boxes))
        self.assertFalse(page._unplaced_strokes(ink, stray, boxes + [(40, 10, 60, 10)]))
        self.assertTrue(page._unplaced_strokes(ink, stray, boxes + [(92, 40, 8, 15)]))

    def test_local_italics_keep_multiple_spans_and_existing_bold(self):
        source = "MARTHA VISITS LONDON AND MEETS ROBERT".split()
        reading = ocr.Reading("en", " ".join(source), 0., [(10*i, 0, 9, 12) for i in range(6)],
                              False, source)
        gray = np.full((12, 60), 255, np.uint8)
        slopes = [(None, [s]*6) for s in (0, .2, 0, 0, 0, .2)]
        with patch.object(render, "_strokes", side_effect=slopes):
            words, _ = render._local_italics(gray, reading, render._words(
                "Martha **besucht** London und trifft Robert"), (), ASSETS / "fonts", None)
        self.assertEqual([style for _, style in words], [0, 3, 0, 0, 0, 2])
        for text in ("Martha besucht heute London", "London besucht Martha", "Martha besucht London besucht"):
            spans = list(render._aligned_spans(source, text.split()))
            self.assertFalse(any(1 in src for src, _ in spans))

    def test_projection_checks_direction_of_weak_stem_slant(self):
        y, x = np.indices((24, 80))
        for offset, expected in ((-1, True), (0, False), (1, False)):
            patch = np.where((x-offset*(y//5)) % 10 < 2, 0, 255).astype(np.uint8)
            self.assertEqual(render._slanted_stems(patch), expected)

    def test_caption_reconstructs_screen_but_rejects_nonrepeating_art(self):
        y, x = np.indices((180, 320))
        paper = np.where((x+2*y) % 7 < 2, 121, 161).astype(np.uint8)
        image = Image.fromarray(paper).convert("RGB")
        font = ImageFont.truetype(str(ASSETS / "fonts" / "ComicNeue-Bold.ttf"), 29)
        ImageDraw.Draw(image).multiline_text((160, 90), "UNDER THE\nBRIDGE", font=font,
                                            anchor="mm", align="center", fill="black",
                                            stroke_width=3, stroke_fill="white")
        rgb = np.array(image)
        box = (53, 45, 214, 90)
        caption = dark_lettering.caption_candidate(rgb, box)
        self.assertIsNotNone(caption)
        self.assertIsNotNone(caption.screen_tile)
        restored = rgb.copy()
        with patch.object(render, "_draw_lines"):
            result = dark_lettering.replace(restored, caption, "Am Fluss", ASSETS / "fonts")
        self.assertEqual(result[0], "übersetzt")
        self.assertTrue(np.all(restored == paper[..., None]))
        rgb[90, 60:87] = 132
        self.assertIsNone(dark_lettering.caption_candidate(rgb, box))

    def test_unmarked_italic_word_can_move_but_must_be_unique(self):
        fonts = ASSETS / "fonts"
        image = Image.new("L", (400, 100), 255)
        draw = ImageDraw.Draw(image)
        boxes = []
        tokens = ["MELISSA", "PLEASE", "LISTEN"]
        for i, token in enumerate(tokens):
            font = ImageFont.truetype(str(fonts / ("ComicNeue-Italic.ttf" if not i else "ComicNeue-Regular.ttf")), 25)
            pos = (5 + 130*i, 10)
            draw.text(pos, token, font=font, fill=0)
            l, t, r, b = draw.textbbox(pos, token, font=font)
            boxes.append((l, t, r-l, b-t))
        reading = ocr.Reading("en", " ".join(tokens), 0, boxes, False, tokens)
        for text, expected in [("Hör **zu**, Melissa!", [0, 1, 2]),
                               ("Melissa, hör zu, Melissa!", [0, 0, 0, 0])]:
            words, _ = render._local_italics(np.asarray(image), reading, render._words(text), (), fonts, None)
            self.assertEqual([style for _, style in words], expected)

    def test_caption_needs_every_word_and_plain_surroundings(self):
        image = Image.new("RGB", (380, 240), "#888888")
        font = ImageFont.truetype(str(ASSETS / "fonts" / "ComicNeue-Bold.ttf"), 29)
        ImageDraw.Draw(image).multiline_text((190, 120), "OVER THE\nMOUNTAIN", font=font,
                                            anchor="mm", align="center", fill="black",
                                            stroke_width=3, stroke_fill="white")
        gray = np.asarray(image.convert("L"))
        parts = sorted(ocr.detect(gray, True, True), key=lambda r: (r.box[1], r.box[0]))
        self.assertEqual(len(parts), 3)
        samples = [(1, r, None, None, None, t) for r, t in zip(parts, ["OVER", "THE", "MOUNTAIN"])]
        for text, expected in [("OVER THE MOUNTAIN", "offen"), ("OVER MOUNTAIN", "ocr_unsicher")]:
            with patch.object(dark_lettering, "read", return_value=text):
                group = page._joined_captions(np.asarray(image), gray, samples, ASSETS)
            self.assertEqual(len(group), 3)
            self.assertEqual([r["status"] for r in group.values() if r], [expected])
        ImageDraw.Draw(image).line((130, 120, 250, 120), fill="black", width=2)
        self.assertIsNone(dark_lettering.caption_candidate(np.asarray(image), (100, 75, 180, 90)))

    def test_glyph_cleanup_preserves_warm_paper(self):
        paper = (252, 252, 248)
        rgb = np.full((90, 150, 3), paper, np.uint8)
        region = ocr.Region((0, 0, 150, 90), np.full((90, 150), 255, np.uint8))
        ink = np.zeros((90, 150), bool)
        ink[35:48, 25:125] = True
        rgb[ink] = 0
        rgb[34, 30] = (244, 244, 240)
        rgb[34, 31] = (211, 245, 246)
        rgb[30, 30] = (244, 244, 240)
        found = bubble_lettering.Candidate(ink, ink, np.ones_like(ink, np.uint8), 13)
        result = bubble_lettering.replace(rgb, region, found, "Ja", ASSETS / "fonts")
        self.assertEqual(result[0], "übersetzt")
        self.assertTrue(np.all(rgb[35:48, 25:40] == paper))
        self.assertTupleEqual(tuple(rgb[34, 30]), paper)
        self.assertTupleEqual(tuple(rgb[34, 31]), (211, 245, 246))
        self.assertTupleEqual(tuple(rgb[30, 30]), (244, 244, 240))

    def test_tight_extra_outline_respects_effect_toggle_and_nearby_text(self):
        image = Image.new("RGB", (380, 240), "gray")
        draw = ImageDraw.Draw(image)
        draw.rectangle((80, 90, 179, 119), fill="white")
        for x in range(84, 175, 16):
            draw.rectangle((x, 94, x+6, 115), fill="black")
        mask = np.full((30, 100), 255, np.uint8)
        region = ocr.Region((80, 90, 100, 30), mask, extra_outline=True)
        self.assertIsNotNone(page._tight_lettering(region, np.asarray(image.convert("L"))))
        for text, enabled, adjacent, status in [
                ("WHOOSH!", False, False, "soundeffekt"),
                ("WHOOSH!", True, False, "offen"),
                ("WORDS", False, True, "ocr_unsicher")]:
            with (patch.object(ocr, "detect", return_value=[region]),
                  patch.object(page.baberu, "read", return_value=text),
                  patch.object(page.free_rows, "adjacent_lettering", return_value=adjacent),
                  patch.object(ocr, "positions", return_value=([(4, 4, 88, 22)], False))):
                result = page.recognize(image, "en", True, None, ASSETS, enabled, extended=True)
            self.assertEqual(result["regions"][0]["status"], status)

    def test_only_a_uniquely_delimited_slanted_phrase_gets_local_italics(self):
        fonts = ASSETS / "fonts"
        image = Image.new("L", (400, 100), 255)
        draw = ImageDraw.Draw(image)
        boxes = []
        tokens = ["(LOOK", "AGAIN)", "HIDDEN", "DOOR."]
        for i, token in enumerate(tokens):
            style = "Italic" if i < 2 else "Regular"
            font = ImageFont.truetype(str(fonts / f"ComicNeue-{style}.ttf"), 23)
            pos = (5 + i%2*160, 5 + i//2*40)
            draw.text(pos, token, font=font, fill=0)
            l, t, r, b = draw.textbbox(pos, token, font=font)
            boxes.append((l, t, r-l, b-t))
        reading = ocr.Reading("en", " ".join(tokens), 0, boxes, False, tokens)
        paths = (fonts / "ComicNeue-Regular.ttf", fonts / "ComicNeue-Bold.ttf")
        for text, expected in [("(Sieh **nach**) am **Tor**.", [2, 3, 0, 1]),
                               ("Sieh nach am Tor.", [0]*4),
                               ("(Sieh nach) (am Tor).", [0]*4)]:
            words, selected = render._local_italics(np.asarray(image), reading, render._words(text),
                                                     paths, fonts, None)
            self.assertEqual([style for _, style in words], expected)
            self.assertEqual(len(selected), 4 if max(expected) >= 2 else 2)

    def test_small_dialogue_preserves_weight_and_slant(self):
        fonts = ASSETS / "fonts"
        for style in ("Regular", "Italic", "Bold", "BoldItalic"):
            with self.subTest(style=style):
                image = Image.new("L", (600, 50), 255)
                font = ImageFont.truetype(str(fonts / f"ComicNeue-{style}.ttf"), 22)
                ImageDraw.Draw(image).text((5, 5), "TRAVEL THROUGH THE MOUNTAINS", font=font, fill=0)
                ink = np.asarray(image) < 155
                self.assertEqual(render.dialogue_fonts(ink, [], fonts, None)[0], style)
                mixed = [("ONLY", True), ("THIS", False)]
                self.assertFalse(render.dialogue_fonts(ink, mixed, fonts, None)[0].startswith("Bold"))

    def test_short_cries_keep_pixels_even_on_replay(self):
        image = Image.new("RGB", (200, 200), "white")
        image.putpixel((40, 35), (0, 0, 0))
        for original, german, expected in (
                ("DA!", "**Da!**", page.UNCHANGED),
                ("DABJ----", "Dabj.", page.UNCHANGED),
                ("DABU", "Dabj.", "kurztext_unsicher"),
                ("G Y A A A A H H H", "Gyaaaahhh!", page.UNCHANGED)):
            proposal = dict(status="offen", box=[10, 10, 90, 90], original=original)
            output, [record], _ = page.typeset(image, {"regions": [proposal]}, [german], True, None)
            self.assertEqual(record["status"], expected)
            self.assertEqual(output.tobytes(), image.tobytes())
        self.assertTrue(ocr.vocalization("G Y A A A A H H H"))
        self.assertFalse(ocr.vocalization("NOOO! STOP!"))
        self.assertFalse(page.suspect_short_edit("MAN", "Mann"))

    def test_panel_guard_also_applies_to_saved_proposals(self):
        image = Image.new("RGB", (820, 1200), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((50, 70, 760, 420), outline="black", width=4)
        draw.ellipse((520, 160, 690, 300), outline="black", width=3)
        proposal = dict(status="offen", box=[54, 74, 703, 343], original="Hey!", text_confirmed=True)
        for probe in (False, True):
            output, [record], _ = page.typeset(image, {"regions": [proposal]}, ["Hallo!"], True,
                                               None, dry_run=probe, force_text_at_edge=True)
            self.assertEqual(record["status"], "bildbereich_unsicher")
            self.assertEqual(output.tobytes(), image.tobytes())

    def test_position_follows_original_in_asymmetric_space(self):
        gray = np.full((220, 180), 255, dtype=np.uint8)
        gray[35:48, 22:66] = 0
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        region = ocr.Region((0, 0, 180, 220), np.full_like(gray, 255))
        reading = ocr.Reading("en", "Wait!", 99, [(22, 35, 44, 13)], False)
        result = render.replace(rgb, gray, region, reading, "Halt!", ASSETS / "fonts")
        self.assertEqual(result[0], "übersetzt")
        self.assertTrue(np.any(rgb[:80, :95] < 128))
        self.assertTrue(np.all(rgb[80:] == 255))
        self.assertTrue(np.all(rgb[:, 95:] == 255))

    def test_confirmed_rows_preserve_colored_art_at_the_detector_edge(self):
        image = Image.new("RGB", (300, 155), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(str(ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf"), 26)
        draw.text((61, 49), "KEEP IT HERE", font=font, fill="black")
        draw.text((98, 77), "FOR NOW.", font=font, fill="black")
        draw.rectangle((205, 80, 268, 89), fill=(255, 244, 198))
        proposal = dict(status="offen", box=[35, 35, 230, 78], original="KEEP IT HERE FOR NOW.",
                        detector="koharu", glyph_mask="rows", text_confirmed=True)
        output, [record], _ = page.typeset(image, {"regions": [proposal]}, ["Lass es erst einmal hier."],
                                           False, ASSETS / "fonts", force_text_at_edge=True)
        self.assertEqual(record["status"], "übersetzt")
        self.assertEqual(output.crop((205, 80, 269, 90)).tobytes(), image.crop((205, 80, 269, 90)).tobytes())

    def test_isolated_lettering_on_white_and_black(self):
        image = Image.new("RGB", (820, 1200), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((40, 380, 780, 770), fill="black")
        font = ImageFont.truetype(str(ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf"), 26)
        draw.text((220, 125), "JUST WAIT!", font=font, anchor="mm", fill="black")
        draw.rectangle((40, 50, 780, 355), outline="black", width=3)
        draw.ellipse((535, 110, 680, 255), outline="black", width=4)
        for i, line in enumerate(("WHY ARE", "YOU HERE?")):
            draw.text((235, 510 + i*32), line, anchor="mm", font=font, fill="black",
                      stroke_width=2, stroke_fill="white")
        draw.text((610, 510), "GO AWAY!", font=font, anchor="mm", fill="white")
        def read(crop, assets):
            if crop.height > 55:
                return "WHY ARE YOU HERE?"
            return "GO AWAY!" if crop.width < 155 else "JUST WAIT!"

        with patch.object(page.baberu, "read", side_effect=read):
            analysis = page.recognize(image, "en", True, "", ASSETS, False, extended=True)
        mapping = {"JUST WAIT!": "Warte!", "WHY ARE YOU HERE?": "Was willst du?", "GO AWAY!": "Hau ab!"}
        sources = [r["original"] for r in analysis["regions"] if r["status"] == "offen"]
        self.assertCountEqual(sources, mapping)
        output, records, _ = page.typeset(image, analysis, [mapping[s] for s in sources], True, ASSETS / "fonts")
        self.assertEqual(sum(r.get("cleanup") == "isolierte_schrift" for r in records), 3)
        np.testing.assert_array_equal(np.asarray(output)[:380, 310:], np.asarray(image)[:380, 310:])

    def test_tall_dialogue_near_border_keeps_all_rows_in_preview(self):
        image = Image.new("RGB", (480, 700), "white")
        draw = ImageDraw.Draw(image)
        draw.line((34, 0, 34, 270), fill="black", width=2)
        font = ImageFont.truetype(str(ASSETS / "fonts" / "ComicNeue-BoldItalic.ttf"), 20)
        lines = ["WANT", "ME TO", "MAKE", "YOU", "INTO", "A WAX", "DOLL?!"]
        for index, line in enumerate(lines):
            draw.text((72, 45 + index * 25), line, font=font, anchor="mm", fill="black")
        for reply, status in (("", "ocr_unsicher"), (" ".join(lines), "offen")):
            with patch.object(page.baberu, "read", return_value=reply):
                analysis = page.recognize(image, "en", True, "", ASSETS, False,
                                          extended=True, diagnostics=True)
            [record] = analysis["regions"]
            self.assertEqual(record["status"], status)
            x, y, w, h = record["box"]
            self.assertGreater(x, 35)
            self.assertLess(y, 40)
            self.assertGreater(y + h, 200)

    def test_rescue_checks_inverted_lines_against_full_block(self):
        image = Image.new("RGB", (110, 75), "black")
        draw = ImageDraw.Draw(image)
        for y in (10, 40):
            draw.rectangle((20, y, 85, y+10), fill="white")
        for ending, expected in (("HERE", "WAIT HERE"), ("THERE", None)):
            answers = ["WAIT HERE", "WATT HERE", "WAIT", ending]
            with patch.object(page.baberu, "read", side_effect=answers) as reader:
                self.assertEqual(page.baberu_retry.rescue(image, ASSETS), expected)
                self.assertEqual(reader.call_count, 4)
                self.assertEqual(reader.call_args_list[0].args[0].getpixel((0, 0)), (255, 255, 255))
