# Universal Manga Translator

Bei lokalen Importen kannst du für westliche Comics **Dialoge von links nach rechts lesen** aktivieren. Die App übernimmt die Auswahl für Vorschau und Verarbeitung. Die Reihenfolge der Bilddateien bleibt gleich.

[Produktstand, offene Funktionen und nächster vorgeschlagener Kapiteltest](ROADMAP.md)

Der Prototyp übersetzt lokale Mangaseiten nach Deutsch und exportiert verlustfreie PNG-Seiten sowie ein PDF. Bilder, Ordner, CBZ, ZIP und PDF können direkt eingelesen werden. Lokale Übersetzungsmodelle funktionieren nach der Einrichtung offline. Optional steht eine ChatGPT-Anmeldung für das im Abo enthaltene Codex-Kontingent zur Verfügung.

Die Windows-Oberfläche unterstützt lokale Kapitel, die MangaDex-Suche, eine Bibliothek und die persistente Warteschlange. Die Warteschlange zeigt pro Kapitel den Fortschritt von Download bis PDF. Über **Seiten prüfen** (Warteschlange) oder **Seitenvergleich** (Bibliothek) stehen Original und deutscher Satz nebeneinander. OCR-Rahmen lassen sich anklicken; der Inspektor zeigt Lesung, Übersetzung und Status. **OCR wiederholen** startet für diese Seite eine frische Erkennung im bestehenden Auftrag und führt anschließend Übersetzung, Textersatz und PDF-Export automatisch weiter. Reine Textersatz-Tests benötigen keine neue Erkennung, wenn eine vollständige Lesung und Übersetzung vorhanden sind. Die Ansichten sind scrollbar. Infotexte und OCR-Ausgaben lassen sich mit der Maus markieren; in Tabellen ohne eigenes Aktionsmenü ist der vollständige Zelltext per Rechtsklick erreichbar. Die CLI bleibt verfügbar. Der native Android-Reader folgt in einem späteren Meilenstein. Den aktuellen Stand und die Abnahmegrenzen dokumentieren [ROADMAP.md](ROADMAP.md), [RESEARCH.md](RESEARCH.md) und [KNOWN_ISSUES.md](KNOWN_ISSUES.md).


In der **Bibliothek** stehen Kapitel schon nach dem Herunterladen der Bilder, nicht erst nach dem PDF-Export. Ein Doppelklick öffnet das vorhandene PDF oder den Bilderordner. Markiere Kapitel per Mausziehen, Strg oder Shift und wähle **Dateien löschen …** oder **Entf**, um die genannten PDF- und Bilddateien nach einer Bestätigung dauerhaft vom Datenträger zu entfernen. Dabei werden auch leere Kapitelordner samt eindeutig zugehörigen Berichten oder Downloadlisten entfernt. Externe Importquellen, fremde Dateien im Ordner und Originale, die andere Aufträge brauchen, sind geschützt; Serien- und Bibliotheksordner bleiben erhalten. Aktive Aufträge können dabei nicht gelöscht werden. **Entf** in der Warteschlange bleibt dagegen ein rückgängig machbares Ausblenden ohne Dateilöschung.

## Installation unter Windows

1. Lade das [Projekt als ZIP](https://github.com/theTscheZ/Universal-Manga-Translator/archive/refs/heads/main.zip) herunter und entpacke es vollständig in einen beschreibbaren Ordner.
2. Starte `setup.cmd` per Doppelklick. Für fehlende Programme verwendet das Skript WinGet. Windows kann für systemweite Installationen eine Bestätigung verlangen. Falls WinGet fehlt, installiere oder aktualisiere den [App-Installer von Microsoft](https://aka.ms/getwinget).
3. Sobald der Einrichtungstest bestanden ist, starte **`start.cmd`** per Doppelklick. Unter **Entdecken** kannst du nach einem Manga suchen oder einen Titel- oder Kapitellink von MangaDex einfügen. Wähle die Kapitel und anschließend **Auswahl verarbeiten**.

In der Warteschlange siehst du die laufende Phase, Seitenfortschritt und Fehler. Die fertigen PDFs öffnen sich aus der Bibliothek. Auf der Manga-Seite bleiben Status wie „Abgebrochen“ leer, sobald keine Kapitelbilder und kein PDF mehr vorhanden sind. Die Warteschlange bzw. der Verlauf behalten den Auftrag. **Entdecken → Neu verarbeiten** lädt das ausgewählte Kapitel neu und führt alle Schritte mit den aktuellen Einstellungen erneut aus, ohne frühere PDFs zu überschreiben. Bereits laufende oder eingereihte Kapitel werden dabei übersprungen. Der Dateiimport und der Soundeffekt-Schalter sind auch in der Oberfläche verfügbar. Du kannst weiterhin PowerShell verwenden:

```powershell
.\manga.cmd "C:\Manga\Kapitel 01.cbz" -o ".\out\Kapitel 01"
```

Das Skript ist für Windows 10/11 x64 ausgelegt. Es verwendet vorhandenes Python 3.12 x64, Node.js ab 20 mit npm, Tesseract 5 und die Codex CLI, sofern sie vorhanden sind. Es richtet die Projektumgebung ein, lädt Modelle und Schriften und prüft die komplette Kette an einer englischen Testseite. Du kannst es nach Updates erneut ausführen. Für einen unbeaufsichtigten Aufruf ohne die abschließende Pause von `setup.cmd` nutze:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Bei einer manuellen Installation außerhalb der üblichen Pfade kannst du der CLI `--tesseract "C:\Pfad\tesseract.exe"` oder `--node "C:\Pfad\node.exe"` übergeben. Im Entwicklungsrechner wurden der PowerShell-Code, die Windows-Paketauflösung und der Einrichtungstest geprüft. Ein Lauf der Installer auf einem Windows-PC steht aus.

### Kapitel in einzelnen Schritten verarbeiten

Standardmäßig bleiben alle Schritte automatisch: Download → Texterkennung → Übersetzen → Text ersetzen → PDF exportieren. Lokal importierte Kapitel brauchen keinen Download. Vorhandene deutsche Kapitel können weiterhin ohne OCR und Übersetzung übernommen werden.

- **Einstellungen → Text ersetzen → Text am Rand trotzdem einsetzen** erlaubt lokales Übermalen, wenn sicher erkannte Buchstaben direkt an Zeichnung grenzen. Standardmäßig aus. Ist nur der Rand blockiert, genügt ein Neustart ab **Text ersetzen**; war die alte Lesung unvollständig, zuerst die betroffene Seite ab **Texterkennung** neu verarbeiten. Fertige PDFs ändern sich erst nach einem bestätigten Neustart.
- Tabellenspalten passen sich an den breitesten Inhalt der aktuellen Liste an, auch außerhalb des sichtbaren Ausschnitts. Ziehen am Spaltentrenner stellt eine eigene Breite ein; Doppelklick darauf stellt die automatische Breite wieder her. In Bibliothek und Warteschlange sortiert ein Klick auf den Spaltenkopf aufsteigend, ein weiterer absteigend. Das ändert nur die Ansicht, nicht die Ausführungsreihenfolge.
- In **Entdecken** lädt **Nur herunterladen** die ausgewählten Kapitel und stoppt danach. In der **Warteschlange** markierst du mehrere Kapitel mit einem Auswahlrahmen per Mausziehen, Shift-Klick oder Strg-Klick. Die Auftragsvorschau rechts wechselt nur bei einem einzelnen Klick oder bei Tastaturnavigation; die Anzahl markierter Aufträge steht unten rechts. Links unten erscheint die letzte Rückmeldung der App, nicht der Auftragsfortschritt. Ein Klick in die freie Fläche oder Esc hebt die Auswahl auf. Ein Rechtsklick auf ein Kapitel (oder Shift+F10) zeigt je nach Status direkte Aktionen wie **Weiter**, **Pausieren**, **Fortsetzen** und **Seiten nebeneinander prüfen**. Ein Rechtsklick auf eine bereits markierte Zeile behält die Mehrfachauswahl. **Entf** entfernt nur die markierten Aufträge. Aktive Aufträge werden nach Rückfrage pausiert. Unter **Verlauf → Ausgeblendete Einträge** kannst du sie wiederherstellen. PDFs, Originalbilder und gespeicherter Fortschritt bleiben erhalten. Fehlende Voraussetzungen werden nie heimlich ausgeführt; die Tabelle zeigt den nächsten möglichen Schritt.
- Unter **Einstellungen → Automatische Schritte für neue Aufträge** legst du fest, wo der automatische Lauf stoppt. **Nach Einstellungen weiter** führt den nächsten Schritt und alle direkt folgenden angehakten Schritte aus. **Alles automatisch** erledigt für die Auswahl alle noch offenen Schritte unabhängig von den Häkchen.
- **Original öffnen** öffnet die Quelldatei bzw. heruntergeladenen Seiten. **OCR / Übersetzung ansehen** zeigt zu jedem Text, ob er nur erkannt, übersetzt oder tatsächlich eingesetzt wurde, und nennt bei unveränderten Stellen den Grund. Eine erneute Verarbeitung beginnt nicht von vorne: OCR, Übersetzungen und fertige Seiten werden separat gespeichert.
- **Text ersetzen** und der **PDF-Export** verwenden nur gespeicherte Ergebnisse und rufen kein Übersetzungsmodell auf. Bei einem MangaDex-Kapitel bleiben die heruntergeladenen Originale als **Originalseiten** im fertigen Kapitelordner erhalten.

### Ab einem Schritt neu starten

In der Warteschlange einen Auftrag markieren und **Schritt wiederholen …** oder die Schrittauswahl neben **Seiten** nutzen. In der Bibliothek heißt die Schaltfläche **Ab Schritt neu starten**. Leer bedeutet das ganze Kapitel, sonst sind z. B. `2, 4–6` oder `8–` möglich. Nach der Bestätigung verwirft die App für diese Seiten nur die Daten ab dem gewählten Schritt. Originalbilder bleiben erhalten. Ein gerade laufender Schritt beendet seine aktuelle Arbeitseinheit, bevor die Warteschlange den Neustart übernimmt. Danach läuft der Auftrag automatisch bis zum PDF. Das PDF wird am bisherigen Ziel neu geschrieben; es entsteht keine Testkopie. Vorhandene ältere Testkopien bleiben erhalten. Der interne Ordner `.manga-work` bündelt unfertige Arbeitsstände, ohne einen Hash an neue Kapitelnamen anzuhängen.

Verbundene, gestufte Doppelkästen bekommen beim Textersatz zwei getrennte Satzflächen: oben rechts zuerst, unten links danach. Beide Textblöcke werden in ihren jeweiligen Kästen zentriert und dürfen den freien Platz an der Verbindung mitnutzen. Nur wenn sie kollidieren würden, trennt sie eine unsichtbare Layoutgrenze.

Der Textersatz probiert passende Zeilen und gut lesbare Schriftgrößen innerhalb der vorhandenen Textmasken. Mit der neuen, lokal installierten Pyphen-Abhängigkeit kann er lange deutsche Wörter nach Wörterbuch trennen, statt die Schrift unnötig zu verkleinern. Bei einem bestehenden Checkout einmal **`setup.cmd`** ausführen oder nur `pyphen==0.19.0` in die Projektumgebung installieren. Sicherheitsgrenzen für schlecht lokalisierte Buchstaben bleiben unverändert.

### Verlauf und heruntergeladene Modelle

- **Verlauf:** Nach Manga, Kapitel oder Status suchen. Einträge einzeln, gemeinsam oder alle angezeigten Einträge ausblenden. Unter **Ausgeblendete Einträge** lassen sie sich wiederherstellen. PDFs, Originale, Berichte und Übersetzungsgedächtnis bleiben unverändert.
- **Modelle:** Vorhandene lokale Downloads samt Größe ansehen und nach Bestätigung löschen. Ollama-Modelle sind mit anderen Apps geteilt; die angezeigte Größe ist nicht zwingend der freigegebene Speicher (Modelle können Dateien teilen). Beim Öffnen der Ansicht werden keine Modelle geladen oder installiert.
- **Warteschlange:** Der eigene Schalter oben pausiert die gesamte Warteschlange bis zum nächsten sicheren Zwischenstand. Er hält auch neue Aufträge zurück und bleibt nach einem Neustart der App aktiv. Beim Fortsetzen läuft der unterbrochene Auftrag zuerst weiter; einzeln pausierte Aufträge bleiben pausiert. In den weiteren Aktionen gilt: Ohne Auswahl pausiert **Pause** alle laufenden und eingereihten Aufträge, **Abbrechen** fragt nach Bestätigung für alle offenen Aufträge, und **Fortsetzen** nimmt den zuletzt bearbeiteten pausierten oder fehlgeschlagenen Auftrag. Mit Auswahl gilt die Aktion nur für diesen Auftrag. Ein laufender Verarbeitungs- oder Download-Schritt darf noch fertig werden; bestehende Checkpoints bleiben erhalten. **Fortsetzen** verwendet die gespeicherte Texterkennung und bereits übersetzte Seiten weiter. Unter Windows liegen die Texterkennung und Übersetzungsentwürfe in `%LOCALAPPDATA%\UniversalMangaTranslator\queue.sqlite3`. Das Übersetzungsgedächtnis früherer Kapitel liegt dort ebenfalls und bleibt beim Neuverarbeiten als Kontext erhalten.

## Privater Online-Katalog

Der optionale [Supabase-/Backblaze-Katalog](CLOUD_CATALOG.md) übernimmt markierte PDFs über „Online hochladen“ oder nach Aktivierung automatisch bei neuen Exporten. Die lokale Verarbeitung funktioniert weiterhin ohne Cloud-Konto. Neue PDFs werden beim Export verlustfrei verkleinert, wenn eine kleinere Fassung möglich ist.

## Mit ChatGPT anmelden

Das Windows-Setup verwendet eine vorhandene Codex CLI oder installiert sie einmalig über WinGet. Falls die App schon eingerichtet ist und nur Codex fehlt, reicht erneut `setup.cmd` oder gezielt `winget install --id OpenAI.Codex --exact`. Für eine rein lokale Einrichtung kannst du `.\setup.cmd -SkipCodex` nutzen. Öffne **Einstellungen → Mit ChatGPT anmelden** und schließe die Anmeldung im Browser ab. Die App verwendet die von Codex verwaltete Anmeldung. Wähle unter **ChatGPT-Modell** aus der Liste deines angemeldeten Kontos und klicke **Speichern**. **Liste laden** fragt nur den Modellkatalog ab. **Modell testen** prüft Zugriff und Kontingent mit einem englischen Beispielsatz und zeigt Ausgangstext und Übersetzung.

Voreingestellt ist **GPT-6 Luna** mit Denkstufe **Gering** und Standardgeschwindigkeit. Falls es in deinem Modellkatalog fehlt, kannst du ein verfügbares ChatGPT-Modell ausdrücklich auswählen. Ein fehlender Login, ein fehlendes Modell oder ein fehlendes oder unklar abgerechnetes Kontingent wird als Fehler angezeigt. Zusatzguthaben, API-Schlüssel und automatische Modellwechsel sind für diesen Modus gesperrt. Die automatisierte Nutzung läuft über den Codex App Server und dessen Responses-Anbindung. Das Kontingent normaler ChatGPT-Unterhaltungen lässt sich damit nicht verwenden. [Offizielle App-Server-Dokumentation](https://developers.openai.com/codex/app-server/)

ChatGPT erhält den erkannten Quelltext, die Blasenpositionen, das kapitelbezogene Glossar und passende Kontextnotizen. In der Warteschlange bündelt die App bis zu fünf benachbarte offene Seiten pro Anfrage und bevorzugt Blöcke mit mindestens drei Seiten; kleinere Blöcke sind bei Restseiten oder an Textgrenzen möglich. Die App prüft jede Antwort anhand von Seiten- und Blasen-ID und speichert die Ergebnisse weiter pro Seite. Unpassende IDs lösen einzelne Seitenanfragen aus. Einzeltests bleiben auf den ausgewählten Seiten; lokale Übersetzungsmodelle nutzen weiterhin ihren bisherigen Ablauf. OCR, Satz und PDF-Export laufen auf dem PC. Für ChatGPT oder alternative lokale Modelle lässt sich die Windows-Grundeinrichtung ohne Bergamot mit `.\setup.cmd -SkipBergamot` durchführen.

## Welches lokale Modell soll ich wählen?

- **Qwen3 4B** ist die erste Wahl für die meisten PCs mit rund 8 GB RAM. Der Download belegt rund 2,5 GB.
- **Qwen3 8B** ist die Empfehlung der App ab rund 16 GB RAM. Der Download belegt rund 5,2 GB.
- **Bergamot** funktioniert mit der normalen Installation und ist die leichtere Option für PCs mit wenig freiem Speicher.
- **Gemma 3** steht als weitere lokale Option zur Auswahl. Eigene lokale Ollama-Modellnamen lassen sich im selben Feld eingeben.

Öffne **Einstellungen** und klicke auf **Empfehlung auswählen**, dann auf **Modell einrichten**. Die App verwendet vorhandenes Ollama oder installiert es unter Windows bei Bedarf über WinGet. Anschließend lädt sie das gewählte Modell und speichert es für neue Aufträge. **Modell testen** übersetzt einen Testsatz. Auf einem PC ohne unterstützte GPU läuft Ollama auf der CPU und kann länger brauchen. Die RAM-Angaben sind Richtwerte. Die Modellübersetzung läuft lokal. Ollama erhält die Blasen in Lesereihenfolge und kann zusammengehörige Satzteile gemeinsam übersetzen. Bergamot übersetzt die Texte zunächst einzeln und prüft anschließend zusammengehörige Satzteile. Bei englischen Dialogen helfen eigene Stilnotizen im Manga-Kontext, etwa „Gesprochenes Deutsch. Freunde duzen sich.“ Die App berücksichtigt sie ab dem angegebenen Kapitel.

Unter **Manga-Kontext** kann ein Ordner mit der Originalschrift hinterlegt werden. Benenne die vier Schnitte `Regular.ttf`, `Bold.ttf`, `Italic.ttf` und `BoldItalic.ttf`. In der CLI entspricht das `--font-directory PFAD`. Ohne hinterlegte Schrift verwendet die App Comic Neue. Bei Platzmangel versucht Ollama eine kurze Fassung im Kontext. Die App prüft die ganze Satzgruppe erneut, wenn einzelne Blasen zu wenig Platz bieten. Unleserlich kleiner Text wird nicht gesetzt und erscheint im Bericht.

Der Ollama-Modus prüft den OCR-Text und zusammengehörige Blasen vor der Übersetzung. In `report.json` enthält `dialogue_transcript` je Seite die Blasen-ID, den gelesenen und den geprüften Text, Satzgruppen und Unsicherheiten. Über `bubble_index` lässt sich die deutsche Fassung der zugehörigen Blase im selben Bericht finden. Bei fehlgeschlagener Transkriptprüfung bleibt der OCR-Text erhalten.

Alternativ installiere Ollama und lade das Modell selbst:

```powershell
winget install --id Ollama.Ollama --exact
ollama pull qwen3:4b
```

Danach kannst du `qwen3:4b` in den Einstellungen auswählen und speichern oder bei einem CLI-Auftrag mit `--ollama-model qwen3:4b` angeben.

## Installation unter Linux

Vorausgesetzt sind Python 3.12 mit venv, Node.js mit npm und Tesseract 5 aus der Paketverwaltung.

```bash
./scripts/setup.sh
.venv/bin/python -m manga_translator "/pfad/zum/kapitel" -o out/kapitel
```

Das Setup lädt OCR- und Übersetzungsmodelle, WASM und Schriften. Diese belegen zusammen rund 330 MiB zuzüglich der Python-Abhängigkeiten. Es speichert die Modelle in `node_modules/` und `.assets/`.

## Eingabe und Ausgabe

- `--source auto` ist der Standard. `--source en`, `ja` oder `zh` fixiert die Ausgangssprache. Koreanische OCR wird von Baberu nicht unterstützt.
- `--direction rtl` ist der Standard. `--direction ltr` ändert die Reihenfolge der Textblöcke innerhalb einer Zeile.
- Bildnamen werden numerisch sortiert. Ein PDF wird mit 150 dpi gerastert. Ein neues Kapitel braucht ein freies Zielverzeichnis.
- Die PDF heißt beispielsweise `Kapitel 7 – Der Turm.pdf`. Windows erlaubt im Dateinamen keinen Doppelpunkt. Lokale Importe haben Felder für Kapitelnummer und Kapiteltitel. Ordner erhalten lesbare Namen. Falls ein Ordnername schon belegt ist, wird er durchnummeriert.
- Standardmäßig bleiben nach dem Export die PDF und `report.json` erhalten. Für Einzelbilder aktiviere unter **Einstellungen** die Option **Einzelne Seitenbilder zusätzlich zum PDF behalten** oder nutze `--keep-pages` in der CLI. Der Bericht enthält Sprache, OCR-Ergebnisse, Auslassungen und Laufzeiten.
- Der Textersatz nutzt bei Platzmangel einen kleineren Innenabstand und kann die Schrift moderat verkleinern. Bei bestätigtem, freistehendem Text trennt ein zusätzlicher Versuch die vollständige Schrift von durchgehenden Haar- oder Panellinien im erkannten Rechteck. Nicht lokalisierte oder weiterhin nicht lesbar einsetzbare Texte bleiben unverändert. Auch eine stabile Baberu-Lesung kann einen Lesefehler enthalten. Die Konsolenausgabe zählt die tatsächlich ersetzten Regionen.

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

## Fehlende Sprechblasen

Bei englischen Seiten kann die erweiterte Texterkennung kontrastreich umrandeten, freistehenden Text auch ohne Zusatzdetektor verarbeiten. Bei schwarzen freistehenden Zeilen kann ein Zusatzdetektor wie Koharu den Bereich liefern; eine engere Buchstabenmaske schützt dabei angrenzende Linien. Bei Randtinte versucht sie einen separat lesbaren, sicher lokalisierbaren Zeilenblock; Buchstaben, die mit Zeichnungen verbunden sind, bleiben stehen. Stufenförmig verbundene Textkästen beginnen beim Satz möglichst im oberen rechten Teil und fließen dann nach unten links; normale Blasen bleiben zentriert.

Baberu prüft eindeutige englische Lesungen in klar abgegrenzten Blasen nicht mehr doppelt. Dafür müssen das Modell selbst und die Positionen der Wörter ausreichend sicher sein. Unsichere Blasen, Zusatzdetektor-Funde und andere Sprachen behalten den bisherigen Prüfpfad. Unter **Einstellungen → Baberu: immer nachprüfen (langsamer)** lässt sich die frühere Prüfweise jederzeit einschalten. Die Einstellung gilt für die OCR-Vorschau und neue Aufträge.

**GPU für die OCR** ist unter **Einstellungen → NVIDIA-GPU für Koharu und Baberu verwenden** standardmäßig aktiv. Auf Windows mit NVIDIA einmal **NVIDIA-GPU einrichten** klicken und die App neu starten. Die Einrichtung lädt ca. 1,8 GB CUDA/cuDNN getrennt von der CPU-Installation. Koharu und die Bildverarbeitung von Baberu nutzen CUDA, sofern verfügbar. Die Buchstabenausgabe und Tesseract bleiben auf der CPU. Bei einem CUDA-Fehler wechselt das betroffene Modell zur CPU. Vorschau, Warteschlange und Protokoll zeigen die tatsächlich verwendeten Geräte. Gespeicherte Ergebnisse bleiben erhalten. Für einen neuen Lauf ab Texterkennung neu starten. In der CLI richtet `python -m manga_translator ocr-gpu-install` die GPU ein und `--no-ocr-gpu` schaltet sie für die OCR aus.

Unter **Einstellungen → Zusatzdetektor** kannst du weiterhin den bisherigen Comic-Textdetektor verwenden oder **Koharu Layout HighRes** wählen. Klicke einmal auf **Detektor einrichten** (ca. 175 MB Modell plus ONNX Runtime, falls es noch fehlt). Die Auswahl gilt für die Vorschau und neue Kapitelaufträge. Die Verarbeitung läuft lokal auf der CPU. Mit **Koharu vor Filtern** in der Vorschau kannst du dessen Dialog- und SFX-Vorschläge prüfen. SFX bleiben standardmäßig erhalten. Unsichere OCR und unsichere Textentfernung lassen die Vorlage weiterhin stehen. Koharu ist nur der Detektor, kein Ersatz für die OCR und kein Inpainting-Modell.

Unter **Dateiimport → Texterkennung prüfen** öffnest du eine Originalseite. Bei Ordnern, Archiven und PDFs wählst du die Seitennummer (ab 1). Die Vorschau verwendet die gewählte Ausgangssprache und den gewählten Zusatzdetektor. Grüne Rahmen zeigen gelesenen Text, gelbe unsichere oder übersprungene Regionen. Ob sich der Text auch sicher ersetzen lässt, steht separat in den Details. Ein Klick zeigt den Originaltext und ggf. den Grund. Die Vorschau läuft lokal, startet keinen Kapitelauftrag, ändert keine Dateien und benötigt kein ChatGPT-Kontingent. Ein fehlender OCR-Rahmen bedeutet, dass die Stelle nicht bis zur OCR kam. In der Ebene des jeweiligen Zusatzdetektors vor Filtern siehst du Modellvorschläge ab 10 % Modellwert: blau für weitergegebene, orange für verworfene. Der Klick zeigt Modellwert und Filtergrund. Diese Ebene betrifft nur den ausgewählten Zusatzdetektor, nicht die geometrische Basissuche.

Die Texterkennung läuft vor der Übersetzung. Qwen kann erkannte Dialoge flüssiger formulieren und in den Kapitelzusammenhang einordnen. Übersehene Blasen brauchen eine bessere Texterkennung.

Die Standarderkennung berücksichtigt kleinere und graue, umrandete Blasen. Für zusätzliche Textbereiche wähle unter **Einstellungen → Zusatzdetektor** den Comic-Textdetektor und klicke **Detektor einrichten**. Es lädt rund 95 MB. Der Detektor schlägt unter anderem freistehenden Text auf hellem, einheitlichem Hintergrund vor. Bereiche mit unsicherem Hintergrund bleiben geschützt. In der CLI kann das installierte Modell mit `--comic-detector` ausgewählt werden.

**Baberu** liest die Texte für Vorschau und Kapitel. Falls es fehlt, wähle **Einstellungen → Baberu einrichten** (ca. 122 MB), oder `python -m manga_translator baberu-install`. **Rahmen mit Baberu lesen** funktioniert auch mit orangefarbenen Detektor-Vorschlägen und zeigt die direkte Lesung.

Tesseract liefert die Wortpositionen. Bei mehrzeiligen englischen Dialogen auf weißem Grund kann die erweiterte Erkennung mit Koharu zusätzlich die Tesseract-Lesung mit Baberus Wörtern vergleichen. Für abweichende Wörter liest Baberu die Zeile bei Bedarf mit anderem Rand erneut. Nur wenn beide Programme die Wörter bestätigen, darf diese Prüfung eine strittige Lesung ersetzen. Die Funktion verwendet die vorhandenen lokalen Sprachdaten.

**Gemma 3** prüft unsichere Lesungen lokal auf Sprachplausibilität, auch wenn die Positionen zum sicheren Ersetzen fehlen. Einrichtung über **Einstellungen → Lokalen OCR-Check einrichten**. Plausibler Text wird in der Vorschau grün. Ohne sichere Positionen bleibt das Original im PDF trotzdem unverändert. ChatGPT ist am OCR-Check nicht beteiligt.

## Kapitelkontext und Glossar

In **Bibliothek** und **Warteschlange** wählst du ein oder mehrere Kapitel desselben Mangas und öffnest **Manga-Kontext** direkt oder per Rechtsklick. Der Dialog ist auch beim ausgewählten MangaDex-Titel und im **Dateiimport** verfügbar. Dort kannst du Begriffe im Format `Original = Deutsch` festlegen und Wiki-Links oder eigene Notizen hinterlegen. Weise jeder Notiz das früheste spoilerfreie Kapitel zu. Nutze bei lokalen Importen denselben Manga-Titel und gib eine Kapitelnummer an, damit frühere Kapitel und Notizen zugeordnet werden.

Auch eingereihte Kapitel laden Glossar und Notizen beim nächsten Übersetzungsschritt. Die Schrift wird beim nächsten Einsetzen geladen. Für bereits bearbeitete Seiten wähle **Ab Schritt neu starten** und den frühesten Schritt, den du wiederholen möchtest. Geänderte OCR benötigt einen Neustart ab **Texterkennung**. Das Speichern des Manga-Kontexts allein verändert keine fertigen Seiten.

Bergamot ist die voreingestellte lokale Übersetzung. Sie verwendet ein Glossar und übernimmt bereits übersetzte, identische Dialoge aus dem Übersetzungsgedächtnis. Mit `--series "Meine Serie" --chapter 2` speichert der Auftrag Dialoge und Begriffe für spätere Kapitel derselben Serie. Beim Übersetzen eines früheren Kapitels werden neuere Einträge ausgefiltert. Wiederholt gleich geschriebene Namen können als Begriffe übernommen werden.

Mit `--glossary glossar.json` kannst du Begriffe vorgeben:

```json
[
  {"language": "en", "source": "Watchtower", "target": "Wachturm"}
]
```

Für ein Modell, das beim Formulieren den erkannten Kapiteltext, vorangegangene Dialoge und Kontextnotizen berücksichtigt, starte lokal [Ollama](https://ollama.com/download) und verwende ein bereits installiertes Modell:

```powershell
.\manga.cmd ".\Kapitel 02.cbz" -o ".\out\Kapitel 02" --series "Meine Serie" --chapter 2 --ollama-model qwen3:4b --glossary ".\glossar.json"
```

Optional kann der lokale Ollama-Modus mit `--context kontext.json` kapitelgebundene Notizen berücksichtigen. Jedes Element hat `text`, `known_by` und optional `source`. `known_by` ist das früheste Kapitel, für das die Notiz spoilerfrei ist. Der Wiki-Befehl speichert den Artikeltext einer öffentlichen MediaWiki-Seite:

```powershell
.\manga.cmd wiki "https://de.wikipedia.org/wiki/Manga" --known-by 2 -o ".\kontext.json"
```

Wähle die Kapitelgrenze nach dem Inhalt des gesamten Artikels. Mit `--append` kannst du weitere Quellen mit eigener Kapitelgrenze zur Datei hinzufügen. Kapitelaufträge lesen die gespeicherte Datei lokal und verwenden die Textstellen, die am besten zu den aktuellen Dialogen passen. Importiere bestehende Wiki-Links erneut, um die bisher gespeicherte Einleitung durch den Artikeltext zu ersetzen.

## Reproduzierbaren Vergleich erzeugen

Die Demoseiten werden aus eigenen Zeichnungen und Texten erzeugt. Unter Linux nutzt das Skript für die Ostasien-Zeichen standardmäßig `NotoSansCJK-Regular.ttc`. Mit `--cjk-font` ist eine andere CJK-Schriftdatei möglich. Für den japanischen Vertikalsatz braucht Pillow RAQM.

```bash
.venv/bin/python scripts/make_demo.py demo-output/original
.venv/bin/python -m manga_translator demo-output/original -o demo-output/de --keep-pages
.venv/bin/python scripts/verify_demo.py demo-output/original demo-output/de --comparison demo-output/vergleich.png
```

Der Prüfskriptlauf vergleicht Seitenanzahl, Pixel außerhalb der Dialogzonen, markierte Soundeffekte und die eingebetteten PDF-Bilder. Für sprachliche Qualität dient zusätzlich der Vergleich von Quelltext und deutscher Ausgabe in [RESEARCH.md](RESEARCH.md).
