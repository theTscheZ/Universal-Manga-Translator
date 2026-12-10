# Universal Manga Translator

Der Prototyp übersetzt lokale Mangaseiten nach Deutsch und exportiert verlustfreie PNG-Seiten sowie ein PDF. Bilder, Ordner, CBZ, ZIP und PDF können direkt eingelesen werden. Nach der Einrichtung läuft die Verarbeitung ohne Internet und ohne kostenpflichtige API.

Die CLI ist der erste Meilenstein für die geplante Windows-Anwendung und den nativen Android-Reader. Den aktuellen Stand und die Abnahmegrenzen dokumentieren [ROADMAP.md](ROADMAP.md), [RESEARCH.md](RESEARCH.md) und [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Installation unter Windows

Vorausgesetzt sind Python 3.12, Node.js mit npm und Tesseract 5. Für Tesseract ist eine Windows-Distribution in der [Installationsdokumentation](https://tesseract-ocr.github.io/tessdoc/Installation.html) verlinkt. Im Projektordner eine PowerShell öffnen.

```powershell
.\scripts\setup.ps1
.\.venv\Scripts\python.exe -m manga_translator "C:\Manga\Kapitel 01.cbz" -o ".\out\Kapitel 01"
```

Falls Tesseract außerhalb von PATH liegt, kann der ausführbare Pfad mit `--tesseract "C:\Program Files\Tesseract-OCR\tesseract.exe"` angegeben werden. Das Windows-Skript ist für Python 3.12 geschrieben. Der verifizierte Lauf erfolgte unter Linux.

## Installation unter Linux

Vorausgesetzt sind Python 3.12 mit venv, Node.js mit npm und Tesseract 5 aus der Paketverwaltung.

```bash
./scripts/setup.sh
.venv/bin/python -m manga_translator "/pfad/zum/kapitel" -o out/kapitel
```

Das Setup lädt OCR- und Übersetzungsmodelle, WASM und Schriften. Diese belegen rund 217 MiB zuzüglich der Python-Abhängigkeiten. Es speichert die Modelle in `node_modules/` und `.assets/`.

## Eingabe und Ausgabe

- `--source auto` ist der Standard. `--source en`, `ja`, `ko` oder `zh` fixiert die Ausgangssprache und spart OCR-Aufrufe.
- `--direction rtl` ist der Standard. `--direction ltr` ändert die Reihenfolge der Textblöcke innerhalb einer Zeile.
- Bildnamen werden numerisch sortiert. Ein PDF wird mit 150 dpi gerastert. Das Zielverzeichnis muss neu sein.
- `manga.de.pdf` enthält die ausgegebenen Seiten. `pages/` enthält die einzelnen PNG-Dateien. `report.json` enthält Sprache, OCR-Ergebnisse, Übersetzungen, Auslassungen und gemessene Zeiten. Der Bericht kann Originaldialoge enthalten.
- Unsichere Regionen werden unverändert exportiert. Auch bei einer hohen OCR-Konfidenz kann der erkannte Text falsch sein. Die Konsolenausgabe zählt die tatsächlich ersetzten Regionen.

## Reproduzierbaren Vergleich erzeugen

Die Demoseiten werden aus eigenen Zeichnungen und Texten erzeugt. Unter Linux nutzt das Skript für die Ostasien-Zeichen standardmäßig `NotoSansCJK-Regular.ttc`. Mit `--cjk-font` ist eine andere CJK-Schriftdatei möglich. Für den japanischen Vertikalsatz braucht Pillow RAQM.

```bash
.venv/bin/python scripts/make_demo.py demo-output/original
.venv/bin/python -m manga_translator demo-output/original -o demo-output/de
.venv/bin/python scripts/verify_demo.py demo-output/original demo-output/de --comparison demo-output/vergleich.png
```

Der Prüfskriptlauf vergleicht Seitenanzahl, Pixel außerhalb der Dialogzonen, markierte Soundeffekte und die eingebetteten PDF-Bilder. Für sprachliche Qualität dient zusätzlich der Vergleich von Quelltext und deutscher Ausgabe in [RESEARCH.md](RESEARCH.md).
