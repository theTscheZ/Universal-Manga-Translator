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

    def test_slant_uses_direction_of_stems(self):
        found = screen_dialogue.groups(self.gray, self.box)[0]
        self.assertFalse(screen_dialogue._leans_right(found))
        found.ink[:] = False
        for y in range(12):
            for x in range(10, 54, 9):
                start = x - y//5
                found.ink[y+5, start:start+2] = True
        self.assertTrue(screen_dialogue._leans_right(found))
        found.ink[:] = found.ink[:, ::-1]
        self.assertFalse(screen_dialogue._leans_right(found))

    def test_growth_requires_clear_background_and_keeps_width(self):
        found = screen_dialogue.groups(self.gray, self.box)[0]
        found.erase[:] = True
        found.protected[:] = False
        def draw(canvas, lines, color):
            canvas.rectangle((15, 9, 40, 16), fill=color)
        with patch.object(screen_dialogue.render, "_draw_lines", draw):
            layer = screen_dialogue._lettering(found, [None])
            self.assertEqual(layer.getbbox(), (15, 8, 41, 18))
            found.protected[8, 27] = True
            self.assertEqual(screen_dialogue._lettering(found, [None]).getbbox(), (15, 9, 41, 17))
            found.protected[:] = False
            found.erase[8, :] = False
            self.assertEqual(screen_dialogue._lettering(found, [None]).getbbox(), (15, 9, 41, 17))
