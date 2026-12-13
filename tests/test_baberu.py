"""Baberu reads an existing region without modifying the page or translating."""

import importlib.util
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from manga_translator import baberu


ASSETS = Path(".assets")


class BaberuTests(TestCase):
    def test_selected_region_is_clipped_and_source_is_unchanged(self):
        image = Image.new("RGB", (25, 30), "white")
        original = image.tobytes()
        with patch.object(baberu, "read", return_value="Text") as reader:
            self.assertEqual(baberu.read_box(image, (-4, 3, 18, 30), ASSETS), "Text")
            self.assertEqual(reader.call_args.args[0].size, (14, 27))
        self.assertEqual(image.tobytes(), original)
        with self.assertRaises(ValueError):
            baberu.read_box(image, (35, 40, 4, 4), ASSETS)

    @skipUnless(baberu.installed(ASSETS) and importlib.util.find_spec("onnxruntime"),
                "Optionale Baberu-Dateien fehlen")
    def test_real_model_reads_english(self):
        crop = Image.new("RGB", (200, 80), "white")
        draw = ImageDraw.Draw(crop)
        draw.text((100, 40), "WAIT HERE!", font=ImageFont.load_default(size=25), anchor="mm", fill="black")
        self.assertIn("WAIT HERE", baberu.read_box(crop, (0, 0, *crop.size), ASSETS).upper())
