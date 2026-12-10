# Architektur

Die CLI übergibt dekodierte Seiten an Texterkennung und Satz. Eine Seite bleibt ein RGB-Bild in Originalauflösung. Jede erkannte Region hat ein Rechteck und eine lokale Maske. Tesseract liefert Text und Wortpositionen. Die Reihenfolge verwendet die vertikale Position und bei überlappenden Zeilen die eingestellte Leserichtung.

Die Übersetzung erhält die erkannten Textblöcke einer Seite als Liste. Der lokale Bergamot-Prozess bleibt für mehrere Seiten geöffnet. Englisch wird direkt nach Deutsch übersetzt, die CJK-Modelle verwenden Englisch als Zwischensprache. Die Schnittstelle lässt sich später für ein Modell mit Kapitelkontext ersetzen.

Für jedes Ergebnis wird zuerst das Layout innerhalb der Form geprüft. Erst danach wird der Ursprungsdialog lokal entfernt und ersetzt. Verlustfreie PNG-Seiten werden in ein gewöhnliches PDF eingebettet. Der JSON-Bericht hält Quelltext, Übersetzung, Regionen, Auslassungen und gemessene Zeiten fest.

Später liefern Online-Provider dieselben Bilder wie lokale Quellen. Die Bibliothek verwaltet Titel, Kapitel und Status separat vom Speicher. Ein Speicher-Backend veröffentlicht PDFs und Metadaten unter stabilen IDs. Der Android-Reader lädt sie authentifiziert und verwaltet lokale Kopien und Lesefortschritt. Ein persönlicher Windows-PC kann als erste Quelle dienen, ein unabhängiges Backend nutzt dieselben Kapitel-IDs.
