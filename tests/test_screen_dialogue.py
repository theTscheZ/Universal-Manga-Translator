"""Separate text on a light screen only with a clear halo and agreement."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from manga_translator import screen_dialogue


class ScreenDialogueTests(TestCase):
    def setUp(self):
        self.gray = np.full((260, 145), 255, np.uint8)
        self.gray[::5, :20:3] = 90
        for y in (35, 122, 141, 160, 179):
            for x in range(40, 100, 10):
                self.gray[y:y+12, x:x+2] = 0
                self.gray[y:y+2, x:x+7] = 0
                self.gray[y+5:y+7, x:x+6] = 0
        self.box = [0, 0, 145, 260]

    def test_two_groups_with_matching_pitch(self):
        groups = screen_dialogue.groups(self.gray, self.box)
        self.assertEqual([len(g.rows) for g in groups], [1, 4])
        self.assertTrue(all(np.all(g.erase[g.ink]) for g in groups))

    def test_intersecting_stroke_blocks_pair(self):
        self.gray[145:147, :] = 0
        self.assertFalse(screen_dialogue.groups(self.gray, self.box))

    def test_dispute_or_sound_effect_keeps_parent(self):
        rgb = np.repeat(self.gray[..., None], 3, axis=2)
        for sound, agree in ((False, False), (True, True), (False, True)):
            records = [dict(reader="baberu", box=self.box, status="ocr_unsicher", sound_effect=sound)]
            long = "Please wait here for us."
            responses = [("Oh no!", "Oh no!"), (long, long if agree else "Please wait here for me.")]
            with patch.object(screen_dialogue.art_caption, "reads", side_effect=responses):
                screen_dialogue.recover(self.gray, rgb, records, None)
            self.assertEqual(len(records), 2 if agree and not sound else 1)
