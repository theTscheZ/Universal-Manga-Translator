from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from manga_translator import context, dark_lettering, dialogue, jobs, outlined_text
from manga_translator.translation import Bergamot


class StyleTests(TestCase):
    def test_manual_style_precedes_wiki_without_crossing_chapter_boundary(self):
        manual = "Gesprochenes Deutsch. Unter Freunden ist „du“ normal."
        notes = [
            {"known_by": 1, "source": "wiki", "text": "Friendship and school " * 60},
            {"known_by": 1, "text": manual},
            {"known_by": 2, "text": "Später siezen sich die Figuren."},
        ]
        settings = jobs.job_settings(chapter=1, context=notes, chatgpt_model="test")
        chapter = context.ChapterContext({}, settings, [])
        sources = chapter.model_context(1, "en", ["Friendship and school"])["source_notes"]
        self.assertEqual(sources[0], {"style": True, "source": "", "text": manual})
        self.assertEqual(sources[1]["source"], "wiki")
        self.assertLessEqual(sum(len(s["text"]) for s in sources), 450)
        self.assertEqual(chapter.informal_dialogue, True)
        self.assertEqual(dialogue.prefers_informal(dict(settings, chapter=None)), False)
        self.assertEqual(dialogue.prefers_informal(dict(settings, chapter=2)), False)

    def test_wiki_cannot_trigger_local_register_change(self):
        note = {"known_by": 1, "source": "wiki", "text": "Duzen. Gesprochenes Deutsch."}
        self.assertEqual(dialogue.prefers_informal(dict(chapter=1, context=[note])), False)

    def test_whole_clause_retry_preserves_glossary_and_punctuation(self):
        settings = jobs.job_settings(chapter=1, context=[{"known_by": 1, "text": "Freunde duzen sich."}],
                                     glossary=[{"source": "tower", "target": "Wachturm"}])
        chapter = context.ChapterContext({}, settings, [])
        engine = Mock(spec=Bergamot)
        engine.translate.side_effect = [
            ["Du bist hier.", "Sehen Sie den Turm?!"],
            ["Hey Kumpel, siehst du den Turm?", "Alter, siehst du die Stadt?"],
            ["Turm"],
        ]
        analysis = {"language": "en", "regions": [
            {"status": "offen", "original": text, "panel": 1} for text in ("You are here.", "See the tower?!")]}
        self.assertEqual(chapter.translate(engine, 1, analysis)[0], ["Du bist hier.", "Siehst du den Wachturm?!"])
        self.assertEqual(analysis["regions"][1]["original"], "See the tower?!")

    def test_no_retry_for_titles_third_person_or_no_peer_cue(self):
        engine = Mock()
        for source, german, nearby in [
                ("Are you well, sir?", "Geht es Ihnen gut, Sir?", ["Kommst du?"]),
                ("They are fine.", "Sie sind in Ordnung.", ["Kommst du?"]),
                ("Do you see it?", "Sehen Sie es?", []),
                ("Do you all know it?", "Kennen Sie es alle?", ["Kommst du?"])]:
            self.assertEqual(dialogue.refine(engine, source, german, nearby), german)
        engine.translate.assert_not_called()

    def test_missing_negation_number_or_introduced_salutation_is_rejected(self):
        for alternative in ["Nimm 3 Karten.", "Nimm nicht 4 Karten.", "Hey, nimm nicht 3 Karten."]:
            self.assertFalse(dialogue._consistent("Nehmen Sie nicht 3 Karten.", alternative))

    def test_style_does_not_rewrite_idioms_or_interjections(self):
        engine = Mock()
        for source in ("Hold up!", "Finish your tea!", "Don't huh me!", "What to do now?"):
            self.assertEqual(dialogue.refine(engine, source, "Modellantwort", ["Du?"]), "Modellantwort")
        engine.translate.assert_not_called()

    def test_no_change_when_multi_sentence_retry_fails(self):
        engine = Mock()
        engine.translate.return_value = ["Hallo!", "Wie geht es Ihnen?"]
        original = "Hi! Wie geht es Ihnen?"
        self.assertEqual(dialogue.refine(engine, "Hi! How are you?", original, ["Du?"]), original)

    def test_echo_can_cross_panels_only_with_matching_predicate_and_pronoun(self):
        chapter = context.ChapterContext({}, jobs.job_settings(
            chapter=1, context=[{"known_by": 1, "text": "Freunde duzen sich."}]), [])
        records = [{"original": text, "panel": panel} for panel, text in
                   [(1, "She was really"), (1, "worried about me."), (2, "Worried about you?")]]
        for phrase, result in [("um dich besorgt?", "Um dich besorgt?"),
                               ("um mich froh?", "Über dich?")]:
            engine = Mock(spec=Bergamot)
            engine.translate.side_effect = [["Sie war **wirklich** um mich besorgt."],
                                            ["Sie war **wirklich** " + phrase]]
            answer = ["Sie war wirklich", "Besorgt.", "Über dich?"]
            chapter._join_fragments(engine, records, context.bubble_layout(records), answer)
            self.assertEqual(answer, ["Sie war wirklich", "um mich besorgt.", result])


class SmallLetteringTests(TestCase):
    def test_white_fill_preserves_nearby_ink(self):
        source = np.full((60, 100, 3), 255, np.uint8)
        source[:, 80:87] = 0
        erase = np.zeros(source.shape[:2], dtype=bool)
        erase[12:46, 15:80] = True
        source[erase] = 10
        dark_lettering._restore_screen(source, erase, 16)
        self.assertTrue((source[erase] == 255).all())
        self.assertTrue((source[:, 80:87] == 0).all())

    def test_small_tilted_label_needs_two_matching_readings(self):
        gray = np.full((90, 180), 255, np.uint8)
        for i in range(5):
            x, y = 30+8*i, 25+2*i
            gray[y:y+9, x:x+2] = 0
            gray[y:y+2, x:x+7] = 0
        candidate, = outlined_text._small_slanted(gray, [])
        self.assertGreater(candidate.angle, 8)
        self.assertFalse(list(outlined_text._small_slanted(gray, [candidate])))
        with patch.object(outlined_text.baberu, "read", side_effect=["HELLO", "HELLO", "HELLO", "HALL"]):
            self.assertEqual(outlined_text.read(candidate, None), "HELLO")
            self.assertFalse(outlined_text.read(candidate, None))
