# Fortsetzung vom 18. Dezember 2026 · Serienübergreifende Erkennung

> Lies Manga-Codex-Fortsetzung.md im Projektordner und mach mit den offenen allgemeinen OCR- und Satzproblemen weiter. Bleib bei Luna, verwende das aktuelle Serienprofil und lass Auftrag 10 unverändert.

## Ziel

Ein universeller Manga-Übersetzer. Für alle Serien dieselbe Erkennung, Maskierung und Ersetzung verwenden. Aus Fehlern allgemeine Merkmale ableiten und auf ungenutzten Seiten prüfen. Keine Sonderfälle nach Titel, Kapitel, Seite, Koordinate, Figur oder bekannter Wortfolge. Serienbegriffe und Stil gehören ins Profil. Vor einem großen neuen Meilenstein die Nutzersichtung abwarten. AGENTS.md beachten.

## Stand

GPU-Runde vom 18. Dezember auf Basis fbd9d01. Der vorhandene GPU-Schalter aktiviert auch den Bildencoder von Baberu. Die Decoder bleiben auf der CPU. Auf Seite 9 mit 84 Lesungen dauerte der neue Lauf 22,74 statt 37,96 Sekunden im direkt vorher gemessenen Stand. Die früheren 63,51 Sekunden waren eine separate Messung. Alle elf Testbilder blieben pixelgleich bei festen deutschen Texten. Einzelne Rohlesungen weichen ab. Details in RESEARCH.md. Gesamtlauf mit 348 bestandenen Tests und einem übersprungenen Test. Keine laufende App neu gestartet. Auftrag 10, Luna und Glossar unverändert.

Ausgangspunkt 175f2c9. Die OCR prüft einzelne abweichende Zeichen am Original und erkennt dünne Buchstaben am Anfang oder Ende einer freistehenden Zeile. Die Ersetzung schützt farbige Ränder auch bei aktivierter Randoption. 79 von 84 eigenen Teststellen eingesetzt. Auf drei zur Entwicklung genutzten Seiten 10 von 14 statt 8 von 14. Auf zwei getrennten Kontrollseiten unverändert 8 von 9. Details und Zeiten in RESEARCH.md. Tests mit festen deutschen Vorgaben, keine Luna-Inferenz.

Lokale Vergleiche und Skripte in out/OCR-Probe-20261218, Hinweise.txt zuerst lesen. Temporäre Daten wie bisher, Präfixe ref18 und mask18. Die letzten Satzproben heißen *.final.png. Neue Farbseiten aus Pepper & Carrot Folge 8, Seiten 1 bis 3. Im lokalen Tokyo Ghoul:re Kapitel 2 sind zusätzlich die Seiten 9 und 14 geprüft. Für unabhängige Tests andere Seiten vor der OCR markieren. Bilddaten außerhalb von Git halten.

Luna bleibt die Auswahl. Kontingent schonen und keine neuen Modellvergleiche oder kostenpflichtigen Läufe ohne Auftrag. Qwen3 8B ist lokal installiert, sein früherer Vergleich wurde auf Wunsch abgebrochen. Auftrag 10 ist pausiert. Originale, Warteschlange und Profile unverändert lassen. Für isolierte Tests bei Bedarf SQLite mit mode=ro lesen und das aktuelle Bibliotheksprofil verwenden. Die gespeicherte Auftragskopie ist älter. Im Profil von Beelzebub gelten Baby Beel → Beel-Boy, Devil King → Dämonenkönig, Devil → Dämon.

## Prüfmaterial und Ergebnisse

Messung vom 15. Dezember mit identischem CUDA-Backend und vorgegebenem deutschem Satz. Tokyo Ghoul:re stieg von 21 auf 30 eingesetzte Stellen bei 36 markierten Dialogen, Seite 17 von 5 auf 11 von 11. Pepper & Carrot blieb bei 7 von 11. Die eigenen Testseiten stiegen von 40 auf 73 von 84. Die Galerie enthält 18 Dreiervergleiche, alle 54 Bilder sind geprüft. Im Gesamtlauf bestanden 338 Tests, ein X11-Test entfiel. Nach der letzten Randkorrektur bestanden 63 gezielt wiederholte Tests.

- Lokaler Vergleich in out/OCR-Vergleich-20261215.html. Lokale Skripte und Referenztexte in out/OCR-Probe-20261215, vollständige temporäre Prüfdaten unter %TEMP%\umt-universal-e9ca181. Private Bildausschnitte, Diagnosen, Gewichte und Downloads außerhalb von Git halten.
- Für englische Kapitel zuerst die eingebaute Klasse MangaDex in manga_translator/providers.py verwenden. Nur direkt verfügbare, zulässige Kapitel in einen separaten Testordner laden. Bei der Hauptserie Tokyo Ghoul waren alle fünf englischen Einträge extern. Für Tokyo Ghoul:re wurde Kapitel 2 mit 24 Seiten über MangaDex geladen. Kapitel-ID 906c8b32-1f48-48e7-9805-420c184ab075. Geprüft wurden Seiten 5, 12, 17 und 20 in Leserichtung rechts nach links. Die übrigen Seiten eignen sich für neue Messungen.
- Ergänzend Pepper & Carrot Folge 7 The Wish, englische Fassung von der offiziellen Website, Seiten 1 bis 5 von links nach rechts. Quelle und Lizenz in RESEARCH.md. Sechs selbst erstellte Seiten prüfen verschiedene Schriften und Hintergründe. Die deutschen Satzproben sind vorgegebene Testtexte. Keine Bewertung der Übersetzungsqualität von Luna.
- Testlauf unter Windows aus dem Projektordner. Für die laufende PowerShell-Sitzung Tesseract in PATH ergänzen, weil manche Tests shutil.which verwenden.

    $env:PATH += ";C:\Program Files\Tesseract-OCR"
    .venv\Scripts\python.exe -m unittest discover -s tests

Nur einen GPU-Lauf zur selben Zeit ausführen, auch bei Modelltests in unittest. Für getrennte Messungen der alten Version prüfen, ob page.__file__ tatsächlich auf die Referenz und ocr_runtime.ASSETS auf die installierten Modelle im Projekt zeigt.

## Als Nächstes

1. Benachbarte Blasen aus Punkt 2 als Nächstes prüfen. Die OCR protokolliert jetzt baberu_reads, baberu_seconds und baberu_backend je Seite. Die Baberu-Zeit ist in der Gesamtdauer enthalten. Messdaten im temporären Testordner unter native18.log, fast18.log und perf.log. Die alten Hilfsskripte für interne Laufzeitmessungen beziehen sich auf die frühere Modellinitialisierung. Für neue Messungen native18.py und cases.py mit neuen Präfixen verwenden.
2. Benachbarte Blasen über Zeilenabstände, Konturen und unabhängige Lesungen trennen. Auf Tokyo Ghoul:re Seite 9 werden zwei getrennt erwartete Aussagen zusammen gelesen. Eine weitere Gruppe bleibt unsicher. Auf Seite 14 wird die unterste kleine Blasengruppe falsch gelesen und zurückgestellt. Ältere offene Beispiele auf Seiten 5 und 12 betreffen zusammengezogene Aussagen, Namen und Randbuchstaben.
3. Kleine schräge Schrift auf farbigen Gegenständen prüfen, etwa die Einladung in Folge 8 auf Seite 2. In Folge 7 auf Seite 4 fehlen sichere Positionen oder der Text reicht bis an den Rand. Neue Kontrollseiten mit Geräuschen und zeichnungsreichen Bereichen vorab markieren. Nie Beispielsätze, Seitenpositionen oder Seriennamen in die Erkennungslogik einbauen.
