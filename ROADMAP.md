# Roadmap

| Meilenstein | Umfang | Stand |
| --- | --- | --- |
| 1 · Recherche und Prototyp | Referenzprojekte prüfen. Dieselben offenen Testseiten für Kandidaten verwenden. Lokale CLI mit OCR, SFX-Schutz, deutscher Übersetzung, maskierter Bildbearbeitung und PDF-Export prüfen. | Prototyp und Vergleich zur Sichtung bereit. Zuverlässige vertikale OCR und weitere Seitenstile stehen für die Qualitätsabnahme aus. |
| 2 · Kapitelverarbeitung | Kapitelkontext, Glossar, Wiki-Quellen mit Kapitelgrenzen, Wiederaufnahme, Warteschlange, Bereinigung und bessere Typografie. | Geplant |
| 3 · Windows und Online-Import | Moderne Oberfläche, MangaDex, modulare Anbieter, Bibliothek, Kapitelauswahl und Fortschritt. | Geplant |
| 4 · Android | Vorhandenen Reader als Grundlage nutzen, Bibliothek, Offline-Downloads, WLAN/Tailscale und installierbare APK. | Geplant |
| 5 · Unabhängiger Speicher | Backend evaluieren und integrieren, authentifizierte Synchronisation und Zugriff bei ausgeschaltetem PC. | Geplant |
| 6 · Automatisierung | Weitere Anbieter, gemeinsame Suche, Updates, Push und Aufträge vom Handy. | Geplant |

## Technischer Plan für Meilenstein 1

1. Branches, Releases und Lizenzen der Referenzen prüfen. Modellzugriff und Laufzeit auf der vorhandenen Hardware klären.
2. Kleine, reproduzierbare CPU-Pipeline bauen. Originalbild und bearbeitbare Textregionen getrennt halten. Übersetzung austauschbar anbinden. Berichte für übersetzte und ausgelassene Regionen erzeugen.
3. Eigene Seiten mit englischen, japanischen, koreanischen und chinesischen Dialogen sowie SFX erzeugen. Vorher und Nachher visuell vergleichen. Pixel außerhalb der freigegebenen Regionen sowie PDF-Seitenzahl prüfen.
4. OCR-, Übersetzungs-, Bildbearbeitungs- und Exportzeiten messen. Setup und Grenzen dokumentieren. Ergebnis zur Sichtung bereitstellen.

## Übergabestand

Vier selbst erstellte Seiten verarbeitet und als PDF geprüft. RESEARCH.md enthält den Vergleich der drei Engines, gemessene Zeiten und Fehlerbeispiele. Vor dem nächsten großen Meilenstein steht die Sichtung dieses Stands an. Priorität für die Qualitätsrunde haben vertikale japanische Dialoge, markierte Soundeffekte in schwierigeren Formen und größere Originalseiten.
