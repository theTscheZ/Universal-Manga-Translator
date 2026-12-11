"""One-page OCR preview stays offline and preserves rejected candidates."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manga_translator import ocr_preview, page
from manga_translator.ocr import Reading, Region


class OCRPreviewTests(unittest.TestCase):
    def test_diagnostics_keeps_candidates_excluded_from_normal_ocr(self):
        image = Image.new("RGB", (200, 200), "white")
        mask = np.full((30, 50), 255, dtype=np.uint8)
        accepted = Region((10, 10, 50, 30), mask)
        weak = Region((10, 50, 50, 30), mask, extra_outline=True)
        empty = Region((10, 90, 50, 30), mask)
        certain = Reading("en", "Hello", 95, [], False)
        uncertain = Reading("en", "Wail", 60, [], False)
        with patch.object(page.ocr, "detect", return_value=[accepted, weak, empty]), \
             patch.object(page.panels, "reading_order", return_value=[(1, r) for r in (accepted, weak, empty)]), \
             patch.object(page.ocr, "readings", side_effect=lambda gray, region, *args:
                          [certain] if region is accepted else [uncertain] if region is weak else []), \
             patch.object(page.render, "emphasis", return_value=None) as emphasis:
            standard = page.recognize(image, "en", True, "", Path("."), False)
            self.assertEqual(len(standard["regions"]), 2)
            emphasis.reset_mock()
            diag = page.recognize(image, "en", True, "", Path("."), False, diagnostics=True)
            emphasis.assert_not_called()
        self.assertEqual([r["status"] for r in diag["regions"]], ["offen", "ocr_unsicher", "ocr_unsicher"])
        self.assertEqual(diag["regions"][1]["original"], "Wail")
        self.assertIn("nicht sicher", diag["regions"][1]["reason"])
        self.assertIn("Keine lesbaren Zeichen", diag["regions"][2]["reason"])

    @unittest.skipUnless(shutil.which("tesseract"), "Tesseract fehlt")
    def test_preview_reads_only_selected_cbz_page(self):
        lang = next((p for p in (Path(".assets/tessdata/eng.traineddata"),
                                Path("/usr/share/tesseract-ocr/5/tessdata/eng.traineddata")) if p.is_file()), None)
        if not lang:
            self.skipTest("Englisches OCR-Profil fehlt")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            assets = root / "assets"
            (assets / "tessdata").mkdir(parents=True)
            shutil.copyfile(lang, assets / "tessdata/eng.traineddata")
            source = root / "chapter.cbz"
            png = root / "page.png"
            image = Image.new("RGB", (800, 900), "#d8d8d8")
            draw = ImageDraw.Draw(image)
            draw.rectangle((30, 30, 770, 870), fill="#ffffff", outline="black", width=5)
            draw.rounded_rectangle((350, 240, 570, 310), radius=16, fill="white", outline="black", width=4)
            font = ImageFont.load_default(size=30)
            draw.text((460, 275), "Hello there!", font=font, anchor="mm", fill="black")
            image.save(png)
            with ZipFile(source, "w") as archive:
                archive.writestr("01.png", b"invalid image, must not be loaded")
                archive.write(png, "02.png")
            original = source.read_bytes()
            name, preview, result = ocr_preview.analyze(source, 2, "en", assets)
            self.assertEqual(name, "02.png")
            self.assertEqual(preview.tobytes(), image.tobytes())
            self.assertEqual(source.read_bytes(), original)
            self.assertTrue(any("Hello there" in region.get("original", "") for region in result["regions"]), result)
            with self.assertRaisesRegex(ValueError, "enthält 2 Seiten"):
                ocr_preview.analyze(source, 3, "en", assets)


if __name__ == "__main__":
    unittest.main()
