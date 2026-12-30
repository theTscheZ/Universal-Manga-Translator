"""Speech split between an interjection and a line, and joined balloon interiors."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

from manga_translator import context, ocr, plain_dialogue, render


class BalloonTests(TestCase):
    def test_short_prefix_needs_shared_paper_and_independent_reading(self):
        image = np.full((112, 200, 3), 255, np.uint8)
        for left, top, count in [(80, 22, 4), (30, 65, 14)]:
            for x in range(left, left+count*10, 10):
                image[top:top+22, x:x+6] = 0
        row = dict(box=[10, 56, 180, 48], status="offen", detector="koharu", text_confirmed=True,
                   original="Come here!", reading={"text": "Come here!"})
        with patch.object(plain_dialogue, "_witness", return_value=["HEY!", "Come here!"]), patch.object(
                plain_dialogue.baberu, "read", return_value="HEY!") as reader:
            def recover():
                plain_dialogue._leading_shout(image, [row], row, Path("."), None)
            image[50:52] = 0
            recover()
            reader.assert_not_called()
            image[50:52] = 255
            reader.return_value = "WHY!"
            recover()
            self.assertEqual(row["original"], "Come here!")
            reader.return_value = "HEY!"
            recover()
            self.assertEqual(row["original"], "HEY! Come here!")
            self.assertNotIn("reading", row)

    def test_colored_area_and_tail_are_excluded_from_both_lobes(self):
        source = np.full((180, 220, 3), (255, 215, 187), np.uint8)
        for y in (50, 130):
            cv2.ellipse(source, (144, y), (70, 46), 0, 0, 360, (255,255,255), -1)
        source[48:52, :90] = 255
        words = [(114, 28, 62, 18), (101, 53, 86, 18), (90, 120, 110, 18)]
        for x,y,w,h in words:
            source[y:y+h, x:x+w:4] = 0
        reading = Mock(vertical=False, words=words)
        mask, boxes = render._paper_layout(source, np.full(source.shape[:2], 255, np.uint8), reading)
        self.assertFalse(mask[:, :60].any())
        self.assertEqual(len(boxes), 2)
        self.assertTrue(70 < boxes[0][3] < 120)
        self.assertEqual(boxes[0][3], boxes[1][1])

    def test_bergamot_repetition_only_removed_when_confirmed(self):
        engine = Mock()
        engine.translate.return_value = ["Oh ja"]
        self.assertEqual(context._short_dialogue(engine, "Oh yes!", "Oh **ja! Ja!**", False), "Oh **ja!**")
        self.assertEqual(context._short_dialogue(engine, "Oh yes! Yes!", "Oh ja! Ja!", False), "Oh ja! Ja!")
        engine.translate.return_value = ["Los"]
        self.assertEqual(context._short_dialogue(engine, "Run!", "Lauf! Los!", False), "Lauf! Los!")

    def test_article_stammer_uses_translated_initial(self):
        engine = Mock()
        engine.translate.return_value = ["Ein Geist!"]
        self.assertEqual(context._short_dialogue(engine, "A... A ghost!", "A... Ein Geist!", True),
                         "E... Ein Geist!")
