# Fortsetzung vom 17. Dezember 2026 · Serienübergreifende Erkennung

> Lies Manga-Codex-Fortsetzung.md im Projektordner und mach mit den offenen allgemeinen OCR- und Satzproblemen weiter. Bleib bei Luna, verwende das aktuelle Serienprofil und lass Auftrag 10 unverändert.

## Ziel

Ein universeller Manga-Übersetzer. Für alle Serien dieselbe Erkennung, Maskierung und Ersetzung verwenden. Aus Fehlern allgemeine Merkmale ableiten und auf ungenutzten Seiten prüfen. Keine Sonderfälle nach Titel, Kapitel, Seite, Koordinate, Figur oder bekannter Wortfolge. Serienbegriffe und Stil gehören ins Profil. Vor einem großen neuen Meilenstein die Nutzersichtung abwarten. AGENTS.md beachten.

## Stand

Gesamtlauf vom 17. Dezember nach den Änderungen abgeschlossen. 341 Tests bestanden, einer übersprungen (233,55 Sekunden).

Letzte Runde auf Basis von b494ad6. Kurze senkrechte Spalten auf Weiß in sechs eigenen Bildern erkannt, fünf neu gesetzt, eine unverändert. Sichtvergleich in out/OCR-Spalten-20261217.png. 77/84 eingesetzt. Auf Tokyo Ghoul:re Seite 17 sind 11/11 Dialoge eingesetzt und der schräge Effekt bleibt jetzt als unsicher erhalten. Details in RESEARCH.md. Neue temporäre Messungen im bisherigen Testordner mit Präfix vert, Skripte cases.py und tgtest.py. Luna, Auftrag 10 und Profile blieben unverändert.

Zuerst git status -sb und git log -3 prüfen. Ausgangspunkt der letzten Messung war e9ca181. Seitdem erkennt die App weitere kurze helle Wörter und dunkle Blasen. Die erneute Lesung ganzer Zeilen hilft bei Randbuchstaben und fremden Konturen. Versetzte Spalten lassen sich getrennt bestätigen. Die Rastersuche prüft die Perioden beider Achsen und die Farbe jeder Musterposition. Details und Messwerte stehen in RESEARCH.md. Die Projektdatei hier ist die aktuelle Übergabe.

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

1. Falsche Freigaben auf dunklem Hintergrund prüfen. Die eigenen Testseiten vert3 und vert5 bestätigen WH@ AM I und HIS WAY. Allgemeine Nachprüfung für unerwartete Symbole und fehlende Randbuchstaben entwickeln. Auf Tokyo Ghoul:re Seite 12 fehlt ein Buchstabe, auf Seite 5 bleiben zusammengezogene Aussagen und eine Namensverwechslung.
2. Die Rasterstreifen auf vert0 und vert2 wurden gesichtet und nutzen freie Fläche (out/OCR-Raster-20261217.png). In The Wish auf Seite 4 fehlen sichere Positionen oder der Text reicht bis an den Rand. Auf einer eigenen Seite fasst der Detektor mehrere Beschriftungen zusammen.
3. Weitere bisher ungenutzte Seiten vor der OCR markieren, einschließlich Geräuschen und zeichnungsreichen Bereichen ohne Text. Mit identischem Backend und identischen Testtexten erneut messen und die Bilder sichten. Nicht bestätigte Bereiche schützen, Berichte auf Auslassungen prüfen und die Stichprobe von einer vollständigen Kapitelprüfung unterscheiden.
