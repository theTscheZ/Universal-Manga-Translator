"""Recognized, translated and inserted text are separate outcomes."""

from unittest import TestCase

from manga_translator.desktop_service import text_stage_status
from manga_translator.page import _german_text
from manga_translator.replay import _restore_rendered_draft
from json import dumps


class TextStatusTests(TestCase):
    def test_capture_reason_and_not_mislabel_translation_as_inserted(self):
        self.assertIn("Buchstabenpositionen fehlen", text_stage_status(
            {"status": "ocr_unsicher", "position_warning": "safe geometry missing"}, {}, ""))
        self.assertIn("noch nicht im Bild", text_stage_status({"status": "offen"}, {}, "Ich warte."))
        self.assertIn("Rand nicht sicher trennbar", text_stage_status({"status": "offen"},
                                                                     {"status": "tinte_am_rand"}, "Da!"))
        self.assertEqual(text_stage_status({"status": "offen"}, {"status": "übersetzt"}, "Da!"), "Im Bild eingesetzt")

    def test_no_typeset_unreadable_placeholder(self):
        self.assertEqual(_german_text(" [unleserlich] "), ("", False))
        self.assertEqual(_german_text("Ich bin hier."), ("Ich bin hier.", False))

    def test_legacy_reuse_checks_geometry_and_original_not_only_index(self):
        proposal = {"status": "offen", "original": "COME ON!", "box": [1, 2, 30, 40]}
        final = {**proposal, "status": "text_passt_nicht", "german": "Na los!"}
        row = dict(analysis=dumps({"language": "en", "regions": [proposal]}),
                   result=dumps({"language": "en", "regions": [final]}))
        self.assertEqual(_restore_rendered_draft(row, {})["translations"], ["Na los!"])
        final["box"] = [5, 2, 30, 40]
        row["result"] = dumps({"language": "en", "regions": [final]})
        self.assertIsNone(_restore_rendered_draft(row, {}))
