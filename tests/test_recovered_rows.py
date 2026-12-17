import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from manga_translator import baberu, context, dark_lettering, free_rows, jobs, ocr, page, stacked_text
from manga_translator.desktop import _selection_profile


class RecoveryTests(TestCase):
    def test_colored_rim_protects_connected_art_but_not_text_or_interior_color(self):
        source = np.full((80, 140, 3), 255, np.uint8)
        source[20:40, 35:65] = 0
        self.assertIsNone(page._colored_rim(source))
        source[20:40, 75:80] = (120, 75, 64)
        self.assertIsNone(page._colored_rim(source))
        source[:17, 120:] = (162, 134, 83)
        source[14:18, 123:129] = 90
        rim = page._colored_rim(source)
        self.assertTrue(rim[17, 125])
        self.assertFalse(rim[:, :120].any())

    def test_uniform_dark_outline_clears_fringe_but_rejects_nearby_art(self):
        source = np.full((18, 30, 3), 9, np.uint8)
        erase = np.zeros((18, 30), bool)
        erase[5:13, 8:22] = True
        source[erase] = 255
        source[4, 9:20] = 98
        for y in (3, 4):
            marked = source.copy()
            marked[y, 16] = 212
            before = marked.copy()
            self.assertFalse(dark_lettering._fill_dark_outline(marked, erase))
            np.testing.assert_array_equal(marked, before)
        self.assertTrue(dark_lettering._fill_dark_outline(source, erase))
        self.assertTrue(np.all(source == 9))

    def test_mask_symbol_needs_original_and_negative_to_agree(self):
        image = Image.new("RGB", (96, 32))
        for reads, expected in [(("GO ON", "GO ON"), "GO ON"),
                                (("GO ON", "GO IN"), ""),
                                (("G@ ON",), ""), (("GO IN",), "")]:
            with patch.object(baberu, "read", side_effect=reads):
                self.assertEqual(page._verify_letter(image, "G@ ON", None, dark=True), expected)

    def test_unpadded_correction_requires_stronger_consensus_and_one_change(self):
        image = Image.new("RGB", (136, 42), "white")
        initial = baberu.ReadText("THE FQREST", .3)
        for text, margin, expected in [("THE FOREST", 2., "THE FOREST"),
                                      ("THE FOREST", .1, initial), ("THE FORCES", 3., initial)]:
            with patch.object(baberu, "read", return_value=baberu.ReadText(text, margin)):
                self.assertEqual(page._verify_letter(image, initial, None), expected)

    def test_thin_end_is_counted_but_unaligned_art_is_untouched(self):
        for leading in (True, False):
            gray = np.full((90, 180), 255, np.uint8)
            for x in range(50, 125, 15):
                gray[30:46, x:x+4] = 0
                gray[30:34, x:x+12] = 0
            edge, art = (35, 125) if leading else (125, 35)
            gray[30:46, edge+6] = gray[30, edge:edge+13] = 0
            gray[18:34, art+6] = gray[18, art:art+13] = 0
            [candidate] = free_rows.detect(gray)
            self.assertEqual(candidate.expected_letters, 6)
            x, y, w, h = candidate.box
            self.assertTrue(candidate.erase[30-y, edge-x])
            self.assertFalse(candidate.erase[30-y, art+6-x])
            for text, expected in [("SHORE", ""), ("SHORES", "SHORES")]:
                with patch.object(baberu, "read", return_value=text):
                    self.assertEqual(free_rows.read(candidate, None), expected)

    def test_diagonal_fragments_exclude_sentences_and_aligned_letters(self):
        boxes = [(4, 2, 10, 8), (8, 14, 10, 8), (11, 24, 10, 8)]
        self.assertTrue(page._diagonal_fragments("CRASH", boxes[::-1]))
        self.assertFalse(page._diagonal_fragments("I AM", boxes))
        self.assertFalse(page._diagonal_fragments("LISTENING", boxes))
        self.assertFalse(page._diagonal_fragments("HERE", [(4, y, 10, 8) for y in (2, 14, 24)]))

    def test_short_column_requires_regular_spacing_and_two_clean_reads(self):
        crop = np.full((138, 32), 255, np.uint8)
        for top in (5, 40, 75, 110):
            crop[top:top+23, 8:24] = 0
            crop[top+4:top+19, 12:20] = 255
        found = stacked_text.column(crop)
        self.assertIsNotNone(found)
        for reads, expected in [(("WAIT", "Wait"), "WAIT"), (("WAIT", "WAIF"), None),
                                (("WA!T", "WA!T"), None)]:
            with patch.object(baberu, "read", side_effect=reads):
                self.assertEqual(stacked_text.read(crop, found, Path(".")), expected)
        crop[40:63] = 255
        crop[47:70, 8:24] = 0
        crop[51:66, 12:20] = 255
        self.assertIsNone(stacked_text.column(crop))

    def test_find_missed_column_inside_panel_without_duplicating_known_regions(self):
        gray = np.full((900, 200), 255, np.uint8)
        gray[:, [0, -1]] = gray[[0, -1], :] = 0
        for top in (50, 85, 120, 155):
            gray[top:top+23, 80:98] = 0
            gray[top+4:top+19, 84:94] = 255
        with patch.object(baberu, "read", side_effect=["HOME", "Home"]) as reader:
            result = list(stacked_text.isolated_columns(gray, [], Path(".")))
            self.assertEqual(result, [((75, 46, 28, 136), "HOME")])
            self.assertFalse(list(stacked_text.isolated_columns(gray, [(82, 50, 13, 30)], Path("."))))
            self.assertEqual(reader.call_count, 2)

    def test_isolated_row_beside_contour_requires_original_word_and_preserves_line(self):
        region = ocr.Region((40, 35, 155, 150), np.full((150, 155), 255, np.uint8))
        gray = np.full((960, 720), 255, np.uint8)
        gray[62:146, 150:153] = 0
        for x in range(75, 120, 9):
            gray[95:106, x:x+5] = 0
        with patch.object(baberu, "read", return_value="NORTH"):
            self.assertFalse(page._paired_rows(gray, region, Path("."), True, "SOUTH"))
            (box, text), = page._paired_rows(gray, region, Path("."), True, "NORTH")
        self.assertEqual(text, "NORTH")
        self.assertLess(box[0] + box[2], 150)

    def test_paired_columns_require_a_gutter_stagger_and_two_complete_readings(self):
        region = ocr.Region((40, 35, 155, 120), np.full((120, 155), 255, np.uint8))
        gray = np.full((500, 450), 255, np.uint8)
        for offset, top in [(55, 96), (135, 62)]:
            for y in range(top, top + 44, 15):
                for x in range(offset, offset + 45, 9):
                    gray[y:y+10, x:x+6] = 0
        texts = ["WE FOUND IT", "COME QUICK"]
        for rtl in (True, False):
            with patch.object(baberu, "read", side_effect=[t for t in texts for _ in range(2)]):
                pair = page._paired_rows(gray, region, Path("."), rtl)
                self.assertEqual([text for _, text in pair], texts[::-1] if rtl else texts)
        with patch.object(baberu, "read", side_effect=[texts[0], texts[0], texts[1], "GO QUICK"]):
            self.assertFalse(page._paired_rows(gray, region, Path("."), True))
        gray[:, 130:] = np.roll(gray[:, 130:], 34, axis=0)
        with patch.object(baberu, "read") as read:
            self.assertFalse(page._paired_rows(gray, region, Path("."), True))
            read.assert_not_called()

    def test_caption_needs_two_matching_reads_and_must_preserve_prefix(self):
        gray = np.full((300, 240), 255, np.uint8)
        region = ocr.Region((40, 35, 100, 160), np.full((160, 100), 255, np.uint8))
        for y in (90, 106, 122, 138):
            for x in range(60, 120, 9):
                gray[y:y+11, x:x+6] = 0
        full = "WE ALL WENT TO THE PARK."
        for original, second, result in [
                ("", full, full), ("WE ALL WENT", full, full), ("WE ALL WENT.", full, None),
                ("WE ALL STAYED", full, None), ("", "WE WENT OUT.", None)]:
            with patch.object(baberu, "read", side_effect=[full, second]):
                self.assertEqual(page._retry_plain_rows(gray, region, original, Path(".")), result)

    def test_stacked_read_counts_every_letter_and_preserves_a_rule(self):
        crop = np.full((280, 46), 255, np.uint8)
        crop[:, 0] = 0
        for y in range(8, 270, 34):
            crop[y:y+21, 12:31] = 0
        found = stacked_text.column(crop)
        self.assertIsNotNone(found)
        self.assertFalse(found[2][:, 0].any())
        for first, second, expected in [("COME HOME", "Come home", "COME HOME"),
                                        ("COME HOME", "COME HERE", None), ("COME", "COME", None)]:
            with patch.object(baberu, "read", side_effect=[first, second]):
                self.assertEqual(stacked_text.read(crop, found, Path(".")), expected)
        crop[100:150] = 0
        self.assertIsNone(stacked_text.column(crop))

    def test_free_ink_needs_confirmed_read_and_cannot_replace_known_balloon(self):
        gray = np.full((140, 230), 255, np.uint8)
        for x in range(50, 180, 20):
            gray[53:69, x:x+5] = 0
            gray[53:58, x:x+12] = 0
        found = list(free_rows.detect(gray))
        self.assertEqual(len(found), 1)
        with patch.object(baberu, "read", side_effect=["LET ME GO!", "LET US GO!", "LET HIM GO!"]):
            self.assertFalse(free_rows.read(found[0], Path(".")))
        with patch.object(baberu, "read", side_effect=["LET ME GO!", "LET US GO!", "LET ME GO!"]):
            self.assertEqual(free_rows.read(found[0], Path(".")), "LET ME GO!")
        region = ocr.Region((10, 15, 205, 110), np.full((110, 205), 255, np.uint8))
        with patch.object(baberu, "read") as read:
            self.assertEqual(page._supplement_rows(gray, [region], Path("."), {}, {}), ([region], {}))
            read.assert_not_called()

    def test_short_question_with_broken_local_translation(self):
        analysis = {"language": "en", "regions": [{"status": "offen", "original": "EH?"}]}
        ctx = context.ChapterContext({1: analysis}, jobs.job_settings(), [])
        engine = Mock()
        engine.translate.return_value = ["- H?"]
        self.assertEqual(ctx.translate(engine, 1, analysis)[0], ["Hä?"])

    def test_isolated_question_word_uses_full_question_but_keeps_both_boxes(self):
        analysis = {"language": "en", "regions": [
            {"status": "offen", "panel": 4, "original": item} for item in ("WHO", "IS THAT?!")]}
        ctx = context.ChapterContext({1: analysis}, jobs.job_settings(), [])
        engine = Mock()
        engine.translate.side_effect = [["WHO", "Ist das?!"], ["Wer ist das?!"]]
        self.assertEqual(ctx.translate(engine, 1, analysis)[0], ["Wer", "ist das?!"])

    def test_profile_at_next_stage_keeps_unnumbered_chapter_unordered(self):
        settings = jobs.job_settings(catalog={"provider": "local", "manga": "Eine  Serie"})
        same = [{"options": settings}, {"options": dict(settings, series="local:eine serie")}]
        self.assertEqual(_selection_profile(same), "local:eine serie")
        self.assertIsNone(_selection_profile(same + [{"options": {"series": "different"}}]))
        with TemporaryDirectory() as folder, jobs.Queue(Path(folder) / "q.db") as queue:
            key = jobs.profile_key(settings)
            job = queue.add("abc.cbz", Path(folder) / "abc", settings)
            profile = {"glossary": [{"source": "Home", "target": "Heim"}], "context": [],
                       "font_directory": "letters", "chapter": 100}
            queue.save_series_profile(key, profile)
            queue.refresh_profile(job, settings, "translate")
            self.assertEqual(settings["glossary"], profile["glossary"])
            self.assertNotIn("font_directory", settings)
            queue.refresh_profile(job, settings, "render")
            self.assertEqual(settings["font_directory"], "letters")
            self.assertIsNone(settings["series"])
            self.assertIsNone(settings["chapter"])
            self.assertEqual(json.loads(queue.get(job)["settings"]), settings)
