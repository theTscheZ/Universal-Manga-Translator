"""Verify the generated benchmark and optionally create a comparison contact sheet."""

import argparse
import json
from pathlib import Path

import numpy as np
import pikepdf
from PIL import Image, ImageDraw, ImageFont


def _rgb(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"))


def verify(inputs, outputs):
    truth = json.loads((inputs / "truth.json").read_text(encoding="utf-8"))
    report = json.loads((outputs / "report.json").read_text(encoding="utf-8"))
    pairs = []
    with pikepdf.Pdf.open(outputs / report.get("pdf", "manga.de.pdf")) as pdf:
        assert len(truth) == len(report["pages"]) == len(pdf.pages), "Falsche Seitenzahl"
        for page, pdf_page in zip(report["pages"], pdf.pages, strict=True):
            name = page["source"]
            expected = truth[name]
            before, after = inputs / name, outputs / page["output"]
            original, translated = _rgb(before), _rgb(after)
            assert page["language"] == expected["language"], (name, page["language"])
            assert original.shape == translated.shape, f"{name}: Maße verändert"
            changed = np.any(original != translated, axis=2)
            allowed = Image.new("1", (original.shape[1], original.shape[0]))
            draw = ImageDraw.Draw(allowed)
            for index, (x1, y1, x2, y2) in enumerate(expected["targets"]):
                assert np.any(changed[y1:y2 + 1, x1:x2 + 1]), f"{name}: Dialog blieb unverändert"
                interior = (x1 + 5, y1 + 5, x2 - 5, y2 - 5)
                if index == 0:
                    draw.ellipse(interior, fill=1)
                else:
                    draw.rounded_rectangle(interior, radius=13, fill=1)
            for x1, y1, x2, y2 in expected["sfx"]:
                assert not np.any(changed[y1:y2 + 1, x1:x2 + 1]), f"{name}: Soundeffekt verändert"
            assert not np.any(changed & ~np.asarray(allowed)), f"{name}: Pixel außerhalb der Dialoge verändert"

            image_objects = list(pdf_page.get_images().values())
            assert len(image_objects) == 1, f"{name}: PDF-Seite enthält nicht genau ein Bild"
            embedded = np.asarray(pikepdf.PdfImage(image_objects[0]).as_pil_image().convert("RGB"))
            assert np.array_equal(embedded, translated), f"{name}: PDF-Bild ist nicht pixelgleich"
            print(f"{name}: {np.count_nonzero(changed)} bearbeitete Pixel, Zeichnungen und SFX pixelgleich")
            pairs.append((expected["language"], before, after))
    return pairs


def contact_sheet(pairs, path):
    fonts = Path(__file__).resolve().parents[1] / ".assets" / "fonts"
    title = ImageFont.truetype(str(fonts / "ComicNeue-Bold.ttf"), 43)
    label = ImageFont.truetype(str(fonts / "ComicNeue-Regular.ttf"), 26)
    width, height = 385, 495
    spacing = 42
    panel_width = width * 2 + 20
    columns = 2
    rows = (len(pairs) + columns - 1) // columns
    canvas = Image.new("RGB", (columns * panel_width + (columns + 1) * spacing,
                               140 + rows * (height + 120)), "#f3f1ec")
    draw = ImageDraw.Draw(canvas)
    draw.text((spacing, 35), "Universal Manga Translator", font=title, fill="#21242b")
    draw.text((spacing, 89), "CPU-Prototyp · Originalseiten und deutsche Ausgabe",
              font=label, fill="#4a505b")
    languages = {"en": "Englisch", "ja": "Japanisch", "ko": "Koreanisch", "zh": "Chinesisch"}
    for index, (language, before, after) in enumerate(pairs):
        left = spacing + index % columns * (panel_width + spacing)
        top = 147 + index // columns * (height + 120)
        draw.text((left, top), languages[language], font=title, fill="#21242b")
        for column, (file, caption) in enumerate(((before, "Original"), (after, "Übersetzt"))):
            x = left + column * (width + 20)
            draw.text((x, top + 50), caption, font=label, fill="#4a505b")
            with Image.open(file) as page:
                canvas.paste(page.resize((width, height), Image.Resampling.LANCZOS), (x, top + 86))
    canvas.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--comparison", type=Path)
    args = parser.parse_args()
    pairs = verify(args.input, args.output)
    if args.comparison:
        contact_sheet(pairs, args.comparison)


if __name__ == "__main__":
    main()
