# Fortsetzung vom 15. Dezember 2026 · Zwischenstand 355995e

> Lies Manga-Codex-Fortsetzung.md im Projektordner und mach mit der serienübergreifenden OCR- und Ersetzungsprüfung weiter. Bleib bei Luna, behalte das aktuelle Manga-Glossar bei und lass Auftrag 10 unverändert.

## Ziel des Nutzers

Ein universeller Manga-Übersetzer. Für alle Manga dieselbe Erkennungs-, Maskierungs- und Ersetzungslogik verwenden. Keine Spezialfälle nach Titel, Kapitel, Seite, Koordinate, Figur oder bekannter Wortfolge. Aus Fehlern allgemeine Merkmale ableiten und auf anderen Seiten überprüfen. Serienbezogene Übersetzungsvorgaben gehören ins Profil. Die bisherigen Beelzebub-Beispiele bleiben Regressionstests. Das frühere Ziel, gezielt einzelne Dialoge zu optimieren, ist überholt.

## Gesicherter Stand

Projekt Universal-Manga-Translator. AGENTS.md beachten. GitHub und lokal fix/ocr-artwork-and-lettering auf 355995e. main weiterhin f49697e. Zuerst git status -sb und git log -3 prüfen. Die Entfernung fest vorgegebener Umformulierungen betrifft die lokale Bergamot-Übersetzung. Allgemeine Prüfungen für Anrede und Rückfragen sind erhalten. Noch kein systematischer Audit der gesamten OCR und Bildersetzung. Zehn gezielte Tests bestanden. Der vollständige Lauf wurde auf Nutzerwunsch gestoppt. Erst nach Prüfung integrieren.

Luna bleibt die Wahl des Nutzers. Kein automatischer Wechsel und kein Hybridmodus. Kontingent schonen. Kein neuer Modellvergleich und keine kostenpflichtigen Läufe ohne Auftrag. Qwen3 8B ist lokal installiert und wurde entladen. Der Vergleich wurde bewusst abgebrochen. Neun Qwen-Seiten liegen unter Downloads\Manga-Codex-Pruefung\Qwen-Test. Kein vollständiger Benchmark. Ältere Bilder und Testergebnisse beziehen sich auf frühere Stände.

Der lokale Prüfauftrag 10 ist pausiert. Nicht starten, ändern oder neu berechnen. Originale, Profil und Warteschlange unverändert lassen. Für isolierte Tests bei Bedarf SQLite nur mit mode=ro lesen. Aktuelles Bibliotheksprofil statt alter Auftragskopie verwenden. Baby Beel → Beel-Boy, Devil King → Dämonenkönig, Devil → Dämon. Keine privaten Daten oder Bilder in Git.

## Nächste Schritte

1. Im Projekt mit .venv\Scripts\python.exe -m unittest discover -s tests den vollständigen Lauf nachholen. Bestehende Regeln in Erkennung, Nachprüfung, Masken und Satz auf überangepasste Sonderfälle prüfen. Vor Änderungen einen Vergleichsstand erfassen.
2. Mit freigegebenem Testmaterial aus mehreren Serien und selbst erstellten Prüfbildern arbeiten. Einen Teil der Seiten bis zur abschließenden Prüfung zurückhalten. Kleine, schräge, vertikale und umrandete Schrift, Raster, enge Rahmen und Zeichnungen ohne Text einschließen.
3. Erwartete Textstellen vorab unabhängig von der OCR markieren, damit auch komplett übersehene Wörter zählen. Je Serie Auslassungen, falsche Treffer, Lesefehler, korrekt gesetzte Texte, beschädigte Zeichnungen und Laufzeiten getrennt ausweisen. Die früheren 158 gesetzten Stellen sind kein Maß für Vollständigkeit.
4. Nur verallgemeinerbare Verbesserungen umsetzen. Unsichere Regionen ausweisen, Zeichnungen schützen und Soundeffekte standardmäßig erhalten. Echte lokale Inferenz und Vorher-nachher-Ausschnitte prüfen. Laufende Qualitätsarbeit, kein neuer Meilenstein ohne Nutzersichtung.

Ältere Diagnosepfade und Skripte stehen in der lokalen Archivkopie Downloads\Manga-Codex-Pruefung\Fortsetzung-f49697e.md. Die dortigen Arbeitsaufträge sind durch diese Datei ersetzt.
