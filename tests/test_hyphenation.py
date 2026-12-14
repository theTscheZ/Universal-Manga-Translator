"""German line-breaking must not grant the renderer permission to alter artwork."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from manga_translator import ocr, render


FONTS = Path(__file__).resolve().parents[1] / ".assets" / "fonts"
PATHS = (FONTS / "ComicNeue-Regular.ttf", FONTS / "ComicNeue-Bold.ttf")


class GermanHyphenationTests(TestCase):
    def setUp(self):
        if render._german_hyphenator() is None:
            self.skipTest("Pyphen is installed by project setup.")

    def test_dictionary_offsets_do_not_change_spelling_or_emphasis(self):
        word = "Verteidigungsstellung!"
        self.assertIn((len("Verteidigungs"), "-"), render._word_breaks(word))
        self.assertFalse(render._word_breaks("A4-E99-Nummer"))
        self.assertEqual(render.plain_text(f"**{word}**"), word)
        words = [(word, True)]
        layout = render._layout(words, np.full((99, 85), 255, np.uint8), PATHS, 24, 12)
        self.assertEqual("".join(line[0][0].removesuffix("-") for line, _, _ in layout), word)
        self.assertTrue(all(line[0][2].path == str(PATHS[1]) for line, _, _ in layout))
        self.assertTrue(any(line[0][0].endswith("-") for line, _, _ in layout))

    def test_clean_words_stay_whole_when_they_fit_at_the_same_size(self):
        mask = np.full((100, 210), 255, np.uint8)
        words = render._words("Schnell hierher!")
        layout = render._layout(words, mask, PATHS, 24)
        self.assertEqual(len(layout), 1)
        self.assertEqual(layout[0][0][0][0], "Schnell hierher!")
        self.assertEqual(layout[0][0][0][2].size, 24)

    def test_short_shout_prefers_two_complete_words(self):
        layout = render._layout(render._words("Teilen Sie"), np.full((198, 104), 255, np.uint8),
                                PATHS, 56, min_size=32)
        self.assertEqual([runs[0][0] for runs, _, _ in layout], ["Teilen", "Sie"])

    def test_narrow_bubble_is_rendered_without_touching_outline_or_outside_pixels(self):
        original = Image.new("RGB", (140, 146), "#abcdef")
        draw = ImageDraw.Draw(original)
        draw.ellipse((9, 9, 131, 136), fill="black")
        draw.ellipse((13, 13, 127, 132), fill="white")
        draw.rectangle((42, 64, 92, 79), fill="black")
        mask = Image.new("L", original.size)
        ImageDraw.Draw(mask).ellipse((13, 13, 127, 132), fill=255)
        mask = np.asarray(mask)
        region = ocr.Region((0, 0, *original.size), mask)
        source = np.asarray(original)
        gray = np.asarray(original.convert("L"))
        reading = ocr.Reading("en", "Original", 0., [(42, 64, 51, 16)], False)
        text = "Informationsbeschaffungsstelle"

        failed = source.copy()
        with patch.object(render, "_word_breaks", return_value=()):
            self.assertEqual(render.replace(failed, gray, region, reading, text, FONTS)[0],
                             "text_passt_nicht")
        self.assertTrue(np.array_equal(source, failed))

        result = source.copy()
        self.assertEqual(render.replace(result, gray, region, reading, text, FONTS, dry_run=True)[0],
                         "übersetzt")
        self.assertTrue(np.array_equal(source, result))
        self.assertEqual(render.replace(result, gray, region, reading, text, FONTS)[0], "übersetzt")
        self.assertTrue(np.array_equal(source[mask == 0], result[mask == 0]))
        self.assertGreater(np.count_nonzero(np.any(source != result, axis=2)), 100)
