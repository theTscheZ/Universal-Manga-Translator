"""Regression tests for local chapter translation with fixed physical boxes."""
from unittest import TestCase
from unittest.mock import Mock

from manga_translator import context, jobs
from manga_translator.translation import Bergamot


class LocalSentenceTests(TestCase):
    def setUp(self):
        self.engine = Mock(spec=Bergamot)
        self.chapter = context.ChapterContext({}, jobs.job_settings(), [])
        self.records = [dict(original="Tomorrow we leave", panel=1, box=[12, 21, 107, 17]),
                        dict(original="for the coast.", panel=1, box=[14, 38, 100, 18], emphasis=["coast."])]

    def join(self):
        result = ["one", "two"]
        self.chapter._join_fragments(self.engine, self.records, context.bubble_layout(self.records), result)
        return result

    def test_continuation_retains_emphasis_and_boxes(self):
        self.engine.translate.side_effect = [["Morgen fahren wir an die **Küste**."],
                                             ["Morgen fahren wir **an die Küste**."]]
        self.assertEqual(self.join(), ["Morgen fahren wir", "an die **Küste**."])

    def test_disagreeing_alignment_is_discarded(self):
        self.engine.translate.side_effect = [["Morgen fahren wir ans Meer."],
                                             ["Morgen fahren wir **an die Küste**."]]
        self.assertEqual(self.join(), ["one", "two"])

    def test_unrelated_lines_and_protected_terms_are_skipped(self):
        for change in (dict(panel=2), dict(sound_effect=True), dict(box=[10, 89, 100, 18]),
                       dict(original="For the coast.")):
            original = self.records[1]
            self.records[1] = dict(original, **change)
            self.assertEqual(self.join(), ["one", "two"])
            self.records[1] = original
        self.chapter.settings["glossary"] = [{"source": "coast", "target": "Ufer"}]
        self.assertEqual(self.join(), ["one", "two"])
        self.engine.translate.assert_not_called()

    def test_name_probe_keeps_trailing_infinitive(self):
        self.chapter.settings["glossary"] = [{"source": "Merinda", "target": "Merinda"}]
        self.engine.translate.side_effect = [["Merinda"], ["Ich hoffe, XQZ zu sehen."]]
        self.assertEqual(self.chapter._apply_terms(self.engine, "en", "I hope to see Merinda.",
                         "Ich **hoffe**, Merind zu sehen."), "Ich **hoffe**, Merinda zu sehen.")

    def test_capitals_preserve_emphasis_and_require_identical_lead(self):
        self.engine.translate.side_effect = [["Ziel: **Leise** gehen!"], ["Ort: Leise gehen!"]]
        for expected in ("Ziel: **LEISE** GEHEN!", "Ziel: **WALK** QUIETLY!"):
            self.assertEqual(context._retry_capitalized_clause(
                self.engine, "Goal: WALK QUIETLY!", "Ziel: **WALK** QUIETLY!", ("WALK",)), expected)
