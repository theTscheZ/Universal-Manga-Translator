import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from manga_translator import baberu, context, free_rows, jobs, ocr, page, stacked_text
from manga_translator.desktop import _selection_profile


class RecoveryTests(TestCase):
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
