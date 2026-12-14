# Architektur

Die Desktop-Oberfläche löst den Profilschlüssel über die Katalog-ID oder den normalisierten lokalen Titel auf. Auch ein Kapitel ohne Nummer hat so Zugriff auf das Profil, ohne einen Eintrag in der geordneten Serienhistorie zu erzeugen. Die Warteschlange aktualisiert die passenden Profilfelder an der Stufengrenze. Bereits gespeicherte Entwürfe werden dabei nicht verworfen.

Für erweiterte englische OCR mit Koharu haben die Modellrahmen Vorrang vor besonders großen Hilfskonturen mit viel Zeichnung und kurzen Fragmenten auf dunklem Grund. Weitere freie Zeilen benötigen ausgerichtete Komponenten, einen hellen Saum und wiederholte Baberu-Lesungen. Zwei bereits gelesene Reihen dürfen nur bei vollständiger Textübereinstimmung zusammengeführt werden. Für senkrechte lateinische Buchstaben wird nur die Leseansicht umgeordnet. Beim Satz wird die Spalte aus dem Original rekonstruiert und wieder senkrecht beschriftet. Das Kleingedruckte in breiten dunklen Fußzeilen wird zur Sichtprüfung in Wortgruppen gelesen.

Bei fehlender Wortgeometrie sucht die englische OCR zusammenhängende Buchstabenzeilen auf hellem Papier. Zwei Baberu-Lesungen der Maske müssen zum Ausgangstext passen. Die Maske wird beim Satz aus dem Original rekonstruiert. Für schwarzen Text mit weißer Kontur prüft die Erkennung die dunklen Buchstabenkerne und den hellen Saum. Kurze weiße Menütexte benötigen weitere ausgerichtete Zeilen.

Ein großer vertikaler Abstand innerhalb einer Blase löst getrennte Lesungen aus. Der vollständige Text braucht Übereinstimmung pro Teil und einen im ersten Durchlauf erkannten Textblock. Bei gespeicherten Widersprüchen bleibt die Position in der Übersetzungsliste erhalten, die zugehörigen Bildpixel bleiben unverändert. Die Option für Rand und Platzmangel wirkt erst nach der OCR. Sie kann weder unbestätigten Text freigeben noch eine nicht vorhandene Maske ersetzen.

Die erweiterte englische Erkennung gruppiert isolierte Schrift auf einfarbigem Grund. Baberu muss auf zwei unterschiedlich gepolsterten Ausschnitten dieselbe Lesung bestätigen, bevor die Region weitere Modellvorschläge blockiert. Der Satz rekonstruiert die Maske aus der Originalseite. Für deutlich versetzte Textblöcke begrenzen die Wortpositionen den Umbruch.

Die OCR-Vorschau liest eine einzelne Seite über den gemeinsamen Import und die reguläre Regionensuche. Der Diagnosemodus erhält auch verworfene Kandidaten, ohne die Kapitelwarteschlange, Übersetzer oder Renderer aufzurufen. Tkinter zeichnet die Markierungen separat auf der Vorschau. Koharu ist ein optionaler ONNX-Zusatzdetektor für Vorschau und neue Kapitelaufträge. Die Auswahl wird beim Einreihen gespeichert; alte Aufträge behalten ihren Detektor. Koharu nutzt die lokale CPU und ersetzt weder OCR noch die sicheren Renderregeln.

Die CLI übergibt dekodierte Seiten an Texterkennung und Satz. Eine Seite bleibt ein RGB-Bild in Originalauflösung. Jede erkannte Region hat ein Rechteck und eine lokale Maske. Baberu liefert den Text, Tesseract nur Positionsrechtecke. Lesung und sichere Platzierung werden getrennt bewertet. Mehrzeilige horizontale englische Blasen können mit einer an der sichtbaren Tinte beschnittenen Variante und schließlich in zwei Zeilengruppen erneut gelesen werden. Die Zweitlesung verändert die Satzmaske nicht. Abweichende Texte benötigen Übereinstimmung zweier Ausschnitte. Die Reihenfolge verwendet die vertikale Position und bei überlappenden Zeilen die eingestellte Leserichtung.

Die Übersetzung erhält die erkannten Textblöcke einer Seite als Liste. Der lokale Bergamot-Prozess bleibt für mehrere Seiten geöffnet. Englisch wird direkt nach Deutsch übersetzt, die CJK-Modelle verwenden Englisch als Zwischensprache. Die Schnittstelle lässt sich später für ein Modell mit Kapitelkontext ersetzen.

Für jedes Ergebnis wird zuerst das Layout innerhalb der Form geprüft. Erst danach wird der Ursprungsdialog lokal entfernt und ersetzt. Verlustfreie PNG-Seiten werden in ein gewöhnliches PDF eingebettet. Der JSON-Bericht hält Quelltext, Übersetzung, Regionen, Auslassungen und gemessene Zeiten fest.

Später liefern Online-Provider dieselben Bilder wie lokale Quellen. Die Bibliothek verwaltet Titel, Kapitel und Status separat vom Speicher. Ein Speicher-Backend veröffentlicht PDFs und Metadaten unter stabilen IDs. Der Android-Reader lädt sie authentifiziert und verwaltet lokale Kopien und Lesefortschritt. Ein persönlicher Windows-PC kann als erste Quelle dienen, ein unabhängiges Backend nutzt dieselben Kapitel-IDs.

## Auftragsverarbeitung

Eine lokale SQLite-Datenbank speichert Aufträge, Eingabefingerabdruck, Einstellungen und Checkpoints pro Seite. Eine betriebssystemseitige Dateisperre lässt jeweils einen verarbeitenden Prozess pro Warteschlange zu. Statusänderungen sind währenddessen über einen separaten CLI-Aufruf möglich. Die Dateisperre wird beim Ende des Prozesses freigegeben.

Ein Kapitel durchläuft zuerst die Texterkennung und anschließend Übersetzung und Satz. Instabile Baberu-Kandidaten werden über lokales Ollama auf Sprachplausibilität geprüft. Zur Übersetzung und zum Satz müssen ihre Positionsrechtecke außerdem ausreichend viel sichtbare Tinte abdecken. Die OCR-Daten und fertigen PNGs überleben Prozessabbrüche. Beschädigte Einzelbilder und andere Seitenfehler werden erneut versucht und anschließend erfasst. Der Export erscheint erst, wenn alle Seiten ein Ergebnis haben. Unterbrechungen während der Veröffentlichung lassen sich über die Auftragskennung im Bericht wiederaufnehmen.

Die Bergamot-Engine bleibt lokal und nutzt ein Gedächtnis für identische Dialoge sowie das Glossar. Ollama erhält zusätzlich begrenzte Ausschnitte des Kapiteltexts, passende frühere Dialoge, Begriffe und kapitelgebundene Notizen. Wiki-Quellen werden nur beim ausdrücklichen Import abgerufen. Der Lauf verwendet eine eingefrorene Kopie der Notizen und ignoriert Einträge jenseits der Kapitelgrenze.

## Windows-Oberfläche und Manga-Provider

Die native Tk-Oberfläche verwendet dieselbe SQLite-Warteschlange wie die CLI. Netzwerk und Modelleinrichtung laufen außerhalb des UI-Threads. Der vorhandene Worker verarbeitet Aufträge separat. Die Oberfläche liest Status, Phase, Seitenzahl und die aus der laufenden Phase abgeleitete Schätzung aus der Datenbank.

Der Provider bietet Suche, Linkauflösung, Kapitellisten, Cover und Downloads an. MangaDex verwendet seine öffentliche API und die offiziellen At-Home-Adressen. Bereits abgelegte Seiten bleiben bei Unterbrechungen erhalten. Nach vollständigem Download verarbeitet die bestehende Kapitelpipeline denselben lokalen Bildordner wie bei einem Dateiimport. Katalogmetadaten bleiben im Auftragsbericht und in der Bibliothek erhalten. Deutschsprachige Kapitel können ohne OCR und Bildbearbeitung als PDF eingebettet werden.

## Ausgabe und Profile

Der Abschlussbericht speichert den PDF-Namen. Die Bibliothek unterstützt zusätzlich den bisherigen Dateinamen und zeigt vorhandene PDFs an. Ohne aktivierte PNG-Option bleiben Zwischenbilder bis zur Veröffentlichung neben dem Ergebnisordner im Arbeitsverzeichnis. Nach Erfolg entfernt der Worker das Arbeitsverzeichnis. Bei einer Unterbrechung stehen die gespeicherten Seiten zur Wiederaufnahme bereit.

Manga-Profile speichern Glossar, Notizen und den optionalen Pfad zu den vier Schnitten der Originalschrift unter einer Serienkennung. Die Einstellungen eines Auftrags enthalten einen Snapshot des Profils. Kapitelgrenzen werden beim Zusammenstellen des Modellkontexts angewendet. Der optionale ONNX-Detektor schlägt zusätzliche Textrechtecke vor. Die OCR bestimmt weiterhin die Zeichen und Positionsmasken. Für vom Detektor allein vorgeschlagene Rechtecke erlaubt der Satz nur einen hinreichend gleichmäßigen Hintergrund.

Strichstärken pro OCR-Wort liefern Hinweise auf Hervorhebungen für die Übersetzung. Bergamot überträgt sie über Wortausrichtung, Ollama erhält sie in der geordneten Blasenliste. Der Satz misst die hervorgehobenen Wörter mit ihrem eigenen Schriftschnitt. Bei Platzmangel erhält Ollama einen Kurzauftrag mit den benachbarten Blasen. Für die vollständige Fassung steht bei Bedarf ein engerer Satz innerhalb der sicheren Maske zur Verfügung.

Ollama prüft die Quellsprache und Fortsetzungen zwischen benachbarten Blasen in einer eigenen Anfrage. Erst anschließend verarbeitet es die Gruppen als Übersetzungseinheiten und verteilt den deutschen Text auf die ursprünglichen IDs. Die Gruppierung ist seitenweise, nutzt den Kapitelkontext und bleibt über Anfragegrenzen innerhalb der Seite erhalten. Das Transkript wird im Ergebnis der Seite gespeichert.

ChatGPT und Ollama verwenden dasselbe Transkript. ChatGPT prüft und übersetzt kompakt in einer Anfrage pro Blasenblock mit begrenzten Kontextausschnitten. Der ChatGPT-Adapter verwendet den offiziellen Codex App Server per stdio. Dieser verwaltet Anmeldung, Modellauswahl und den Zugang zu den Responses. Vor jedem Modellaufruf prüft der Adapter den Kontotyp und das enthaltene Kontingent. Geräte ohne ChatGPT-Anmeldung können weiterhin lokale Modelle wählen. Ein Auftrag speichert seine Modellauswahl in der Warteschlange.
