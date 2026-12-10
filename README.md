# Universal Manga Translator

Der Prototyp übersetzt lokale Mangaseiten nach Deutsch und exportiert verlustfreie PNG-Seiten sowie ein PDF. Bilder, Ordner, CBZ, ZIP und PDF können direkt eingelesen werden. Nach der Einrichtung läuft die Verarbeitung ohne Internet und ohne kostenpflichtige API.

Die CLI verarbeitet vollständige lokale Kapitel mit einer persistenten Warteschlange. Die grafische Windows-Anwendung und der native Android-Reader folgen in späteren Meilensteinen. Den aktuellen Stand und die Abnahmegrenzen dokumentieren [ROADMAP.md](ROADMAP.md), [RESEARCH.md](RESEARCH.md) und [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Installation unter Windows

1. Lade das [Projekt als ZIP](https://github.com/theTscheZ/Universal-Manga-Translator/archive/refs/heads/main.zip) herunter und entpacke es vollständig in einen beschreibbaren Ordner.
2. Starte `setup.cmd` per Doppelklick. Für fehlende Programme verwendet das Skript WinGet. Windows kann für systemweite Installationen eine Bestätigung verlangen. Falls WinGet fehlt, installiere oder aktualisiere den [App-Installer von Microsoft](https://aka.ms/getwinget).
3. Sobald der Einrichtungstest bestanden ist, öffne PowerShell im Projektordner und starte eine Übersetzung.

```powershell
.\manga.cmd "C:\Manga\Kapitel 01.cbz" -o ".\out\Kapitel 01"
```

Das Skript ist für Windows 10/11 x64 ausgelegt. Es verwendet vorhandenes Python 3.12 x64, Node.js ab 20 mit npm und Tesseract 5, sofern sie vorhanden sind. Es richtet die Projektumgebung ein, lädt Modelle und Schriften und prüft die komplette Kette an einer englischen Testseite. Du kannst es nach Updates erneut ausführen. Für einen unbeaufsichtigten Aufruf ohne die abschließende Pause von `setup.cmd` nutze:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Bei einer manuellen Installation außerhalb der üblichen Pfade kannst du der CLI `--tesseract "C:\Pfad\tesseract.exe"` oder `--node "C:\Pfad\node.exe"` übergeben. Im Entwicklungsrechner wurden der PowerShell-Code, die Windows-Paketauflösung und der Einrichtungstest geprüft. Ein Lauf der Installer auf einem Windows-PC steht aus.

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
- Bildnamen werden numerisch sortiert. Ein PDF wird mit 150 dpi gerastert. Ein neues Kapitel braucht ein freies Zielverzeichnis.
- `manga.de.pdf` enthält die ausgegebenen Seiten. `pages/` enthält die einzelnen PNG-Dateien. `report.json` enthält Sprache, OCR-Ergebnisse, Übersetzungen, Auslassungen und gemessene Zeiten. Der Bericht kann Originaldialoge enthalten.
- Unsichere Regionen werden unverändert exportiert. Auch bei einer hohen OCR-Konfidenz kann der erkannte Text falsch sein. Die Konsolenausgabe zählt die tatsächlich ersetzten Regionen.

## Kapitelaufträge fortsetzen

Der bisherige Direktaufruf funktioniert wie gewohnt. Während der Verarbeitung werden OCR-Daten und fertige Seiten gespeichert. Nach einem Abbruch kannst du denselben Aufruf erneut starten. Für eine geplante Warteschlange nutze:

```powershell
.\manga.cmd queue add "C:\Manga\Kapitel 01.cbz" -o ".\out\Kapitel 01"
.\manga.cmd queue add "C:\Manga\Kapitel 02.cbz" -o ".\out\Kapitel 02" --translate-sfx
.\manga.cmd queue run
.\manga.cmd queue list
```

`queue pause ID` hält einen Auftrag nach dem laufenden Schritt an. `queue resume ID` reiht einen pausierten oder fehlgeschlagenen Auftrag wieder ein. `queue run ID` verarbeitet einen einzelnen Auftrag. `queue cancel ID` beendet einen Auftrag. Die Datenbank liegt unter `%LOCALAPPDATA%\UniversalMangaTranslator` beziehungsweise unter Linux in `${XDG_DATA_HOME:-~/.local/share}/UniversalMangaTranslator`. Mit `--queue-file` lässt sich ihr Pfad ändern. Bei `queue` steht die Option vor dem Unterbefehl.

Das PDF wird erst veröffentlicht, wenn alle Seiten verarbeitet wurden. Ein Auftrag mit Seitenfehlern behält seine fertigen Seiten und einen Fehlerbericht in einem temporären Verzeichnis neben dem Ziel, dessen Pfad in der Fehlermeldung steht. Nach erfolgreicher Ausgabe werden die Zwischendateien entfernt. Der Bericht kann zusätzlich unveränderte unsichere Textregionen ausweisen.

**Soundeffekte bleiben standardmäßig erhalten.** Mit `--translate-sfx` werden Effekte in sicher bearbeitbaren Regionen mitübersetzt. Die Einstellung gilt für den gesamten Auftrag einschließlich Wiederaufnahme.

## Kapitelkontext und Glossar

Bergamot ist die voreingestellte lokale Übersetzung. Sie verwendet ein Glossar und übernimmt bereits übersetzte, identische Dialoge aus dem Übersetzungsgedächtnis. Mit `--series "Meine Serie" --chapter 2` speichert der Auftrag Dialoge und Begriffe für spätere Kapitel derselben Serie. Beim Übersetzen eines früheren Kapitels werden neuere Einträge ausgefiltert. Wiederholt gleich geschriebene Namen können als Begriffe übernommen werden.

Mit `--glossary glossar.json` kannst du Begriffe vorgeben:

```json
[
  {"language": "en", "source": "Watchtower", "target": "Wachturm"}
]
```

Für ein Modell, das beim Formulieren den erkannten Kapiteltext, vorangegangene Dialoge und Kontextnotizen berücksichtigt, starte lokal [Ollama](https://ollama.com/download) und verwende ein bereits installiertes Modell:

```powershell
.\manga.cmd ".\Kapitel 02.cbz" -o ".\out\Kapitel 02" --series "Meine Serie" --chapter 2 --ollama-model qwen2.5:3b --glossary ".\glossar.json"
```

Optional kann der lokale Ollama-Modus mit `--context kontext.json` kapitelgebundene Notizen berücksichtigen. Jedes Element hat `text`, `known_by` und optional `source`. `known_by` ist das früheste Kapitel, für das die Notiz spoilerfrei ist. Der Wiki-Befehl speichert die Einleitung einer öffentlichen MediaWiki-Seite:

```powershell
.\manga.cmd wiki "https://de.wikipedia.org/wiki/Manga" --known-by 2 -o ".\kontext.json"
```

Wähle die Kapitelgrenze nach dem Inhalt der Einleitung. Mit `--append` kannst du weitere Quellen mit eigener Kapitelgrenze zur Datei hinzufügen. Kapitelaufträge lesen die gespeicherte Datei lokal.

## Reproduzierbaren Vergleich erzeugen

Die Demoseiten werden aus eigenen Zeichnungen und Texten erzeugt. Unter Linux nutzt das Skript für die Ostasien-Zeichen standardmäßig `NotoSansCJK-Regular.ttc`. Mit `--cjk-font` ist eine andere CJK-Schriftdatei möglich. Für den japanischen Vertikalsatz braucht Pillow RAQM.

```bash
.venv/bin/python scripts/make_demo.py demo-output/original
.venv/bin/python -m manga_translator demo-output/original -o demo-output/de
.venv/bin/python scripts/verify_demo.py demo-output/original demo-output/de --comparison demo-output/vergleich.png
```

Der Prüfskriptlauf vergleicht Seitenanzahl, Pixel außerhalb der Dialogzonen, markierte Soundeffekte und die eingebetteten PDF-Bilder. Für sprachliche Qualität dient zusätzlich der Vergleich von Quelltext und deutscher Ausgabe in [RESEARCH.md](RESEARCH.md).
