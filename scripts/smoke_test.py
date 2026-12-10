"""Check the installed tools with actual OCR, inference, and PDF output."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pypdfium2

from make_demo import make_page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node", default="node")
    parser.add_argument("--tesseract", default="tesseract")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="manga-setup-") as directory:
        path = Path(directory)
        original = path / "test.png"
        output = path / "output"
        image, _ = make_page("en", None, 0)
        image.save(original)
        subprocess.run(
            [sys.executable, "-m", "manga_translator", str(original), "-o", str(output),
             "--source", "en", "--queue-file", str(path / "queue.sqlite3"), "--node", args.node, "--tesseract", args.tesseract],
            cwd=root, check=True, timeout=120,
        )
        report = json.loads((output / "report.json").read_text(encoding="utf-8"))
        if report["totals"]["translated"] != 2 or report["totals"]["sound_effects"] != 1:
            raise RuntimeError("Der Einrichtungstest lieferte nicht die erwarteten Dialoge und Soundeffekte.")
        with pypdfium2.PdfDocument(output / "manga.de.pdf") as document:
            if len(document) != 1:
                raise RuntimeError("Das Test-PDF hat nicht genau eine Seite.")
    print("Einrichtungstest bestanden.")


if __name__ == "__main__":
    main()
