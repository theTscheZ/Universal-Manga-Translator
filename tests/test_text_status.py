"""Recognized, translated and inserted text are separate outcomes."""

from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image

from manga_translator.desktop_service import text_stage_status
from manga_translator import ocr, page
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
        self.assertEqual(text_stage_status({"status": "offen"},
                                           {"status": "übersetzt", "cleanup": "telea+rand_geclippt"}, "Da!"),
                         "Im Bild eingesetzt · Rand beschnitten")

    def test_incomplete_bubble_explains_why_whole_original_remains(self):
        region = {"status": "ocr_unsicher", "reason": "Buchstabe am Rand nicht vollständig lokalisierbar",
                  "position_warning": "Text bleibt vollständig im Original"}
        self.assertIn("Original vollständig belassen", text_stage_status(region, {}, ""))

    def test_no_typeset_unreadable_placeholder(self):
        self.assertEqual(_german_text(" [unleserlich] "), ("", False))
        self.assertEqual(_german_text("Ich bin hier."), ("Ich bin hier.", False))

    def test_typesetter_only_allows_rim_clipping_for_confirmed_text(self):
        image = Image.new("RGB", (110, 75), "white")
        region = ocr.Region((5, 5, 100, 65), np.full((65, 100), 255, np.uint8))
        proposal = {"status": "offen", "original": "Go away!", "box": region.box,
                    "reading": dict(language="en", text="Go away!", confidence=90,
                                    words=[(5, 15, 20, 10)], vertical=False)}
        with (patch.object(ocr, "detect", return_value=[region]),
              patch.object(page.render, "replace", return_value=("übersetzt", "Regular", "flach")) as render):
            for confirmed in (False, True):
                analysis = {"regions": [{**proposal, "text_confirmed": confirmed}]}
                page.typeset(image, analysis, ["Geh weg!"], True, None)
                self.assertIs(render.call_args.kwargs["allow_rim_clip"], confirmed)

    def test_legacy_reuse_checks_geometry_and_original_not_only_index(self):
        proposal = {"status": "offen", "original": "COME ON!", "box": [1, 2, 30, 40]}
        final = {**proposal, "status": "text_passt_nicht", "german": "Na los!"}
        row = dict(analysis=dumps({"language": "en", "regions": [proposal]}),
                   result=dumps({"language": "en", "regions": [final]}))
        self.assertEqual(_restore_rendered_draft(row, {})["translations"], ["Na los!"])
        final["box"] = [5, 2, 30, 40]
        row["result"] = dumps({"language": "en", "regions": [final]})
        self.assertIsNone(_restore_rendered_draft(row, {}))
