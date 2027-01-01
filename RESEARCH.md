# Recherche und CPU-Benchmark

## Beelzebub, Kapitel 1 bis 3 · Vergleich mit 9356a55

Kapitel 2 und 3 vor den Änderungen mit eigenen Prüfpunkten und vollständigem lokalen Erstlauf über DesktopService, Koharu und Baberu-Bild auf CUDA, Bergamot und aktivierter Randoption. 27 Seiten in 265,3 s und 23 Seiten in 274,2 s. Für Kapitel 1 diente der vorhandene Lauf als Ausgangspunkt. Frische OCR auf 2, 3, 34, 36 und 57, danach die erweiterte Fußzeile auf 2 erneut mit CPU-Wortgruppen. Der erste CUDA-Versuch las zwei Wörter abweichend. Die übrigen Seiten verwenden gespeicherte Analysen. Die Analysen enthalten 1509, 921 und 1024 Baberu-Lesungen.

Die abschließende Prüfung wendet den Schutz schräger Rufe auf die gespeicherten Analysen aller 108 Seiten an. Neue Übersetzung und Satz mit lokalen Modellen, 99,7 / 33,9 / 34,1 s. Seite 6 danach mit korrigierter Randmaske im bestehenden Auftrag neu gesetzt. Alle PDF-Seiten geladen und Abmessungen geprüft. Bilddifferenzen gegen die bisherigen PNGs auf 13, 3 und 5 Seiten. Die Ersetzungszahlen sind keine Erkennungsquote.

| Kapitel | Eingesetzt vorher → jetzt | Platzfehler | Randblockaden |
|---|---|---|---|
| 1 | 363 → 370 | 6 → 0 | 5 → 4 |
| 2 | 211 → 210 | 2 → 0 | 10 → 10 |
| 3 | 163 → 163 | 1 → 0 | 11 → 11 |

Kapitel 1 gewinnt fünf zuvor zu enge Dialoge, Fußzeile, Großschrift über Strahlen, freie Zeilen neben einem Geräusch und den Wortanfang in einer separaten Blase. Zwei zuvor eingesetzte Geräusche und ein vorher zu enges Geräusch bleiben erhalten. Auf 34 fehlte bereits im Quelltext ein Anfangsbuchstabe, auf 7 kam das englische Wort erst durch die Übersetzung in den Zielsatz. Auf 3 ist der große Schriftzug im manuellen Gesamtausschnitt lesbar. Die automatische Segmentierung erfasst nur einen Teil und das Motiv erfüllt die Voraussetzungen der Hintergrundrekonstruktion nicht.

Kapitel 2 gewinnt einen Dialog und schützt zwei vorher ersetzte Geräusche. Ein weiterer Ruf bleibt bis auf Großschreibung identisch. Kapitel 3 gewinnt einen Listeneintrag und lässt einen nur in der Großschreibung veränderten Namen stehen. Alle fünf zurückgestellten Geräuschrechtecke aus Kapitel 1 und 2 sind pixelgleich mit dem Original. Keine vollständige manuelle Transkription. Vollständige Suite vor der letzten Strichkorrektur mit 486 bestandenen und vier übersprungenen Tests, danach 152 gezielte Tests bestanden.

## Beelzebub, Kapitel 1 · automatische Windows-Warteschlange

Englische Fassung über die MangaDex-Schnittstelle, 58 Seiten, lokale Bergamot-Übersetzung mit Serienglossar, Randersetzung aktiv und SFX-Übersetzung aus. Der vollständige Erstlauf auf c15f893 dauerte 539,6 s mit Koharu und Baberu-Bildencoder auf CUDA und 1499 Baberu-Lesungen. Abschluss mit Warnungen. Lokale Daten unter %USERPROFILE%/Manga-Pruefungen/Beelzebub-c15f893.

Die vor der jeweiligen OCR notierte Stichprobe umfasst 38 Texte auf elf Seiten. 37 wurden alphanumerisch richtig gelesen und 36 sichtbar ersetzt. Die kleine Pfeilbeschriftung auf 24 wurde in der Vorschau zunächst falsch abgeschrieben und am Original korrigiert, sie fehlt in beiden Ausgaben. Die Stichprobe enthält die später gefundenen Fehlstellen auf anderen Seiten nicht.

Vier Seiten mit der überarbeiteten Erkennung über die Wiederaufnahme auf CPU neu verarbeitet (216,5 s), vier weitere Seiten lokal neu übersetzt und gesetzt (13,4 s). Das Ergebnis ist ein gemischter Lauf. 363 statt 359 Ersetzungen, fünf Randblockaden und sechs statt sieben Platzprobleme. Die drei vorher schon bei der Erkennung zurückgestellten Absätze auf 9, 18 und 46 sind vollständig gesetzt. Die Beschriftung auf 14 wurde vervollständigt. Auch ein Menüeintrag kam im CPU-Lauf hinzu, der Anteil des Gerätewechsels daran ist offen. Die verdoppelten Ausrufe auf 15 und 34 entfielen. Der kürzere Text auf 30 passt weiterhin nicht. Auf 57 passt die Antwort nach dem lokalen Wiederholungscheck, verliert jedoch ihre Dehnung.

Beide PDFs mit 58 lesbaren Seiten geprüft. Auf sieben Seiten änderten sich Pixel, die betroffenen Ausschnitte wurden visuell verglichen. Die übrigen 51 Satzbilder blieben pixelgleich. Der Vergleich der Detektormasken für freie Schrift auf den 58 Seiten zeigte Änderungen nur auf 14, auf den 24 früheren Schwarzweiß-Kontrollseiten keine. 136 gezielte Tests bestanden.

## Zeilenanfänge und Randkontakt

Erneuter vollständiger Lauf aus den 24 Originalbildern des privaten Schwarzweißbestands mit Koharu und Baberu-Bildencoder auf CUDA, lokaler Bergamot-Übersetzung und aktivierter Randersetzung. 363,4 s, 1274 Baberu-Lesungen. Abschluss mit Warnungen. 221 statt 218 Ersetzungen, zwei statt fünf Randblockaden. Die PDF lässt sich mit allen 24 Seiten öffnen. Die nachträglich abgesicherte Satzfläche und Positionsprüfung wurden mit den gespeicherten Übersetzungen auf allen 24 Seiten pixelgleich nachgetestet. Vollständige CPU-Tests während der Entwicklung mit 474 bestanden und vier übersprungen, abschließend 53 gezielte Tests bestanden.

19 Seiten pixelgleich zum Kapitel auf 6d94e38. Alle fünf veränderten Stellen im Bild geprüft. Drei neu eingesetzte Absätze (10, 14, 23), leicht geänderter Satz auf 9 und vollständige Wortfortsetzung auf 19. Dort fehlten in einer Zeile rund 64 % der dunklen Schriftpixel in den erweiterten Wortpositionen. Der erste Buchstabe berührte die Blasenwand. Zwei Absatzlesungen hatten denselben Wortteil ausgelassen. Die alte Positionsprüfung gab die Teilersetzung frei. Beim Neusatz der alten Daten wird jetzt genau diese Stelle zurückgehalten. Bei neuer Erkennung stimmt die ergänzte Zeile mit der unabhängigen Bildlesung überein. Das deutsche Ergebnis bleibt sprachlich schwach.

Weiter 93/94 bisherige Kapitelreferenzen und 20 unveränderte Schutzflächen. Der fehlerhafte Mischsatz auf Seite 19 war in den 94 Referenzen nicht enthalten. Lokaler Dreifachvergleich unter %USERPROFILE%/Manga-Pruefungen/Zeilen-2eeb26f/Ausschnitte.html.

## Schwarzweiß-Kapitellauf auf 6d94e38

Privater Altbestand Tokyo Ghoul:re, Kapitel 2, vollständig neu durch die lokale Windows-Warteschlange mit Bergamot, aktivierter Randersetzung und deaktivierter SFX-Übersetzung. Koharu und Baberu-Bildencoder auf CUDA, 1270 Baberu-Lesungen, 352 s. PDF mit 24 lesbaren Seiten einschließlich Umschlag und Credits, Abschluss mit Warnungen. Lokaler Vergleich unter %USERPROFILE%/Manga-Pruefungen/Schwarzweiss-6d94e38/Vergleich.html mit details.png und edges.png.

93/94 bisherige Referenzen aus zehn Seiten richtig zugeordnet und alphanumerisch richtig gelesen, davon 86 ersetzt und sieben mit identischem Zieltext. Frühere Satzproben verwendeten vorgegebene Übersetzungen. Zusätzlich 18/18 auf 22 und 23, aber nur 4/8 auf 14, 18 und 19. Alle 20 markierten Schutzflächen pixelgleich. Insgesamt 218 als übersetzt gemeldete Regionen mit Pixeländerung im Rahmen. Stichproben zeigen verbleibende Originaltexte. Keine Vollzählung aller Dialoge. Die neue Ausrufsuche ergänzte hier keine Zeile. Die Satzbegrenzung anhand von Farbunterschieden lässt sich auf Graustufen nicht bewerten.

## Kurze Ausrufe und Blasengrenzen

Vollständige Neuläufe von Pepper & Carrot (David Revoy und Mitwirkende, CC BY 4.0) mit Koharu und Baberu-Bildencoder auf CUDA, Bergamot und aktivierter Randersetzung. Folge 16 mit acht Seiten in 78,4 s, Folge 17 mit neun Seiten in 68,6 s. Beide mit Warnungen, keine manuelle Nachbearbeitung. PDF-Vergleich gegen Automatik-b132b6f/fresh pixelgleich auf 15 von 17 Seiten. Die beiden erwarteten Änderungen visuell geprüft. Ausgaben unter %USERPROFILE%/Manga-Pruefungen/Blasen-58ba13e.

Die OCR lokalisierte in der Doppelblase alle vier Wörter. Eine helle Hautfläche lag innerhalb der bisherigen Satzmaske. Die neue Eingrenzung hält beide deutschen Textgruppen im weißen Innenraum. Die zuvor fehlenden kurzen ersten Zeilen in zwei anderen Dialogen liegen oberhalb der ursprünglichen Koharu-Rahmen. Die erweiterte Prüfung findet beide einschließlich Satzzeichen. Bergamot erzeugte auch ohne OCR bei kurzen Ausrufen zusätzliche Sätze, die durch lokale Kontrollübersetzungen hier entfielen. Der Zeilenumbruch entspricht noch nicht durchgehend der Vorlage.

165 gezielte Tests bestanden. Gegenprüfung auf gespeicherten Regionen von 33 weiteren Seiten und 28 älteren Kontrollen. Als zusätzlicher Fund wurde auf Folge 14 Bild 06 ein zuvor fehlendes „Well?“ am Original bestätigt. Dies ist keine vollständige erneute Bildabnahme der 61 Seiten.

## 30. Dezember 2026 · Unbeaufsichtigte Kapitelverarbeitung

Drei vollständige englische Folgen von David Revoy und Mitwirkenden, CC BY 4.0, aus dem offiziellen [Quellverzeichnis](https://www.peppercarrot.com/0_sources/). Folgen 15, 16 und 17 mit 10, 8 und 9 Seiten einschließlich Titel und Abspann. Vorab Stichworte und Schutzseiten anhand der Bilder erfasst, keine vollständigen Transkripte. Lokale isolierte Windows-Warteschlange mit Koharu und Baberu-Bildencoder auf CUDA, Bergamot und aktivierter Randersetzung. Baseline b132b6f in 52,4 / 75,1 / 71,4 s, erneute vollständige Läufe in 49,5 / 81,6 / 68,6 s. Anschließend Folge 16 PDF-Seite 5 mit der letzten Ergänzung erneut ab OCR bis zum Export verarbeitet. Keine manuellen Textkorrekturen.

Auf Erzählseiten 0 → 0, 38 → 41 und 23 → 25 eingesetzte Regionen. Regionen sind keine Dialoge. Zwei früher getrennt gesetzte Zeilen in Folge 16 sind nun Teil eines vollständigen Absatzes. Vier weitere Absatzteile auf PDF-Seite 3 und das Blasenpaar in Folge 17 auf PDF-Seite 6 sichtbar eingesetzt. Alle acht dialogfreien Erzählseiten in Folge 15 und alle drei Abspannseiten pixelgleich zum Original vor PDF-Komprimierung. Auf den Abspannseiten vorher fünf falsche Ersetzungen. Zwei unvollständige Titel bleiben jetzt im Original. Alle drei Aufträge mit Warnungen. Automatische PDF-Seitenzahl und Abmessungen geprüft, eingesetzte Ausschnitte und Problemstellen visuell gesichtet. Kein Nachweis einer vollständigen Lokalisierung.

141 gezielte Tests bestanden. Vergleich der Gegenprüfung mit b132b6f auf gespeicherten Regionen der Folgen 11–14 und 28 älteren Kontrollen. Abweichungen außer neuer Maskenbestätigung bei 11/07 und 12/03, kein vollständiger neuer Bildvergleich dieser älteren Kapitel. Prüfdateien unter %USERPROFILE%/Manga-Pruefungen/Automatik-b132b6f.

## 30. Dezember 2026 · Getrennte Schlusszeilen und Randersetzung

Pepper & Carrot Folge 11, vierte Erzählseite (PDF-Seite 5). Die alte gespeicherte Probe hatte die Randersetzung ausgeschaltet. Auch bei aktiviertem Schalter brach der alte Satz vor der Reparatur einer nur teilweise abgedeckten Interpunktion ab. Zwei Teilregionen enthielten eine falsche Wortlesung und einen Punkt statt Ausrufezeichen. Tesseract las den Absatz korrekt. Baberu scheiterte auch mit variierendem Zeilenrand, bestätigte das strittige Wort dagegen einzeln und mit Nachbarn.

Frische Erkennung mit Koharu und Baberu-Bildencoder auf CUDA, 7,85 s und 21 Baberu-Lesungen. Alle drei Zeilen einschließlich Satzzeichen korrekt, gemeinsamer Satz mit beiden Schalterstellungen. Alte Daten ohne Schalter unverändert, mit Schalter vollständig gesetzt, aber sprachlich fehlerhaft. Im frischen Bergamot-Satz blieb „schüchte“ falsch. Die separate achtseitige PDF enthält eine manuell formulierte deutsche Fassung. Sieben PDF-Seiten pixelgleich zur Vorgängerprobe. Keine sichtbaren englischen Reste oder Konturschäden in der geprüften Blase.

CPU-Abgleich der Gegenprüfung mit eee13c4 auf gespeicherten Regionen von 33 Seiten der Folgen 11–14 und 28 älteren Kontrollen. Nur die beanstandete Stelle änderte sich. Vier eigene dreizeilige Proben mit vorgegebener Aufteilung und Comic Neue Regular, Bold, Italic und BoldItalic wurden mit je drei Baberu-Zeilenlesungen und Tesseract vollständig zusammengeführt und mit festen deutschen Texten gesetzt. Diese Prüfung misst keine allgemeine Detektorquote. Vollständige Windows-Suite in 169,14 s mit 462 bestandenen und vier übersprungenen Tests. Dateien unter %USERPROFILE%/Manga-Pruefungen/Dialoge-eee13c4.

## 30. Dezember 2026 · Kapitelkontrolle unter Windows

Isolierte lokale Kopie von David Revoys Pepper & Carrot, Folge 11 (CC BY 4.0, Quelle unten). Acht Seiten aus den gespeicherten Analysen mit Bergamot übersetzt. 50 gelistete Textstellen, davon 26 im Filter „Prüfen“ einschließlich nicht eingesetzter Bildfragmente. Dies ist keine Fehlerzahl. Auf der ersten Erzählseite die erste deutsche Blase manuell korrigiert. Vom Workerstart bis zum fertigen lokalen Export 2,76 s ohne erneute Erkennung oder Übersetzung. Nur 0002.png änderte sich. Alle acht Analysen unverändert, neues PNG pixelgleich mit Vorschau. Die PDF ließ sich mit acht Seiten öffnen. Das Ergebnis hat weiterhin Warnungen.

Eine zweite Blase auf derselben Seite manuell auf Original gesetzt und ihren Bildausschnitt pixelgenau gegen die Quelle geprüft. Danach Automatik nur für diese Blase wiederhergestellt. Die erste Änderung blieb bestehen. Separat vergrößerten Rahmen als Vorschau gesichtet. Kein sichtbarer Rest im geprüften Ausschnitt. Testdaten unter %USERPROFILE%/Manga-Pruefungen/Kapitelkontrolle-78291c5. Die vollständige Testsuite lief in 166,48 s mit 458 bestandenen und vier übersprungenen Tests. Für die während des Laufs ergänzten UI- und Upload-Prüfungen bestanden separat alle zehn Tests aus test_review und test_comparison. Keine neue unabhängige Serie, keine neue Messung der OCR-Quote oder des Übersetzungsmodells.

## 29. Dezember 2026 · Zeilenabgleich und unabhängige Kapitel

Windows-Prüfung bei 404425b mit 453 bestandenen und vier übersprungenen Tests in 330,905 Sekunden. Die sechs neuen Tests prüfen unter anderem Wortabgleich, Randzeichnung, fehlende Gegenlesung und überlappende Regionen.

Die erste Erzählseite von Folge 11 lieferte drei verschiedene Befunde. Links war die englische Lesung korrekt. In der Mitte scheiterten die Varianten am Namen und an mehreren Wörtern. Rechts lagen 117 als Tinte gewertete Pixel außerhalb der Löschmaske. Bei 11 bis 12 Pixeln mittlerer Komponentenhöhe und bis zu 24 Pixeln Zeilenhöhe verwarf die bisherige Geometrie beide Absätze. Das Vergrößern des Gesamtbilds allein beseitigt die 224 × 224 Pixel große Eingabe von Baberu nicht. Die neue Prüfung nutzt einzelne Zeilen und eine zweite lokale Bildlesung. Der Text stammt weiterhin aus Baberu.

Lokale Dateien unter %USERPROFILE%/Manga-Pruefungen/Sprechblasen-9e063cf. Grundlage sind [Pepper & Carrot](https://www.peppercarrot.com/0_sources/) von David Revoy, CC BY 4.0, englische Ausgabe. Vergleich mit gleicher lokaler Bergamot-Übersetzung pro Variante, SFX aus, keine Luna-Anfragen. Gezählt sind sichtbare Ersetzungen laut Satzbericht, keine vollständig transkribierten Kapitel. Titel und Abspann zählen mit. Bei Folge 12 wurde für das animierte Zwischenbild der erste Frame verarbeitet.

| Folge | Seiten | Vorher → jetzt | OCR und Zusatzprüfung |
| --- | ---: | ---: | --- |
| 11 | 8 | 21 → 24 | 144 gespeicherte Lesungen und 9 weitere auf CPU in 7,05 s einschließlich Prüfung. Bild 01 zusätzlich frisch auf CUDA in 8,76 s mit 26 Lesungen, identisches Satzbild. |
| 12 | 9 | 22 → 23 | 132 Lesungen, 99,74 s einschließlich 35,77 s für das textfreie CPU-Zwischenbild. Zusatzprüfung auf CPU mit 9 Lesungen in 4,01 s. |
| 13 | 8 | 31 → 34 | 155 Lesungen, 55,81 s. Tesseract-Abgleich in 1,19 s ohne zusätzliche Baberu-Lesung. |
| 14 | 8 | 24 → 25 | Nach der Implementierung ausgewählt. 145 Lesungen in 64,07 s inklusive Zusatzprüfung. Vergleich mit dem unmittelbar vor der Gegenprüfung gesicherten Stand derselben Erkennung. |

Die neuen JPG-Erstlesungen liefen mit Koharu und Baberu-Encoder auf CUDA und Decoder auf CPU. Die nachgeschaltete Auswertung der gespeicherten Kapitel 11 bis 13 lief bei belegter GPU auf CPU. Die neuen Vergleichsläufe nutzten keine Gemma-Sprachprüfung. In Folge 14 wurde zusätzlich ein Wort in einer schon ersetzten Blase korrigiert. Acht neue Ersetzungen und eine geänderte Lesung wurden visuell verglichen. In diesen neun Blasen lag jedes als Schrift erkannte Pixel in der Löschmaske, kein Pixel außerhalb der erlaubten Fläche wurde verändert. Keine sichtbaren englischen Reste darin. Die Bilddaten aller 33 Seiten wurden aus den Test-PDFs extrahiert und mit den PNG-Dateien verglichen. Keine Abweichung. Die 28 bisherigen Kontrollseiten wurden mit gespeicherter OCR, neuem Abgleich und festen Satztexten erneut verarbeitet. Keine Änderungen an Satzbildern oder Masken.

Auswahlgrenzen bleiben wichtig. Alle drei neuen Kapitel stammen vom selben Zeichner. Die vorab notierten Dialoggruppen sind keine vollständige Wortreferenz. Die Zählung enthält auch frühere Fehlfreigaben, beispielsweise in Titeln und der Trankliste. Für die nächste Qualitätsmessung zusätzlich unabhängige Schriftstile und vollständig transkribierte Dialoge verwenden.

## 29. Dezember 2026 · Kapitelprüfung mit echter Übersetzung

[David Revoy, Pepper & Carrot, Folge 11](https://www.peppercarrot.com/en/webcomic/ep11_The-Witches-of-Chaosah.html), englische Ausgabe, CC BY 4.0. Alle acht Einzelbilder P00 bis P07 einschließlich Titel und Abspann. Lokale Prüfung unter %TEMP%/umt-universal-e9ca181/windows-ocr-20261221/chapter11, Einstieg Vergleich.html. Keine Veröffentlichung. Ein Teil der Bilder war aus früheren Prüfungen bekannt.

- Separater CLI-Auftrag mit Bergamot, Englisch, links nach rechts, Glossar, SFX aus. 144 Baberu-Lesungen. Koharu und Bildencoder auf CUDA, Decoder auf CPU. Die Pause nach der zweiten Seite ließ den laufenden dritten Schritt fertig werden. Neustart setzte bei Bilddatei 03 fort. 148,735 s bis Prozessende und 57,015 s nach Fortsetzung, zusammen 205,75 s ohne Pause. Ein lokaler Gemma-3-Check dauerte rund 80 Sekunden. Kein Luna-Aufruf.
- Die Windows-Desktopverarbeitung wurde über DesktopService und den Stufen-Worker geprüft, ohne manuelle Bedienung der Oberfläche. Gleicher Eingabefingerabdruck und gespeicherte OCR, erneute Inferenz mit Bergamot, Glossar und Du-Stilnotiz. Eine zusätzliche Bilddatei im Testordner führte wie erwartet zu failed und keinem publizierten PDF. Nach Wiederherstellung und Fortsetzung acht von acht Seiten, keine Seitenfehler. Letzter Lauf audited 8,367 s inklusive 1,468 s Übersetzung und 1,767 s PDF, ohne neue OCR.
- Aus zwei falsch getrennten deutschen Halbsätzen wurde eine zusammenhängende Altersangabe. Die Glossarkorrektur behält den nachgestellten Infinitiv. Ein englischer Ausruf wurde übersetzt. Die Anrede wechselt weiterhin. Der englische Rest eines Ausrufezeichens neben fehlerhaft übersetztem Dialog wurde bei der Sichtprüfung entdeckt. Die betroffene Blase bleibt nun vollständig pixelgleich zum Original. Zwei weniger gesetzte Regionen sind deshalb beabsichtigt.
- 21 sichtbare Ersetzungen, zwei unveränderte Texte und 27 zurückgehaltene Regionen einschließlich Fehlkandidaten. Kein Maß für den Anteil korrekter Dialoge. Alle acht PDF-Seiten mit PDFium bei 150 dpi gerendert und mit den PNG-Seiten verglichen. Kein Unterschied, keine Änderungen außerhalb der gesetzten Boxen mit 18 Pixeln Rand. Abspann, beide geprüften Effektflächen und Credits unverändert. Die neue Satzzeichenprüfung sperrte bei 28 früheren gespeicherten Analysen keine weitere Region.
- Temporärer Android-Export von 37f67ac. Simulierter Supabase-/B2-Transport mit echtem PDF aus Windows (19.367.418 Bytes). Zwei Aufrufe führten zu einem simulierten Upload. Reader lud dieselben Bytes, öffnete den Lesespeicher mit Seite 5 erneut und verwarf einen beschädigten Download unter Erhalt der vorhandenen Datei. 18 bestehende und zwei temporäre Tests bestanden, davon einer mit dem kompletten Kapitel unter Robolectric. Keine Aussage zu realem Netzwerk, PDF-Anzeige am Gerät oder ausgeschaltetem PC.
- Windows-Suite vor dem abschließenden Satzzeichenschutz 446 bestanden, vier übersprungen (177,703 s). Anschließend 39 gezielte Tests bestanden.

## 28. Dezember 2026 · bridge2

Lokale Referenzen und Vergleich unter %TEMP%/umt-universal-e9ca181/windows-ocr-20261221. Feste deutsche Texte, keine Luna-Anfragen. Koharu HighRes und Baberu-Encoder auf CUDA, Decoder auf CPU. Die Zeiten umfassen Erkennung und Lesung.

| Probe | Sekunden | Baberu-Lesungen | Richtige Regionen | Sichtbar ersetzt |
| --- | ---: | ---: | ---: | ---: |
| Kapitelbild 2 | 17,979 | 64 | 13/14 | 12 |
| Kapitelbild 4 | 27,102 | 138 | 11/11 | 11 |
| Kapitelbild 11 | 14,515 | 76 | 10/10 | 10 |
| Folge 11 Bild 3 | 15,290 | 25 | 2/3 | 2 |
| Folge 11 Bild 4 | 5,305 | 16 | 2/4 | 2 |

Die Randnotiz wurde zwischen den schwarzen Linien in zwei Zeilen und je zwei Abschnitte zerlegt. Zwei Randbreiten je Abschnitt ergaben keine einzige übereinstimmende Lesung. Keine Freigabe. Bei den getrennten Rasterdialogen stieg die Zahl dunkler Pixelzeilen von 10 auf 12 und von 8/12/11/9/10/10 auf 9/13/11/9/11/11. Visuell keine englischen Reste in diesen Gruppen. Die Masken erfassen 310/310 und 2487/2487 erkannte Schriftpixel. Kein geschütztes Pixel beider Gruppen verändert.

Die Satzbilder und Masken der Bilder 4 und 11 sind pixelgleich zu anchors4. Weitere 25 Seiten wurden in bridgeCheck mit gespeicherter Erkennung neu gesetzt, ebenfalls pixelgleich. Der bisherige Bestand bleibt bei 93/94 Kapiteltexten (90 sichtbar), 70/70 eigenen und 18/18 Farbtexten (17 sichtbar). Alle 56 markierten Schutzflächen blieben auch bei der Freigabeprobe intakt.

Unabhängige Stichprobe vor der OCR in bridge-new.json markiert. [Pepper & Carrot, Folge 11](https://www.peppercarrot.com/en/webcomic/ep11_The-Witches-of-Chaosah.html) von David Revoy, CC BY 4.0, englische Seiten 3 und 4. In bridge0 blieben vier weitere Schutzbereiche intakt. Vier vollständige Dialoge korrekt eingesetzt, ein weiterer in zwei richtigen Teilen erkannt, ein falscher Absatz zurückgehalten und ein Wortfehler im geteilten Schlussdialog freigegeben. Keine allgemeine Quote aus dem Entwicklungsbestand ableiten.

Reader-Prüfung in temporärem Export von feat/android-reader bei 37f67ac, JDK 21, Gradle testDebugUnitTest in 126 s. 18 bestehende Tests und ein temporärer zusätzlicher Test bestanden. Ein vom Windows-Test für cloud_catalog erzeugter Katalogeintrag eines synthetischen einseitigen PDFs wurde mit Chapter.parse geprüft, einschließlich Kapitelnummer 2.5, Dateigröße und Objektschlüssel. Speicher simuliert, keine Veröffentlichung und kein Gerätetest.

## anchors6 · 28. Dezember 2026

Ausgangsstand 927fa4d. Lokaler Bericht anchors6/Vergleich.html. Die 28 Seiten liefen einzeln mit Koharu HighRes und Baberu-Bildencoder auf CUDA, Decoder auf CPU. Feste deutsche Texte mit Randoption ohne Luna. Für die Schlussbilanz stammen 27 Seiten aus anchors4 und Kapitelbild 2 aus anchors6. Die letzte Trennregel wurde außerdem auf den gespeicherten Regionen aller 28 Seiten geprüft und fand nur das eine zusätzliche Paar. Vier Satzbilder mit Hervorhebungen nach der letzten Stilkorrektur erneut gerendert. OCR-Zeiten ohne Satz, teils parallel zu CPU-Tests.

- Seite 4 mit identischem Ausschnitt von 185 × 316 Pixeln. Ähnlichkeit der Erstlesung zur richtigen engeren Lesung auf CUDA 0,707, auf CPU 0,893. Bisherige Schwelle 0,73. Die engeren Ansichten und beide getrennten Hälften ergaben auf CUDA dieselbe vollständige Lesung. Jetzt 11/11 und elf Ersetzungen in 28,464 s bei 138 Baberu-Lesungen. Kein allgemeiner Nachweis numerischer Gleichheit der Geräte.
- Seite 11 von 9/10 auf 10/10 mit zehn Ersetzungen in 16,177 s bei 76 Lesungen. In anchors1 blieb bei korrekter Lesung die linke Klammer stehen. Nach Einbeziehen der vollständigen Kopfzeile blieben im Fußnotenausschnitt null dunkle Pixel unter 155 außerhalb der Maske. Maßzeile weiterhin im Original.
- Seite 2 von 11/14 und zehn Ersetzungen auf 13/14 und zwölf Ersetzungen in 17,627 s bei 64 Lesungen. Beide Rasterdialoge im Sichtvergleich. Alle 310 und 2487 ermittelten Schriftpixel innerhalb der Maske, null veränderte geschützte dunkle Hintergrundpixel in den beiden Ausschnitten. Die schmale Randnotiz bleibt im Original. Drei Kapiteltexte insgesamt haben identischen Zielwortlaut.
- Neue vorab markierte Farbseiten in anchors-new.json. Pepper & Carrot von David Revoy und Mitwirkenden, CC BY 4.0, [Folge 10](https://www.peppercarrot.com/en/webcomic-sources/ep10_Summer-Special.html) Seiten 1 und 2 als vollständige Bildschutzproben unverändert bei 5,147 s / 5 und 2,960 s / 2. [Folge 11](https://www.peppercarrot.com/en/webcomic-sources/ep11_The-Witches-of-Chaosah.html) Seite 2 anfangs 6/8 bei 8,106 s / 30 mit freigegebenen Fragmenten und falschen Wörtern. Nach Korrektur 8/8 gelesen und eingesetzt bei 10,009 s / 33. Bei der unteren Blase sind die 135 dunklen außerhalb der Maske verbliebenen Pixel im markierten Rechteck farbiger Hintergrund. Die neue Seite ist damit Entwicklungsprobe. Folge 9 behält 10/10, ein identischer Text. In der Dreierblase nun durchgehend BoldItalic. Bei einer eigenen Mischprobe wurde zunächst eine ganze Passage kursiv, nach Korrektur wieder pixelgleich mit print4.
- Kapitel 93/94 normalisierte Treffer mit mindestens 60 Prozent räumlicher Abdeckung, 90 Ersetzungen. Eigene 70/70 gelesen und gesetzt. Farbseiten 18/18 und 17 Ersetzungen. Alle 56 markierten Schutzflächen im Belastungstest unverändert. Kein veränderter verfehlter Text und keine Satzänderung außerhalb der Markierungen mit 18 Pixeln Toleranz. Keine vollständige Prüfung aller Zeichnungen.
- Vollständige CPU-Discovery nach erster Änderung 433 Tests, vier übersprungen in 257,134 s. Zweiter Lauf vor der abschließenden Rastertrennung und der Korrektur gemischter Hervorhebungen 437 Tests, 433 bestanden und vier übersprungen in 239,380 s. Abschließend 99 gezielte Tests bestanden.

## print4 · Kleindruck und Maßangaben am 27. Dezember 2026

Ausgangsstand 0e20229. Frische englische OCR mit Koharu HighRes und Baberu-Bildencoder auf CUDA, Decoder auf CPU. Ein GPU-Lauf zur Zeit. Feste deutsche Texte mit Randoption ohne Luna. Sekunden jeweils ohne Satz.

- Kapitelbild 4 in print0 mit CUDA 9/11 gelesen und gesetzt bei 25,086 s und 95 Baberu-Lesungen. In print3 10/11 bei 27,337 s und 139 Lesungen. CPU in printCPU 11/11 bei 73,561 s und 134 Lesungen. Der Unterschied betrifft den stilisierten Absatz. Die Erklärung darüber hinaus gelingt auf beiden Geräten. Alle 6922 dunklen Pixel unter Grauwert 155 im dreizeiligen Ausschnitt innerhalb der Löschmaske. Die separate Zahlenzeile ist pixelgleich zur bisherigen Ersetzung.
- Auf 11 von 8/10 bei 11,131 s und 42 Lesungen auf 9/10 bei 15,038 s und 72 Lesungen. Die erste Zeile der Infobox enthält 2128 dunkle Pixel, alle abgedeckt. Die kleine Maßzeile und die angrenzende Zeichnung blieben pixelgleich. Auf 2 unverändert 11/14 und zehn Ersetzungen in 15,892 s bei 60 Lesungen. Satzbild pixelgleich mit remedy3.
- Zwei vorab beschriftete eigene Maßproben in print2. Zunächst beide abgelehnt wegen Klammerverlust und einer getrennten Ziffer. Nach Auswertung der Abstände und isolierter Klammern beide korrekt und gesetzt. Direkte Prüfung der Ausschnitte mit je 28 Lesungen in 3,031 und 1,798 s. Entwicklungsproben.
- [Pepper & Carrot Folge 9](https://www.peppercarrot.com/en/webcomic-sources/ep09_The-Remedy.html), David Revoy und Mitwirkende, CC BY 4.0. Vorab in remedy45.json markiert. Seite 4 vollständig als Symbol- und Zeichnungsschutz markiert, unverändert bei 4,955 s und drei Lesungen. Seite 5 beide Dialoge gesetzt, Tierlaute und Zeichnung erhalten bei 3,434 s und sechs Lesungen. Die Markierungen schließen an den Ecken auch dunkle Hintergrundpixel außerhalb der Löschmasken ein. Kein sichtbarer Textrest. Diese Seiten enthalten keinen vergleichbaren Kleindruck.
- print4 ist der Satzvergleich mit 25 Seiten. Fünf frische CUDA-Seiten, sonst gespeicherte OCR aus remedy3 mit erneuter Prüfung der ergänzenden Regeln. Kapitel 89/94 mit mindestens 60 Prozent Abdeckung nach Normalisierung und 86 Ersetzungen. Mit CPU-Ergebnis auf 4 insgesamt 90/94 und 87 Ersetzungen. Eigene Kontrollen 70/70, Farbseiten 10/10 mit neun Ersetzungen. Alle 51 markierten Schutzflächen unverändert. Keine Änderung an verfehlten Markierungen in der Freigabeprobe oder außerhalb der Satzmarken mit 18 Pixeln Toleranz. Keine vollständige Kapitelprüfung. 91 gezielte Tests bestanden, keine erneute vollständige Testsuite.

## Zahlenzeile und Farbseiten am 27. Dezember 2026

Ausgangsstand 3f0edd1. GPU bereits mit rund 40 Prozent Last bei knapp 3 GB freiem Speicher. Neue Läufe auf CPU mit Koharu HighRes, Baberu-Encoder und Decoder. Fester deutscher Satz mit erzwungener Randoption, keine Luna-Inferenz. Vergleich unter remedy3/Vergleich.html. Die Zeiten umfassen die OCR ohne Satz und sind wegen paralleler CPU-Tests kein Geschwindigkeitsvergleich.

- Kapitelseite 4 mit deaktiviertem small_print.recover in remedyBase 9/11 gelesen und gesetzt, 112,318 s, 78 Lesungen. Mit der neuen Regel in remedy2 10/11, 97,403 s, 90 Lesungen. Der stilisierte Absatz gelang bereits im CPU-Kontrolllauf. Die zusätzliche Zeile mit 200~500 fehlte vollständig in den Detektorregionen. Eine längere Wortgruppe ergab einen Bindestrich, die kurze Endgruppe und der isolierte Bereich bestätigten bei je zwei Randbreiten die Tilde. Kontrolle der Löschmaske und des einzeiligen Satzes. Die Erklärung darüber blieb unverändert.
- Ergänzung auf den gespeicherten Regionen aus mural4, neue Prüfung auf CPU. Nur Seite 4 änderte sich von 8 auf 9 Treffer. Der vergleichbare Kapitelstand steigt von 86/94 auf 87/94 und von 83 auf 84 sichtbare Ersetzungen. Mit der frischen CPU-Seite 4 und den übrigen neun gespeicherten Seiten sind es 88/94 und 85 Ersetzungen. Kein neuer vollständiger CUDA-Lauf.
- Zwei vorab markierte eigene Zeilen auf weißem Papier in remedy2, ohne Seitendetektor. Beide vollständig gelesen und gesetzt, 4,165 s bei acht und 4,760 s bei zwölf Baberu-Lesungen. Separater Bereich mit Bindestrich und zwei durch Wörter getrennte Zahlen.
- [Pepper & Carrot, Folge 9](https://www.peppercarrot.com/en/webcomic-sources/ep09_The-Remedy.html), David Revoy und Mitwirkende, CC BY 4.0. Beide Seiten vor der OCR in remedy.json markiert. Seite 2 in 58,874 s bei 20 Lesungen mit 7/7 Treffern und sechs Ersetzungen. Ein identischer Wortlaut blieb erhalten. Seite 3 in 49,690 s bei zwei Lesungen mit 1/1 und einer Ersetzung. Keine zusätzliche Lesung durch die neue Kleindruckregel auf diesen Seiten. Fünf Schutzflächen unverändert.
- Satzwiederholung auf 23 Seiten in remedy3 mit gespeicherten Lesungen und festen Hervorhebungen. Alle 70 eigenen Textkontrollen gesetzt. 48/48 Schutzflächen auch in der Freigabeprobe unverändert. Nur die zweite Farbseite der Folge änderte sich durch die zusätzliche Reinigung. In den sechs gesetzten Textmarkierungen dort blieben vor und nach der Reinigung null unveränderte Pixel unter Grauwert 155 außerhalb der Löschmaske. Unter 245 sank die Zahl von 414 auf 324. Dieser Messwert enthält auch Kompressionsrauschen. Keine Aussage über die vollständige Beseitigung aller Säume. Bei den zehn gesetzten Texten auf Kapitelbild 4 und den sieben Farbblasen lagen alle ursprünglichen Pixel unter 155 in den markierten Textflächen innerhalb der Maske.
- Vollständige unittest-Discovery während der Entwicklung bei ausgeblendeter GPU in 342,658 s. 420 Tests, davon 416 bestanden und vier übersprungen. Abschließend 81 gezielte Tests einschließlich der sechs neuen Fälle bestanden. Keine erneute vollständige Discovery nach der letzten Maskenänderung.

## Konturschrift auf wechselndem Hintergrund am 26. Dezember 2026

Ausgangscode c007106. Lokaler Vergleich mural4/Vergleich.html. Die 21 Seiten liefen in mural3 einzeln mit Koharu HighRes und Baberu-Encoder auf CUDA, Decoder auf CPU. Die Zeiten umfassen den OCR-Aufruf ohne Satz. Feste deutsche Texte mit aktivierter Randoption. Keine Luna-Inferenz. Für mural4 wurden die vier Seiten mit der neuen Absatzmaske nach dem zusätzlichen Linienschutz mit gespeicherter OCR erneut gesetzt. Die übrigen Ergebnisse stammen aus mural3.

Die zehn Kapitelseiten erreichen 86/94 normalisierte Treffer mit mindestens 60 Prozent räumlicher Abdeckung und 83 sichtbare Ersetzungen. Drei identische Zieltexte blieben stehen. Auf 2 verbesserten sich die beiden Konturabsätze von bestätigter Lesung ohne brauchbare Positionen zu einer räumlichen Freigabe mit Satz. Die neun übrigen Kapitelbilder und die acht bisherigen eigenen Satzbilder mit 58 Textstellen sind pixelgleich mit grain3. Keine sichtbare Fehlfreigabe in der Belastungsprobe an den Markierungen. 43 unveränderte Schutzflächen auf 21 Seiten. Keine Änderungen außerhalb der gesetzten Markierungen mit 18 Pixeln Toleranz.

Drei neue eigene Seiten mit vorab gespeicherten Referenzen, jeweils drei Absätze, ein Dialog, ein Querstrich und ein Soundeffekt. muralC war die zurückgehaltene JPEG-Kontrolle. Ausgangslauf mural0 je 1/4 vollständige Treffer und Ersetzungen. A benötigte 12,427 s und 22 Baberu-Aufrufe, B 5,859 s und 24 Aufrufe, C 7,160 s und 24 Aufrufe. Jetzt jeweils 4/4. Die frühere Belastungsprobe ersetzte auf B und C Teile der durchgestrichenen Absätze.

Messung an den neun eigenen Konturabsätzen mit fünf Pixeln Rand um die Textmarkierungen. An bekannten schwarzen Linien des unbeschrifteten Hintergrunds mit Eingangswert unter 15 außerhalb der Löschmaske änderte der erste Satz 29, 42 und 7 Pixel. Der abschließende Satz änderte dort jeweils null. Keine dunklen Restpixel unter 80 mit mehr als 35 Graustufen Abdunklung und keine hellen Restpixel über 220 mit mehr als 40 Stufen Aufhellung gegenüber dem Hintergrund außerhalb der Maske. Verdeckte Striche innerhalb der Maske bleiben angenähert. Sichtkontrolle der Absätze, Masken und Querstriche. Keine vollständige Prüfung aller Zeichnungen.

Kleindruck auf Seite 4 zusätzlich auf CPU untersucht. Drei kürzere Wortgruppen je Zeile lieferten in der zweiten und dritten Zeile zwei übereinstimmende Ansichten. In der ersten Zeile wurde ein schmales Anfangszeichen verwechselt. Beim Zahlenbereich wechselte das Trennzeichen zwischen Punkt und Bindestrich. Breitere Ausschnitte führten zu weiteren Fehlern. Keine Freigabe dieser Versuche. 177 gezielte Tests bestanden mit ausgeblendeter GPU und CPU-Rückfall von ONNX.

| Seite | OCR in s | Baberu | Text und Lage | Sichtbar |
|---|---:|---:|---:|---:|
| 2 | 19,066 | 60 | 11/14 | 10 |
| 3 | 5,371 | 29 | 5/5 | 4 |
| 4 | 20,801 | 83 | 8/11 | 8 |
| 7 | 11,890 | 44 | 9/9 | 9 |
| 11 | 11,072 | 42 | 8/10 | 8 |
| 12 | 11,239 | 42 | 8/8 | 7 |
| 13 | 7,304 | 28 | 9/9 | 9 |
| 15 | 17,999 | 77 | 15/15 | 15 |
| 20 | 5,116 | 18 | 4/4 | 4 |
| 21 | 11,273 | 43 | 9/9 | 9 |
| pairA | 5,701 | 32 | 10/10 | 10 |
| pairB | 5,574 | 32 | 10/10 | 10 |
| tight | 6,258 | 38 | 12/12 | 12 |
| screenA | 5,925 | 27 | 7/7 | 7 |
| screenB | 7,562 | 29 | 7/7 | 7 |
| grainA | 6,888 | 21 | 4/4 | 4 |
| grainB | 8,397 | 26 | 4/4 | 4 |
| grainC | 6,191 | 18 | 4/4 | 4 |
| muralA | 8,701 | 31 | 4/4 | 4 |
| muralB | 7,546 | 33 | 4/4 | 4 |
| muralC | 6,888 | 33 | 4/4 | 4 |

## Konturschrift und Titelpaare am 24. Dezember 2026

Ausgangscode 846ef5f. Lokale Endkontrolle grain3/Vergleich.html mit Koharu HighRes und Baberu-Bildencoder auf CUDA, Decoder auf CPU. Die OCR-Zeiten umfassen den Aufruf ohne deutschen Satz. Feste deutsche Texte mit aktivierter Randoption, keine Luna-Anfragen. Für den Kapitelvergleich gelten dieselben Markierungen und dieselbe Normalisierung wie in compact5. Die Tests messen weder Übersetzungsqualität noch die vollständige Kapitelabdeckung.

Auf 2 stieg die Zahl räumlich passender, freigegebener Lesungen von 7 auf 9 und die der Ersetzungen von 6 auf 8. Das zweite Wort des Titelpaars ist im Deutschen identisch. Bei der kurzen Konturschrift lagen mehrere der zehn Wortkästen außerhalb des Bildausschnitts. Die rekonstruierten Buchstaben bestätigten die Lesung unabhängig von den Kästen. Der Rasterverlauf bleibt angenähert. Beim ersten Titelwort fehlte im Bereich der ursprünglichen Buchstaben kein dunkler Kernpixel unter 125 in der Maske. Auch in der Sichtkontrolle kein erkennbarer englischer Rest. Die frühere Randkorrektur unten links blieb erhalten.

Drei neue eigene Seiten mit vorab gespeicherten Markierungen. grainA enthält einen Rasterverlauf, grainB JPEG-Kompression, grainC diente als zurückgehaltene Kontrolle mit verändertem Muster und stärkerer Kompression. Ausgangslauf grain0 mit 846ef5f. A erreichte 3/4 Lesungen und eine Ersetzung (135,161 s einschließlich ungewöhnlich langem Erststart, 14 Baberu-Aufrufe), B 2/4 und eine Ersetzung (8,690 s, 18 Aufrufe), C 4/4 und eine Ersetzung (8,327 s, 12 Aufrufe). Danach je 4/4 gelesen und gesetzt. Bei B führten zwei Teilfreigaben und eine geschützte Beschriftung zur Änderung in der früheren Freigabeprobe. Der Zwischenlauf grain1 zeigte außerdem eine fehlerhafte Freigabe auf screenB. Die Prüfung umfasst jetzt auch die Fläche zwischen den alten Zeilen.

Für die neun neuen Rasterabsätze lagen außerhalb der Löschmaske keine Abweichungen über 45 Graustufen gegenüber dem unbeschrifteten Hintergrund vor. Vor dem Neusatz betrug der mittlere absolute Fehler innerhalb der Maske je Ausschnitt 1,4 bis 1,7 Graustufen auf A, 4,7 bis 5,1 auf B und 6,3 bis 7,2 auf C. Bei JPEG enthält der Fehler auch die Bildkompression. Die Probe auf C zeigt teilweise kleinere deutsche Schrift. Nur die markierten Flächen und ausgewählte Ausschnitte wurden visuell geprüft.

173 gezielte Tests bestanden mit ausgeblendeter GPU für die Testsuite. Der ONNX-Lauf in der Suite fiel erwartungsgemäß auf CPU zurück. Die separaten Seitenmessungen nutzten CUDA.

| Seite | OCR in s | Baberu | Text und Lage | Sichtbar |
|---|---:|---:|---:|---:|
| 2 | 24,611 | 59 | 9/14 | 8 |
| 3 | 7,302 | 29 | 5/5 | 4 |
| 4 | 24,937 | 83 | 8/11 | 8 |
| 7 | 14,534 | 44 | 9/9 | 9 |
| 11 | 12,800 | 42 | 8/10 | 8 |
| 12 | 13,076 | 42 | 8/8 | 7 |
| 13 | 9,898 | 28 | 9/9 | 9 |
| 15 | 20,393 | 77 | 15/15 | 15 |
| 20 | 6,977 | 18 | 4/4 | 4 |
| 21 | 12,352 | 43 | 9/9 | 9 |
| pairA | 8,351 | 32 | 10/10 | 10 |
| pairB | 8,235 | 32 | 10/10 | 10 |
| tight | 8,458 | 38 | 12/12 | 12 |
| screenA | 8,138 | 27 | 7/7 | 7 |
| screenB | 12,896 | 29 | 7/7 | 7 |
| grainA | 8,939 | 21 | 4/4 | 4 |
| grainB | 11,499 | 26 | 4/4 | 4 |
| grainC | 8,619 | 18 | 4/4 | 4 |

Insgesamt 84/94 Kapitelstellen gelesen und 81 gesetzt. Drei identische Zieltexte blieben stehen. Gegenüber compact5 waren die übrigen neun Kapitelseiten und fünf bisherigen eigenen Kontrollseiten im Satz pixelgleich. Keine sichtbare Fehlfreigabe an den markierten Stellen im Belastungstest. Alle 37 Schutzflächen der 18 Seiten blieben unverändert. Kein geändertes Pixel außerhalb der ausgewählten Markierungen mit 18 Pixeln Toleranz.

## Kurze Antworten, Raster und Rahmen am 24. Dezember 2026

Ausgangscode a35093c. Lokaler Vergleich in compact5/Vergleich.html unter dem bisherigen Windows-Prüfpfad. Referenzen thin-2-4.json, reserve-3-15.json, fixed-7-11-13.json, marks.json und neu compact-12-20.json. Auf 12 und 20 vor dem ersten Lauf zwölf Dialoge und vier Schutzbereiche markiert. Satz mit festen deutschen Texten und aktivierter Randoption. Koharu HighRes und Baberu-Encoder auf CUDA, Decoder auf CPU. Keine Luna-Anfrage. Messzeiten inklusive OCR-Aufruf, ohne Satz. compact5 verwendet die gespeicherte OCR für den letzten Maskenvergleich.

| Seite | OCR-Lauf | Sekunden | Baberu | Text und Lage | Sichtbar |
|---|---|---:|---:|---:|---:|
| 2 | compact4 | 15,288 | 50 | 7/14 | 6 |
| 3 | compact4 | 5,174 | 29 | 5/5 | 4 |
| 4 | compact4 | 22,972 | 83 | 8/11 | 8 |
| 7 | compact2 | 12,495 | 44 | 9/9 | 9 |
| 11 | compact2 | 11,479 | 42 | 8/10 | 8 |
| 12 | compact4 | 12,956 | 42 | 8/8 | 7 |
| 13 | compact4 | 7,749 | 28 | 9/9 | 9 |
| 15 | compact4 | 18,586 | 77 | 15/15 | 15 |
| 20 | compact4 | 5,510 | 18 | 4/4 | 4 |
| 21 | compact2 | 11,771 | 43 | 9/9 | 9 |

Die Zählung verlangt normalisierte Buchstaben und Zahlen, mindestens 60 Prozent Abdeckung und eine offene Lesung. Auf 2 stieg die Quote gegenüber thin2 von 4 auf 7 richtige Lesungen und von 2 auf 6 Ersetzungen. Der falsche Kurztext wurde korrigiert. Auf 4 vorher 6/11, jetzt beide Spalten rechts unten getrennt. Auf 12 waren in compact0 bereits 8/8 richtig (13,658 s, 40 Lesungen), nur 6 sichtbar. Der Absatz neben der Wand ist jetzt gesetzt. Auf 20 unverändert 4/4 (vorher 5,459 s, 18 Lesungen). Die Namen bzw. Bezeichnungen auf 12 und 3 mit identischem Ziel bleiben stehen. Eine korrekte Konturlesung auf 2 scheitert am Satz. Keine falsche sichtbare Ersetzung in der lokalen Freigabeprobe an den Markierungen. 17 Schutzbereiche im Kapitel unverändert. Keine Änderung außerhalb der ausgewählten Markierungen mit 18 Pixeln Toleranz. Das schließt Schäden innerhalb dieser Flächen nicht aus.

Bei der Bildkontrolle von 2 unten links zeigten sich trotz erfolgreichem Status ein Punkt und eine unterbrochene Blasenwand. Gegenüber compact4 änderte compact5 mit derselben OCR dort 0 statt 198 Pixel außerhalb der Innenmaske. Alle dunklen Innenpixel unter 155 lagen in der Löschmaske. Die übrigen 14 Satzbilder der Vergleichsreihe waren pixelgleich mit den jeweiligen OCR-Läufen. Sichtkontrolle der neuen Ausschnitte und Masken, keine vollständige Einzelpixelprüfung des Kapitels.

Eigene Kontrollen in compact2 mit erneutem Satz in compact5. Jeweils Sekunden und Baberu-Aufrufe in Klammern. pairA 10/10 (7,656 und 32), pairB 10/10 (5,761 und 32), tight 12/12 (7,798 und 38), screenA 7/7 (5,641 und 27), screenB 7/7 (6,777 und 29). Alle 14 Schutzflächen unverändert. Zusätzlich zwei neue Rahmenpaare in compactWalls mit vorgegebenen Detektorrechtecken und vorab gespeicherten Referenzen. Ohne Wandtrennung keine Teilung, mit Trennung vier vollständige Lesungen in richtiger Reihenfolge (CPU, 2,63 und 1,33 s, je vier Aufrufe). Nur die Teilfunktion geprüft. 119 gezielte Tests bestanden.

## Schmale Versalien und lange Absätze am 24. Dezember 2026

Ausgangscode 59e2637. Lokale Läufe thin0 und thin2, Vergleich in thin2/Vergleich.html. Koharu HighRes und Baberu-Encoder auf CUDA, Decoder auf CPU. Die festen deutschen Texte dienten dem Satz mit aktivierter Randoption. Keine Luna-Inferenz. Referenzen für 2 und 4 vor der OCR in thin-2-4.json gespeichert. Die Zählung verlangt normalisierte Buchstaben und Ziffern mit mindestens 60 Prozent Abdeckung. Auf 2 sind die Titelwörter wiederholt, auf 4 ist die mehrzeilige Erklärung in drei Textteile aufgeteilt. Die Quote gilt für die Markierungen, nicht für sämtlichen Bildinhalt.

| Seite | Lesung und Lage | Sichtbarer Satz | OCR vorher / danach | Baberu vorher / danach |
|---|---|---|---|---|
| 3 | 3 → 5 von 5 | 2 → 4 | 20,65 / 7,70 s | 26 / 29 |
| 15 | 12 → 15 von 15 | 12 → 15 | 18,40 / 18,29 s | 75 / 77 |
| 2 | 4 von 14 | 2 → 2 | 24,18 / 14,78 s | 40 / 40 |
| 4 | 6 von 11 | 6 → 6 | 21,91 / 21,70 s | 82 / 82 |

Auf 3 wurde die Fehlfreigabe korrigiert, ein kurzes Wort wiedergewonnen und das identische Wort unverändert gelassen. Beim ersten Titelwort verschwanden Randreste. Die beiden verbliebenen dunklen Pixel im Referenzrechteck gehören zur Blasenwand. Auf 15 scheiterte der getrennte lange Absatz vorher an der Längenprüfung. Die Schlusszeile eines anderen Dialogs korrigierte die Namensendung. Die sichtbaren Texte auf den beiden Entwicklungsseiten stiegen von 14 auf 19. Die neuen Seiten blieben bei 8 von 25. Auf 2 wurde eine falsche kurze Lesung im Freigabetest eingesetzt, eine weitere fehlerhafte Lesung am Rand beim Satz blockiert. Alle fünf neuen Schutzmarkierungen blieben unverändert.

Kontrolle 13 erneut 9/9 (7,50 s, 28). Im Zwischenlauf thin1 erreichten 7, 11 und 21 weiterhin 9/9, 8/10 und 9/9 (12,38 s bei 44, 12,07 s bei 42 und 11,77 s bei 43). Abschließender Neusatz dieser drei Seiten sowie von fünf eigenen Paar- und Rasterseiten mit gespeicherter OCR pixelgleich. 113 gezielte Tests bestanden.

## Getrennte Konturen und Randnotizen am 23. Dezember 2026

Ausgangscode 0c24dcf, lokale Läufe reserve0 und reserve1. Auf der RTX 2080 SUPER waren beim Start nur 874 MiB frei. Koharu HighRes, Baberu-Encoder und Decoder liefen auf CPU. Die festen deutschen Texte mit aktiver Randoption dienen der Satzprüfung ohne Luna. Die zuvor markierte Seite 13 diente zur Entwicklung. Die neuen Seiten 15 und 3 wurden vor der OCR in reserve-3-15.json markiert. Gezählt sind normalisierte Buchstaben und Ziffern mit mindestens 60 Prozent Abdeckung, separat dazu sichtbarer Satz. Auf Seite 3 sind die fünf Wörter der Titelkette erfasst, Satzzeichen und Kapitelnummer als Schutzflächen. Kleinstschrift auf gezeichneten Gegenständen ist nicht Teil dieser Quote.

| Seite | Lesung und Lage | Sichtbarer Satz | OCR vorher / danach | Baberu vorher / danach |
|---|---|---|---|---|
| 13 | 5 → 9 von 9 | 4 → 9 | 43,95 / 44,98 s | 21 / 28 |
| 15 | 12 von 15 | 12 → 12 | 62,99 / 62,87 s | 75 / 75 |
| 3 | 3 von 5 | 2 → 2 | 41,16 / 41,22 s | 26 / 26 |

Auf 13 blieben bei beiden Blasenpaaren kleine Stücke einer äußeren Kontur in der Innenmaske. Die Prüfung am unbeschnittenen Strich ermöglichte vier getrennte Lesungen und Masken. Auf der Randnotiz blieb beim ersten Satzversuch ein Punkt des alten Fragezeichens stehen. In der Schlussprobe ist der Punkt entfernt. Die deutsche Schrift fällt kleiner aus. Sichtvergleich in reserve1/Vergleich.html. Auf keiner der drei Seiten änderten sich Pixel außerhalb der markierten Texte mit 18 Pixeln Zugabe. Die sieben Schutzflächen blieben unverändert.

Kein Zuwachs auf den beiden unabhängigen Seiten. Auf 3 blieb ein identisches Wort absichtlich erhalten. Eine fehlerhafte Lesung schmaler Versalien wurde im Freigabetest ersetzt. Auf 15 war eine falsche Namensendung freigegeben, deren Satz scheiterte. Ein verbundenes Blasenpaar blieb ungetrennt. Acht ältere Kontrollseiten aus fixed2 ergaben mit gespeicherter OCR pixelgleiche Satzbilder in reserveControls (7, 11, 21, zwei Rasterseiten und drei Paarseiten). 110 gezielte Tests bestanden.

## Feste Seitenprüfung am 23. Dezember 2026

Ausgangscode 5a3355c. Lokale Referenzen in fixed-7-11-13.json vor der ersten OCR festgelegt. Die Seiten 7 und 11 von Tokyo Ghoul:re dienten zur Entwicklung. Seite 13 wurde nach den ersten Änderungen erstmals geprüft und nicht zur Regelentwicklung verwendet. Vergleich in fixed3/Vergleich.html. Normalisierte Buchstaben und Ziffern mit mindestens 60 Prozent Abdeckung, feste deutsche Texte und aktive Randoption. Koharu HighRes und Baberu-Bildencoder auf CUDA, Decoder auf CPU. Zeiten einschließlich Erkennung, jeweils ein GPU-Lauf. Keine Luna-Inferenz.

| Seite | Lesung und Lage | Sichtbarer Satz | OCR vorher / danach | Baberu vorher / danach |
|---|---|---|---|---|
| 7 | 6 → 9 von 9 | 6 → 9 | 23,57 / 14,82 s | 45 / 44 |
| 11 | 8 → 8 von 10 | 8 → 8 | 13,23 / 14,34 s | 42 / 42 |
| 13 | 5 von 9 | 4 von 9 | Kontrolle 7,83 s | 21 |

Auf 7 wurden beide Absätze samt einleitendem Gedankenstrich und die Listenüberschrift erfasst. Auf 11 blieb vorher bei der Freigabeprobe eine eckige Klammer neben dem Prüftext stehen. Nun bleibt die ganze unsichere Box im Original. Alle 21 sichtbaren Ersetzungen hatten eine Löschmaske. Die fünf Schutzmarkierungen für Effekte und Satzzeichen blieben auch bei Freigabeproben unverändert. Kein verändertes Pixel außerhalb der Textmarkierungen mit 18 Pixeln Zugabe. Diese Stichprobe belegt keine Kapitelquote.

Zusätzlicher CUDA-Lauf vor der letzten Präfixprüfung in fixed2. Seite 6 erreichte 11/11 gelesen, 10 gesetzt (12,30 s, 42 Lesungen), Seite 8 10/12 und 10 gesetzt (16,31 s, 56, einschließlich geschütztem Lachen im Nenner), Seite 21 9/9 (13,94 s, 43). Paarseiten je 10/10 (6,99 und 5,72 s, je 32), Rasterseiten je 7/7 (5,73 und 7,27 s, 27 und 29), kleine Paare 12/12 (9,27 s, 38). 108 gezielte Tests bestanden.

## Zwei weitere Manga-Seiten am 23. Dezember 2026

Ausgangspunkt 41689fc. Vor der ersten OCR 23 Textstellen und eine SFX-Kontrolle auf Tokyo Ghoul:re 6 und 8 markiert. Im vergrößerten Original zwei Abschreibfehler erkannt (abgebrochene Silbe und Länge des Lachens). Erste Referenzen in real0 erhalten, beide Stände mit denselben korrigierten Texten ausgewertet. Alte OCR mit dem Satz aus 41689fc in realBase erneut gesetzt. Die Seiten dienten nach der ersten Messung zur Entwicklung. Gezählt sind normalisierte Buchstaben und Ziffern mit mindestens 60 Prozent Abdeckung der Referenzfläche. Feste deutsche Texte mit Randoption, keine Luna-Inferenz. Der erste GPU-Versuch wurde vor einem Seitenergebnis abgebrochen. Alle folgenden Zeiten dieser Tabelle betreffen Koharu HighRes, Baberu-Encoder und Decoder auf CPU. Tesseract lieferte Positionen. Teilweise liefen CPU-Tests gleichzeitig.

| Seite | Lesung und Lage | Sichtbar gesetzt | OCR vorher | OCR danach | Baberu vorher / danach |
|---|---|---|---|---|---|
| 6 | 9 → 11 von 11 | 8 → 10 | 54,44 s | 49,49 s | 39 / 42 |
| 8 | 9 → 10 von 12 | 9 → 10 | 65,43 s | 74,56 s | 55 / 56 |

Auf 6 verhinderten schmale Konturstücke weit unterhalb der Schrift die Trennung zweier versetzter Dialoge. Beide sind jetzt einzeln gesetzt. Auf 8 wurde ein fehlendes Einzelzeichen über einem zweizeiligen Block bestätigt. Bei einem anderen Dialog erfassten zwei Wortboxen ausschließlich Tinte außerhalb der Zeilenmaske. Der falsche Vorschlag wird jetzt bereits vor der Übersetzung zurückgehalten. Ein als Effekt behandeltes Lachen und die separat markierte SFX-Fläche blieben erhalten.

Die Sichtprüfung entdeckte auf 8 zwei gelöschte Zeichenstriche außerhalb einer Blase trotz korrekter Textlesung. Nach Begrenzung auf die zusammenhängende Textfläche sank die Zahl geänderter Pixel außerhalb der Markierungen mit 18 Pixeln Zugabe von 72 auf 0. Die 11 Pixel auf 6 gehören zum neuen deutschen Satz auf weißem Papier außerhalb der Löschmaske. Die letzte Schutzänderung wurde mit gespeicherter OCR erneut gesetzt. Lokaler Vergleich in real2/Vergleich.html. Eine eigene Satzprobe mit vorgegebenen Wortpositionen zeigte zwei kursive Stellen, eine davon mit vorgegebenem Fettdruck und geändertem Wort.

Kontrollsatz in realControls mit gespeicherter OCR aus screen7 für 13 Seiten. Satzbilder, Löschmasken und Freigabeproben pixelgleich, darunter die früheren Paarseiten, die Rasterseiten und Seiten 14, 18, 19, 21 und 23. Das prüft den Neusatz. Eine erneute OCR des gesamten Altbestands steht aus.

Der vollständige Lauf vor der letzten Maskenänderung ergab 392 bestandene und vier übersprungene Tests in 300,63 s. Nach der Maskenänderung bestanden alle 104 gezielten Tests.

## Raster, verbundene Antworten und Blasenränder am 23. Dezember 2026

Ausgangspunkt bafb76b. Lokale Reihe screen0 bis screen7, vorab markierte eigene Seiten und bestehende Kontrollen. Koharu HighRes und Baberu-Encoder auf CUDA, Decoder auf CPU, Tesseract für Positionen. Jeweils ein GPU-Lauf, teilweise mit parallelen CPU-Tests. Zahlen in Klammern geben OCR-Sekunden und Baberu-Lesungen an. Treffer erfordern passende Buchstaben und Zahlen sowie räumliche Zuordnung. Feste deutsche Texte mit aktiver Randoption, keine Luna-Inferenz. Zusätzlich prüft eine Freigabeprobe auch falsch gelesene offene Bereiche mit Ersatztext. Die Messungen betreffen ausschließlich die Markierungen.

- Zwei eigene Seiten mit Punktraster und diagonalen Streifen stiegen von je 4/7 (8,40 s, 24 und 7,13 s, 25) auf je 7/7 gelesen und sichtbar gesetzt (7,75 s, 27 und 6,81 s, 29). Bei allen sechs Konturblöcken entsprach die rekonstruierte Fläche vor dem Textauftrag pixelgenau dem separat erzeugten leeren Raster. Die sechs Kontrollen für durchgehende Linien, SFX und angeschnittene Konturen blieben auch in der Freigabeprobe unverändert.
- Sechs verbundene Paare mit kurzen Antworten stiegen von 6/12 (9,33 s, 24) auf 12/12 einzeln gelesen und gesetzt (7,68 s, 38). Zwei zusätzliche Randkontrollen mit Querstrichen im Schutzbereich blieben unverändert. Die älteren Paarseiten erreichten je 10/10 (5,50 s und 5,85 s bei je 32).
- Eine Verschiebungsreihe desselben Textes an beiden Blasenwänden zeigte zunächst neun Fehlfreigaben und drei Treffer (7,71 s, 15). Bei einem Treffer blieb ein Teil des Anfangsbuchstabens zurück. Jetzt zwei sichere Treffer und zehn unveränderte Originale (7,08 s, 12). Die Prüfung verbessert die Freigabe, die verschmolzenen Buchstaben selbst sind weiterhin unsicher.
- Die frühere Mischseite blieb bei 8/8 (6,70 s, 47). Im Bildvergleich steht der schwach geneigte Name nun kursiv. Isolierte Schriftprobe mit 32 Wörtern in fünf Größen von Comic Neue, mindestens fünf auswertbare Striche und aufrechte Vergleichsbasis. Der Neigungstest erkannte 125/127 statt 111/127 kursive und 126/153 statt 109/153 fettkursive Proben. Keine zusätzlichen Kursivtreffer in 125 normalen und 158 fetten Proben. Das misst nur die Strichanalyse. In der Satzprobe war Fettdruck im deutschen Text vorgegeben.
- Tokyo Ghoul:re 21 blieb bei 9/9 (11,08 s, 43). Auf 18 blieb die Doppelblase offen (1/3, 14,57 s, 69), auf 19 die Kontur (2/3, 9,83 s, 45) und auf 14 die Infobox (1/2, 15,54 s, 62). Auf 16 und 23 wurden 15/15 und 9/9 gelesen, davon 14 und 8 sichtbar gesetzt (16,46 s, 69 und 12,92 s, 35). Pepper & Carrot Folge 8 erreichte 2/2 und 2/4 (4,15 s, 8 und 3,83 s, 6). Der schräge Buchtitel und der Soundeffekt blieben erhalten. Weitere eigene Kontrollen erreichten 11/11 und 4/5 (6,58 s, 26 und 5,44 s, 29).

In allen 17 Schlussproben blieben die markierten Fehlstellen auch unter der Freigabeprobe unverändert. Vollständiger Testlauf in 229,42 s mit 388 bestandenen und vier übersprungenen Tests. Nach Präzisierung des Berichtstextes nochmals 56 gezielte Tests bestanden.

## Konturschrift, Zahlen und Kursivsatz am 23. Dezember 2026

Ausgangspunkt 721f70c. Lokale OCR mit Koharu HighRes und Baberu-Bildencoder auf CUDA, Decodern auf CPU, Tesseract für Positionen. OCR-Zeiten in Sekunden und Anzahl der Baberu-Lesungen. CPU-Tests liefen teils gleichzeitig. Feste deutsche Vorgaben und aktive Randoption ohne Luna. Gezählt sind markierte, räumlich zugeordnete Texte mit passenden Buchstaben und Ziffern. Schutzflächen werden separat kontrolliert.

Zwei vorab markierte eigene Seiten mit acht unterschiedlichen Konturblöcken und derselben Zahlenbox und Dialogprobe pro Seite. Vorher je 1/6 als vollständige Einheit gelesen und gesetzt (7,45 s bei 24 und 5,63 s bei 21), anschließend je 6/6 (8,52 s und 6,07 s bei je 39). Auf der früheren Kontrollseite mit Konturfragmenten 11/11 statt 10/11 (11,97 s bei 26 statt 6,71 s bei 24). Die zuvor zurückgestellten drei Fragmente erschienen als ein zweizeiliger deutscher Text. Bei der synthetischen Mischprobe jetzt 4/5 statt 3/5 (5,37 s bei 29). Die zuvor als Ziffer gelesene öffnende Klammer wurde bei der Prüfung der Zeilen und Einzelwörter korrekt gelesen.

Eine weitere eigene Seite mit anderen Konturblöcken, zwei kursiven Namen, einer kleinen versetzten Doppelblase und einer hellen Zahlenbox erreichte zunächst 7/8 (8,05 s bei 32). Die große freie Fläche der Box führte zu einer Erstlesung aus Auslassungspunkten. Nach zusätzlicher Prüfung der vollständigen engeren Ansicht 8/8 (11,00 s bei 47). Der verschobene Name blieb kursiv, der zweite Name erschien aufrecht. Die durchgehende Linie zwischen zwei Schriftzeilen und der Soundeffekt blieben erhalten. Diese Seite wurde nach der ersten Messung zur Entwicklung verwendet.

Tokyo Ghoul:re Kapitel 2, Seite 21 weiterhin 9/9 (12,17 s bei 43). Seiten 18, 19 und 14 mit 1/3, 2/3 und 1/2 (16,53 s bei 69 / 10,70 s bei 45 / 17,30 s bei 62). Die ungelösten Stellen blieben in der zusätzlichen Freigabeprobe unverändert. Eigene Doppelblasen-Seiten je 10/10 (5,82 s und 5,56 s bei je 32). Vor der letzten Ergänzung für leere Zahlenboxen auf 16 und 23 alle 15 und 9 markierten Dialoge gelesen, 14 und 8 gesetzt (14,36 s bei 69 und 9,84 s bei 35). Pepper & Carrot Folge 8, Seiten 4 und 5, je zwei markierte Dialoge gesetzt (4,13 s bei 8 und 4,09 s bei 6).

CPU-Testsuite vor der letzten Ergänzung für leere Erstlesungen und helle Schriftkanten gestartet. 383 Tests bestanden und vier übersprungen (235,69 s). Abschließend 79 gezielte Tests bestanden. Erneuter Satz der elf letzten Seiten aus gespeicherter OCR mit abschließender Hintergrundkorrektur. Keine geänderten Pixel außerhalb der erfolgreichen Markierungen mit 18 Pixeln Zugabe. Keine Aussage über die vollständige Erkennung unmarkierter Bereiche.

## Kurze Antworten, gemischter Satz und Konturen am 23. Dezember 2026

Ausgangspunkt 2f049de. Vor der OCR markierte eigene Seiten, vorhandene private Kontrollen und Pepper & Carrot. Koharu HighRes und Baberu-Bildencoder auf CUDA, Decoder auf CPU. Zeiten in Sekunden für die OCR und Zahl der Baberu-Lesungen. Die CPU-Tests liefen teils gleichzeitig. Deutscher Satz mit festen Vorgaben und aktiver Randoption ohne Luna. Die Treffer zählen passende Buchstaben und Ziffern mit räumlicher Zuordnung. Eine zusätzliche Probe setzte auch für abweichende freigegebene Kandidaten Prüftexte ein.

Zwei eigene Seiten mit denselben Texten, unterschiedlichen Größen und entgegengesetzt versetzten Blasen. Vorher je 4/10 einzeln gelesen und gesetzt (14,13 s und 7,67 s, je 32). Die gemeinsame Lesung beider Antworten zählte nicht als Treffer. Abschließend je 10/10 (8,03 s und 5,85 s, je 32). Darunter je vier Doppelblasen mit acht Antworten. Die sechs separaten Satzzeichenproben blieben unverändert. Eine weitere Variante mit gemischten Schriftschnitten erreichte 10/10 (7,91 s, 32). In der Sichtprobe blieb die geklammerte Passage kursiv auf einer Zeile, die explizit fett markierte Schlusszeile fett.

Eine weitere eigene Kontrollseite mit anderen Texten erreichte 10/11 vor und nach der Anpassung (10,09 s bei 33 und 11,42 s bei 24). Darunter acht einzeln zugeordnete Antworten, eine Zahlenbox und ein Dialog mit Anführungszeichen. Die zusätzliche Freigabeprobe veränderte anfangs 3708 Pixel eines Soundeffekts und 1945 Pixel einer in drei Fragmente zerlegten Konturschrift. Nach der Korrektur jeweils null. Die vollständige Konturschrift ist damit noch nicht gelesen. Das angeschnittene Beispiel blieb ebenfalls unverändert. Diese Seite diente nach dem Erstlauf zur Entwicklung des Konturschutzes.

Tokyo Ghoul:re Kapitel 2, Seite 21 von 8/9 auf 9/9 gelesen und gesetzt (12,84 s bei 40 auf 14,35 s bei 43). Die zwei korrigierten Wörter blieben richtig. Ein zuvor als Auslassungspunkte gelesener Einzelbuchstabe wurde in drei Ansichten bestätigt. Die neue deutsche Vorgabe mit Klammer und Fettdruck brauchte vier statt drei Zeilen. Auf den Seiten 18, 19 und 14 weiterhin 1/3, 2/3 und 1/2 (17,55 s bei 69 / 10,85 s bei 45 / 17,63 s bei 62). Die winzige Doppelblase, die Konturschrift und die Infobox blieben auch bei der zusätzlichen Probe pixelgleich. Der kurze Teil der Doppelblase ergab in isolierten Ausschnitten unterschiedliche Vokale.

Seiten 16 und 23 mit 15/15 und 9/9 Dialogen gelesen, 14 und 8 gesetzt (15,42 s bei 69 und 9,92 s bei 35). Pepper & Carrot Folge 8, Seiten 4 und 5, je zwei markierte Dialoge gesetzt (4,02 s bei 8 und 3,90 s bei 6). Synthetische Mischprobe 3/5 (4,36 s bei 15). Kein Nachweis vollständiger Kapitelabdeckung. CPU-Testsuite vor der letzten Kontur- und Anführungszeichenanpassung gestartet, 378 bestanden und vier übersprungen (240,47 s). Abschließend 64 gezielte Tests bestanden.

## Zeichenanzahl und kleine Schrift am 22. Dezember 2026

Ausgangspunkt 0155831. Zwei vor der OCR markierte eigene Seiten mit gleichen sechs Texten in zwei Schriftfamilien, unterschiedlichen Größen und vier Schriftschnitten. Dazu elf vorhandene Prüfseiten. Lokale OCR mit Koharu HighRes und Baberu-Bildencoder auf CUDA, Decodern auf CPU, Tesseract für Positionen. Zeit je Seite in Sekunden für die OCR und Anzahl der Baberu-Lesungen. Die CPU-Tests liefen teils gleichzeitig. Feste deutsche Satzvorgaben mit aktiver Randoption, keine Luna-Anfragen. Gezählt wurden übereinstimmende Buchstaben und Ziffern in den markierten Bereichen.

Tokyo Ghoul:re Kapitel 2, Seite 21 vorher 6/9 korrekt gelesen und gesetzt (10,64 s, 35). Zwei weitere Dialoge waren mit fehlenden Buchstaben freigegeben. Bei beiden enthielt der dunkle Schriftkern einen zusätzlichen hohen Bestandteil. Wort und Zeile bestätigten jeweils die Ergänzung. Abschließend 8/9 korrekt gelesen und gesetzt (14,15 s, 40). Die Blasen behielten sechs und drei Zeilen. Der einzelne Buchstabe blieb unverändert. Die feste Vorgabe für den zweiten Dialog bildet die kursive Klammer nicht ab. Die Übertragung gemischter Hervorhebungen bleibt offen.

Auf den neuen Seiten zunächst 6/6 und 5/6 (7,49 s, 8 und 6,25 s, 11). Eine lange Folge von Satzzeichen ließ sich aus der isolierten Zeilenmaske zweimal vollständig lesen. Abschließend jeweils 6/6 erkannt und sichtbar gesetzt (4,91 s, 9 und 8,15 s, 15). Außerhalb der Markierungen mit 16 Pixeln Zugabe keine Änderungen und keine Löschpixel. Kleine fette und fettkursive Comic-Schrift erschien im ersten Satz zu dünn. Die zusätzliche Flächenprüfung erhielt in der Sichtprobe das Gewicht und die Zahl der Zeilen. Die beiden Seiten wurden auch zur Entwicklung verwendet.

Abschließende Kontrollen auf 18, 19 und 14 mit 1/3, 2/3 und 1/2 gelesen und gesetzt (23,88 s, 69 / 10,06 s, 45 / 17,87 s, 62). Doppelblase, Konturschrift und Zahlenbox auch bei zusätzlicher Probe auf Fehlfreigaben ohne Änderungen oder Löschpixel. Weitere Kontrollen vor der letzten Erweiterung für Satzzeichenschleifen, mit erneutem Satz aus den OCR-Daten nach der Schriftanpassung. Auf 16, 22 und 23 wurden 15/15, 9/9 und 9/9 Dialoge gelesen, davon 14, 9 und 8 gesetzt (14,71 s, 69 / 10,95 s, 40 / 10,35 s, 35). Pepper & Carrot Folge 8, Seiten 4 und 5, vier markierte Dialoge gesetzt (4,11 s, 8 / 3,98 s, 6). Eigene Seite mit Neigung und Raster 14/14 gelesen, 13 gesetzt (6,54 s, 39). Synthetische Mischprobe 3/5 (4,67 s, 15).

CPU-Testsuite vor der Erweiterung für Satzzeichenschleifen gestartet. 374 bestanden, vier übersprungen (239,18 s). Nach der Erweiterung 59 gezielte Tests bestanden.

## Versetzte Dialoge und enge Blasen am 22. Dezember 2026

Ausgangspunkt b9a9acd. Lokaler Serienlauf über 17 Seiten mit Koharu HighRes und Baberu-Bildencoder auf CUDA, Decodern auf CPU, Tesseract für Positionen. Zeitangaben in Sekunden für die OCR, danach Anzahl der Baberu-Lesungen. Satz mit aktiver Randoption und vorgegebenem Deutsch ohne Luna. Die Treffer zählen nur vorab markierte Stellen mit übereinstimmenden Buchstaben und Ziffern. Eine zusätzliche Probe setzte auch abweichende freigegebene Kandidaten ein.

Tokyo Ghoul:re Kapitel 2, neu markierte Seiten 16 und 24. Auf Seite 16 vor und nach der Änderung 15 von 15 Dialogen erkannt, 14 statt 13 sichtbar gesetzt, ein identischer Zieltext. Vorher 16,19 s bei 67 Lesungen, danach 13,89 s bei 67. In einem Kontrollausschnitt an der Nachbarblase wurden von 299 dunklen, mit dem Ausschnittrand verbundenen Pixeln vorher 46 und jetzt null verändert. Der markierte Soundeffekt blieb gleich. Auf Seite 24 blieben beide Schutzflächen und ein separat untersuchtes Randfragment unverändert. Dieses Fragment war zuvor freigegeben. Vorher 14,10 s bei 15 Lesungen, danach 9,61 s bei 15, mit lokalem Gemma-Check.

Seite 19 von null auf zwei von drei gelesen und gesetzt (8,73 s bei 37 auf 12,03 s bei 44). Vier und drei Zeilen bleiben den jeweiligen Blasen zugeordnet. Die Konturschrift oben rechts blieb unverändert. Seite 18 weiterhin eins von drei (16,68 s bei 68), Seite 14 eins von zwei (16,52 s bei 61). Die kleine Doppelblase und die Infobox blieben auch in der zusätzlichen Probe pixelgleich. Einzelne Zuschnitte der Infobox widersprachen sich bei Alter und Gewicht. Nach zusätzlicher Prüfung auf gemeinsam beanspruchte Satzzeichen ergab eine neue OCR auf 19 und 18 identische Satzbilder (12,70 s bei 44 und 17,90 s bei 68).

Kontrollen auf 21, 22 und 23 mit 6/9, 9/9 und 9/9 Dialogen gelesen, 6, 9 und 8 gesetzt (10,44 s bei 35, 10,50 s bei 39, 9,68 s bei 35). Zwei falsche Freigaben auf 21 in der zusätzlichen Probe. Pepper & Carrot Folge 8, Seiten 4 und 5, vier markierte Dialoge gesetzt (4,06 s bei 8 und 4,07 s bei 6). Gemischte synthetische Probe drei von fünf (4,58 s bei 15). Sechs eigene Seiten zusammen 84/84 gelesen, 83 gesetzt, ein Zieltext identisch. Zeiten 5,58 / 6,45 / 5,18 / 5,74 / 5,65 / 5,11 s bei 32 / 39 / 33 / 39 / 35 / 31 Lesungen. Neigung in der Sichtprobe erhalten. Kein Nachweis vollständiger Seitenübersetzung oder allgemeiner Beschleunigung.

Testsuite auf CPU vor der letzten Absicherung gegen gemeinsam genutzte Satzzeichen gestartet. 371 bestanden, vier übersprungen (225,65 s). Mit der Absicherung alle 19 Tests aus test_dialogue_blocks bestanden, einschließlich der neuen Gegenprobe.

## Kleine Doppelblasen und Raster am 22. Dezember 2026

Ausgangspunkt b0ddbb2. Lokale OCR mit Koharu HighRes und Baberu-Bildencoder auf CUDA, Decodern auf CPU, Tesseract für Positionen. Satz mit aktiver Randoption und vorgegebenem Deutsch, keine Luna-Anfragen. Zeiten betreffen die OCR. Auf der vorab markierten Seite 23 von Tokyo Ghoul:re Kapitel 2 wurden anfangs sieben von neun Dialogen einzeln erkannt (12,69 s, 31 Baberu-Lesungen). Die Sichtprüfung zeigte trotz Treffern übermalte Zeichnung. Nach der Korrektur neun einzeln gelesen, acht sichtbar gesetzt (10,61 s, 35 Lesungen). Oben blieb die Figur neben der Blase intakt. Unten blieb ein unsicherer Einsatz am Panelrand aus. Beide Schutzstellen blieben pixelgleich. Der Vergleich außerhalb der Textmarkierungen mit 18 Pixeln Zugabe sank von 962 geänderten Pixeln auf null, auch beim Neusatz der alten OCR.

Auf Seite 21 sechs statt vier von neun einzeln gelesen und gesetzt (11,76 s, 35 Lesungen), Seite 22 weiterhin neun von neun (11,34 s, 39). Pepper & Carrot Folge 8, Seiten 4 und 5, jeweils zwei markierte Dialoge gesetzt (4,11 und 4,13 s, acht und sechs Lesungen). Die kleine Doppelblase auf Seite 18 blieb ungeklärt.

Auf sechs eigenen Seiten vor der letzten Anpassung an schräge Schrift 83 von 84 Referenzen erkannt, 82 sichtbar gesetzt. Einzelzeiten in Seitenreihenfolge 5,26 / 7,86 / 5,39 / 5,89 / 6,39 / 5,46 s bei 32 / 37 / 33 / 39 / 35 / 31 Lesungen. Die noch fehlende schräge Beschriftung wurde im anschließenden Einzellauf erkannt und mit Neigung gesetzt (14 von 14 gelesen, 13 gesetzt, 8,96 s, 39 Lesungen). Ein identischer Zieltext blieb absichtlich unverändert. Kein gemeinsamer abschließender Lauf aller sechs Seiten. Vor der Winkelanpassung 367 Tests bestanden und vier übersprungen. Abschließend 49 gezielte Tests bestanden.

## Schriftbild und kurze Antworten am 22. Dezember 2026

Tests unter Windows mit UTF-8 und für den Testprozess ausgeblendeter CUDA-GPU. Der vor der abschließenden Klammerprüfung gestartete Gesamtlauf hatte 359 bestandene und vier übersprungene Tests in 305,44 s. Auf dem abschließenden Stand bestanden 31 gezielte Tests, einschließlich des Neusatzes einer alten Lesung mit fehlerhafter Klammer.

Vergleich mit 86749e9 auf 16 Seiten mit identischen gespeicherten OCR-Daten und festen deutschen Texten. Enthalten sind sechs Seiten Tokyo Ghoul:re Kapitel 2, drei Farbseiten aus Pepper & Carrot Folge 8 und sieben eigene Seiten. Für 94 passend gelesene und sichtbar gesetzte Stellen blieb der Einsatz erhalten. Die aufgezeichneten Löschmasken der Satzprobe waren identisch. Satzzeit mit Messinstrumentierung insgesamt 8,06 s zuvor und 7,94 s danach. Daraus lässt sich kein belastbarer Geschwindigkeitsvorteil ableiten. Keine Luna-Anfragen und keine Bewertung der Übersetzungsqualität.

Für 24 gesetzte Blöcke lagen sowohl die Tintenbänder des Ausgangstexts als auch die gesetzten Zeilen zur Auswertung vor. Zusammenhängende belegte Bildzeilen ab vier Pixeln Höhe zählen hier als Band. Bei 19 statt 16 Blöcken stimmte die Zeilenzahl überein. Die Summe der absoluten Abweichungen sank von zehn auf fünf Zeilen. Auf Seite 21 blieben fünf und sechs Zeilen statt jeweils vier erhalten. Auf Seite 22 blieben fünf statt drei Zeilen erhalten. In zwei Blasen auf Farbseite 4 wuchs die Höhe des gesetzten H von 14 und 10 auf jeweils 18 Pixel. Die kurzen Punkte vor und nach dem Text hatten zuvor den Median der Wortgrößen gedrückt. Die Neigung der Handschrift wurde nur teilweise getroffen. Ein gerastertes eigenes Schild brauchte weiter zwei statt einer Zeile, weil geschützte Punkte die freie Fläche unterbrechen.

Die neue Kontrollseite 22 wurde vor der ersten OCR mit neun Dialogen und einem Geräusch markiert. Erst nach dieser Baseline diente die versetzte Doppelblase zur Entwicklung. Die Suche nach neuen Trennstellen auf den 16 Seiten ergab zwei Fälle, beide mit einer kurzen Antwort neben einem längeren Absatz. Die echte OCR lief für diese beiden Seiten erneut. Zeiten umfassen Erkennung und Lesung, ohne Satz. Koharu Layout HighRes, Baberu-Bildencoder und Decoder liefen auf der CPU. Ein erster CUDA-Versuch auf Seite 22 wurde nach rund fünf Minuten ohne Ergebnis abgebrochen. Die CPU-Messungen unter wechselnder Last sind kein Gerätevergleich.

| Probe | Zeit | Baberu-Lesungen | Einzeln gelesen und sichtbar gesetzt |
| --- | ---: | ---: | --- |
| Seite 22 vor der Trennung | 72,45 s | 38 | 7 von 9 Dialogen |
| Seite 22 mit Trennung | 55,33 s | 39 | 9 von 9 Dialogen |
| Eigene Seite mit Trennung | 43,11 s | 15 | 3 von 5 Markierungen |
| Eigene Seite mit zusätzlicher Klammerprüfung | 59,02 s | 15 | 3 von 5 Markierungen |

Die beiden neuen Paare wurden je Blase auf Lesung, Lage, Löschmaske und sichtbaren Satz geprüft. Beim markierten Geräusch blieben Maske und Differenz leer. Auf der eigenen Seite blieben Konturschrift und Infobox stehen. Die Infobox hatte eine als Ziffer gelesene öffnende Klammer. Mit einem erzwungenen kurzen Testtext änderte die falsche Freigabe zuvor 3.399 Pixel. Nach der Prüfung waren es null, sowohl mit gespeicherter Lesung als auch nach frischer Erkennung. Die richtige Zahl wurde damit nicht rekonstruiert.

## Schutz vor Teilfreigaben unter Windows am 21. Dezember 2026

Baseline a0d2cdf. RTX 2080 SUPER mit CUDA für Koharu Layout HighRes und Baberus Bildencoder. Beide Baberu-Decoder liefen auf der CPU. Tesseract 5.5.3 lieferte die Positionen. Die OCR lief pro Seite nacheinander. Deutscher Satz mit festen Texten und aktiver Randoption. Die Freigabeprobe gab auch falsch freigegebenen Kandidaten einen kurzen Testtext, um unerwünschte Änderungen sichtbar zu machen.

| Prüfseite | OCR vorher | OCR danach | Baberu-Lesungen vorher → danach |
| --- | ---: | ---: | ---: |
| Tokyo Ghoul:re Kapitel 2, Seite 18 | 29,56 s | 30,62 s | 76 → 68 |
| Seite 19 | 11,86 s | 35,21 s | 38 → 36 |
| Seite 14 | 19,54 s | 41,59 s | 61 → 61 |
| Seite 21, vorab markierte Kontrolle | 12,48 s | 14,12 s | 32 → 32 |
| Seite 9, Zeitvergleich | 20,26 s | 22,32 s | 78 → 78 |
| Pepper & Carrot Folge 8, Seite 4 | 5,11 s | 7,22 s | 8 → 8 |
| Folge 8, Seite 5 | 5,01 s | 5,75 s | 6 → 6 |

Die Zeiten sind Einzelmessungen vor dem Satz. Die abschließende Prüfung wurde nach anhaltend hoher GPU-Auslastung in mehreren Prozessen wiederholt. Die Seiten 14 und 19 waren in der Baseline aufgewärmt und im abschließenden Vergleich jeweils die erste Seite im Prozess. Die Referenz FURIOUS auf Seite 18 wurde am Original abgeglichen und erneut gelesen. Die kleine Doppelblase blieb in der Baseline wegen widersprüchlicher Lesungen stehen. Die neue Regel erkennt ihre zwei Innenbereiche und meldet die fehlende getrennte Bestätigung. Die Infobox auf Seite 14 blieb in beiden Läufen pixelgleich.

In der Konturschrift oben rechts auf Seite 19 gab die Baseline ein Wort aus der ersten Zeile und eine falsch gelesene letzte Zeile frei. Die beiden Löschmasken umfassten im markierten Ausschnitt 2.016 Pixel. In der Freigabeprobe änderten sich dort 1.829 Bildpixel. Danach blieben der markierte Schriftblock und die Bildpixel darin erhalten. Beide Fragmente stehen mit Prüfgrund im Bericht.

Auf der vorab markierten Seite 21 wurden vier von neun Stellen jeweils gelesen, der richtigen Blase zugeordnet und sichtbar gesetzt. Eine zweite, breiter verbundene Doppelblase wurde weiterhin als eine Region ausgegeben. In Pepper & Carrot blieben die vier Dialoge korrekt zugeordnet und sichtbar gesetzt. Buchcover und Soundeffekt auf Seite 5 blieben auch in der Freigabeprobe pixelgleich. Der Zeilensatz auf Seite 4 änderte am geprüften Blasenrand vorher 61 farbige Pixel. Mit dem Farbrandschutz waren es null. Auf sechs wiederverwendeten eigenen Seiten waren 77 von 84 Buchstaben- und Ziffernfolgen freigegeben, 76 Stellen erhielten sichtbaren deutschen Satz. Der Vergleich ignoriert Leerzeichen und Interpunktion und zählt nur die vorab markierten Stellen.

Auf einer neu gezeichneten Seite blieben der markierte Schriftblock mit weißem Saum und die eng verbundene Doppelblase im Original. Die Freigabeprobe änderte im Schriftblock 3.777 Pixel in der Baseline und danach null. Ein korrekt gelesener Nachbardialog wurde in beiden Ständen gleich gesetzt. Eine Zahl in der eigenen Infobox blieb falsch freigegeben.

Die Stichprobe mit 76 sichtbaren Stellen auf den sechs eigenen Seiten wurde direkt nach der OCR gesetzt. Ein separater Satzlauf aus gespeicherter OCR fand auf der ersten eigenen Seite sieben der 14 Masken wieder. Der Effekt ließ sich mit derselben Seite auch in der Baseline reproduzieren.

Die OCR-Stichprobe erforderte keine Entscheidung von Gemma. In einer getrennten lokalen Sprachprobe mit `gemma3:1b` brach der Kaltstart mit dem bisherigen Zeitlimit von 25 Sekunden ab. Eine Messung mit längerem Zeitlimit lieferte nach 98,31 Sekunden die erwarteten Entscheidungen. Ein weiterer Aufruf über die App-Funktion mit dem neuen Limit von 120 Sekunden lieferte dieselben Entscheidungen in 5,73 Sekunden. Ollama meldete das Modell vollständig im Grafikspeicher.

Im Gesamtlauf bestanden 352 Tests, vier wurden übersprungen. Nach der Ergänzung des Farbrandschutzes bestanden die 30 gezielt wiederholten OCR- und Satztests.

Die Farbstichprobe stammt aus [Pepper & Carrot, Folge 8 von David Revoy, englische Übersetzung Alex Gryson](https://www.peppercarrot.com/en/webcomic/ep08_Pepper-s-Birthday-Party.html). Die lokalen Ausschnitte mit deutschem Testsatz stehen unter [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Berichte, Löschmasken und Sichtvergleich liegen außerhalb von Git in `%TEMP%/umt-universal-e9ca181/windows-ocr-20261221`.

## Getrennte Dialoge am 18. Dezember 2026

Nur englische OCR mit CUDA. Auf Tokyo Ghoul:re Kapitel 2, Seiten 5, 6, 9, 12, 14 und 16 wurden die Buchstabenfolgen von 31 ausgewählten Textstellen jeweils einzeln gefunden. Auf den zuvor ungenutzten Seiten 18 und 19 stimmten 13 weitere markierte Stellen. In der verkleinerten Vorschau war FURIOUS fälschlich als FORENSICS notiert. Das vergrößerte Original bestätigte die OCR. Vergleich pro Seite ohne Satzzeichen, Ziffern und Leerzeichen, ergänzende Sichtprüfung der Reihenfolge. Keine vollständige Seitenbewertung. Seite 9 benötigte im abschließenden Lauf 20,43 Sekunden, Pepper & Carrot Folge 7 Seite 4 benötigte 8,31 Sekunden. Die vier markierten Blasen wurden vollständig gelesen. In Folge 8 Seite 2 ist die Aufschrift auf dem Brief lesbar, der Hintergrund bleibt geschützt.

## Baberu auf der RTX 4060 Laptop GPU am 18. Dezember 2026

Ausgangspunkt fbd9d01. Auf der bisher mit 63,51 Sekunden gemessenen Seite dauerte ein erneuter Lauf mit Koharu CUDA und Baberu CPU 37,96 Sekunden. Koharu benötigte 3,85 Sekunden. Bei 84 unterschiedlichen Ausschnitten verbrauchte Baberu 31,65 Sekunden, davon der Bildencoder 17,43 Sekunden. Die Messung enthält Modellstart und Instrumentierung. Die GPU-Auslastung erreichte während Koharu kurz 100 Prozent.

Acht Ausschnitte nach Aufwärmen auf demselben Rechner benötigten 2,93 Sekunden auf der CPU, 1,43 Sekunden mit CUDA für den Bildencoder und 4,69 Sekunden mit CUDA für alle drei Teilmodelle. Bei zwei der acht Ausschnitte wich der rohe Text des gemischten Betriebs von der CPU-Lesung ab. Der sequenzielle Decoder bleibt auf der CPU.

Mit integriertem GPU-Schalter benötigte Seite 9 mit erneut 84 Lesungen 22,74 Sekunden, davon 17,36 Sekunden für Baberu einschließlich Decoder. Seite 14 benötigte 17,32 Sekunden. Die drei Farbseiten benötigten 3,66 bis 4,34 Sekunden, die sechs eigenen Seiten 4,76 bis 7,41 Sekunden. Das sind Einzelmessungen ohne Übersetzung oder Satz. Die elf mit vorgegebenen deutschen Texten gerenderten Bilder waren pixelgleich mit dem vorherigen Stand. Auf den fünf Comicseiten wurden erneut 18/23 und auf den eigenen Seiten 79/84 Stellen eingesetzt. Eine zuvor falsch gelesene Randnotiz auf Seite 14 entfiel. Die vorgegebenen Testtexte decken nur die markierten Stellen ab.

## Randzeichen und Konturschrift am 18. Dezember 2026

Referenz 175f2c9. Koharu mit CUDA, Baberu, feste deutsche Testtexte, Randoption aktiv. Die Überprüfung zählt passende Buchstabenfolgen am markierten Ort mit erfolgreichem Satz. Ziffern und Satzzeichen erfordern eine Sichtprüfung. Die Stichproben bewerten keine Übersetzungsmodelle.

| Stichprobe | Vorher | Nachher | OCR vorher | OCR nachher |
|---|---:|---:|---:|---:|
| Eigene sechs Testseiten | 77/84 | 79/84 | 15,52–20,70 s je Seite | 12,19–18,93 s je Seite |
| Pepper & Carrot Folge 8, Seiten 1 und 2 | 2/4 | 3/4 | 15,89 s | 20,19 s |
| Tokyo Ghoul:re Kapitel 2, Seite 9 | 6/10 | 7/10 | 42,38 s | 63,51 s |
| Separate Kontrolle, Folge 8 Seite 3 | 2/2 | 2/2 | 11,67 s | 11,68 s |
| Separate Kontrolle, Kapitel 2 Seite 14 | 6/7 | 6/7 | 47,23 s | 48,97 s |

Die ersten drei Gruppen dienten der Entwicklung. Auf Seite 9 war die Referenz aus der Vorschau falsch. Im vergrößerten Original steht B+. Die alte Lesung BY passte zu keiner der beiden Referenzen. Bei zwei verbundenen Blasen wurde der Text zusammen gelesen und verfehlte deshalb beide Einzelziele. Auf den beiden separaten Seiten standen die Prüfpunkte vor der ersten Inferenz fest. Es gab dort keinen messbaren Gewinn. Alle markierten Kontrollflächen ohne Text blieben im Satztest pixelgleich. Der Test setzt ausschließlich vorgegebene Treffer ein. Er kann unerwünschte Freigaben an anderen Stellen übersehen.

Nach den letzten Maskenänderungen wurde der Satz aus allen elf OCR-Ergebnissen erneut ausgeführt. In der betroffenen Blase auf der zweiten Farbseite änderte die erzwungene Ersetzung vorher 337 von 491 Pixeln der ermittelten farbigen Randflächen. Mit der neuen Maske blieben alle 491 unverändert. Sichtproben und Skripte liegen lokal unter out/OCR-Probe-20261218. Die Zeiten sind Einzelmessungen und schließen den Satz aus.

Quelle der neuen Farbseiten ist [Pepper & Carrot, Pepper’s Birthday Party von David Revoy, englische Übersetzung Alex Gryson](https://www.peppercarrot.com/en/webcomic/ep08_Pepper-s-Birthday-Party.html). Lokale Ausschnitte mit deutschem Testsatz unter [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Die Schwarz-Weiß-Seiten stammen aus dem bisherigen lokalen Prüfbestand.

## Spalten und schräge Schrift am 17. Dezember 2026

Wiederholung der sechs eigenen Seiten mit Koharu CUDA, Baberu und festen deutschen Testtexten. Die OCR dauerte 15,52 bis 20,70 Sekunden pro Seite. 77 von 84 Stellen wurden passend gelesen und eingesetzt. Eine identische Vorgabe blieb unverändert. Vier Stellen fehlten, zwei Lesungen waren falsch. Das Verfahren prüft die Buchstabenfolge ohne Satzzeichen. Wiederverwendete Beispiele sind kein unabhängiger Test.

Im Sichtvergleich out/OCR-Spalten-20261217.png stehen jeweils Original und Ergebnis nebeneinander. Drei Spalten hatte Koharu bereits lokalisiert. Drei weitere fand die Zusatzsuche. Alle sechs wurden vollständig gelesen. Fünf erhielten senkrechten Neusatz, eine blieb pixelgleich. Die längeren deutschen Wörter auf zwei Rasterstreifen nutzen freie Musterfläche außerhalb der Messgrenzen. Sichtvergleich in out/OCR-Raster-20261217.png.

Tokyo Ghoul:re, Kapitel 2, Seite 17 benötigte 39,45 Sekunden für die OCR und 1,50 Sekunden für den Satz. Alle elf markierten Dialoge wurden eingesetzt. Der schräge Effekt wurde als unsicher gemeldet. Die Übersetzung von Soundeffekten war deaktiviert.

## Serienübergreifende Stichprobe vom 15. Dezember 2026

Ausgangspunkt war e9ca181. Erwartete Dialogstellen und deutsche Testtexte wurden vor der OCR festgelegt. Beide Fassungen verwendeten Koharu mit CUDA, Baberu, die erweiterte englische Erkennung und die Randoption. Der Bildsatz erhielt denselben deutschen Testtext, wenn die Buchstabenfolge passte. Die Messung betrifft Erkennung und Satz. Eine Bewertung der Übersetzungsqualität erfordert einen eigenen Modelllauf.

| Probe | Stellen | Richtig gelesen vorher / nachher | Eingesetzt vorher / nachher |
|---|---:|---:|---:|
| Schwarz-Weiß, Kapitel 2, Seiten 5, 12, 17 und 20 | 36 | 23 / 30 | 21 / 30 |
| Farbe, Folge 7, Seiten 1 bis 5 | 11 | 8 / 8 | 7 / 7 |
| Vier selbst erstellte Seiten | 56 | 29 / 50 | 29 / 50 |
| Zwei zurückgehaltene Schriftvarianten | 28 | 12 / 24 | 11 / 23 |

Eine Lesung zählt, wenn ein freigegebener Rahmen den vorab bestimmten Mittelpunkt enthält und die Buchstaben übereinstimmen. Großschreibung, Leerzeichen und Interpunktion bleiben bei der Zählung außen vor. Ein Einsatz erfordert zusätzlich geänderte Pixel im Rahmen. Zur Sichtprüfung gehören deshalb auch alte Buchstabenreste, Schriftgröße, Maskengrenzen und Linien. Auf der Schwarz-Weiß-Seite 17 stieg die Zahl der eingesetzten Dialoge von fünf auf elf. Ein schräges Geräusch blieb fälschlich als Dialog freigegeben. Insgesamt lagen fünf weitere freigegebene Lesungen auf den Schwarz-Weiß-Seiten, vier auf den Farbseiten und drei auf den selbst erstellten Seiten außerhalb der passenden Zuordnungen. Darunter sind ungenaue Lesungen, zusammengefasste Blasen und Lautäußerungen. Die dialogfreie Farbseite blieb pixelgleich. Auch in den kontrollierten Augen-, Gesichts- und Randbereichen der sechs eigenen Seiten änderte sich kein Pixel.

Erkennung inklusive OCR dauerte im neuen Lauf auf den vier Schwarz-Weiß-Seiten rund 12 bis 60 Sekunden pro Seite, auf den Farbseiten rund 4 bis 13 Sekunden. Auf den selbst erstellten Seiten lagen fünf Zeiten bei 15 bis 21 Sekunden. Bei paralleler GPU-Auslastung dauerte eine Messung 177 Sekunden. Die Hardware war eine RTX 4060 Laptop GPU. Für Leistungsvergleiche die Läufe einzeln wiederholen.

Verwendet wurden lokal [Tokyo Ghoul:re, Kapitel 2 von Sui Ishida über die MangaDex-Schnittstelle](https://mangadex.org/chapter/906c8b32-1f48-48e7-9805-420c184ab075) und [Pepper & Carrot, The Wish von David Revoy, englische Fassung von Alex Gryson](https://www.peppercarrot.com/en/webcomic/ep07_The-Wish.html). Die farbigen Prüfausschnitte wurden beschnitten und für den Satztest bearbeitet. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Teilprobe vom 15. Dezember 2026. Qwen3 8B über Ollama mit 16 384 Kontexttokens auf der RTX 4060 Laptop GPU. Neun Seiten vor Abbruch gespeichert. Seite 17 benötigte 45,35 s einschließlich Modellstart, Seite 27 49,15 s und Seite 35 25,25 s. Auf Seite 27 und 10 scheiterte die Transkriptprüfung. Keine abschließende Rangfolge und kein Luna-Vergleich.

## Dialogprüfung unter Windows vom 15. Dezember 2026

Für zwölf Seiten liefen Koharu auf der RTX 4060 Laptop GPU und Baberu auf der CPU erneut. Für zwölf weitere Seiten wurden die OCR-Ergebnisse vom 14. Dezember geladen. Die lokale Übersetzung mit Bergamot und der Satz liefen für alle 24 Seiten jeweils separat mit demselben aktuellen Manga-Glossar. Auf den drei Schwerpunktseiten enthielt der für ChatGPT vorbereitete Kontext die Stilnotiz jeweils an erster Stelle. Es wurde keine Cloud-Anfrage gesendet.

| Seite | Erkennung und OCR | Übersetzung | Satz | Sichtprüfung |
|---|---:|---:|---:|---|
| 17 | 19,49 s | 0,37 s | 0,73 s | „Er hängt wirklich / an mir …“ und die Rückfrage „An dir …?“ |
| 27 | 39,76 s | 1,39 s | 1,52 s | Du-Anrede im schwarzen Panel und beide schrägen Nebenbemerkungen erkannt |
| 35 | 25,82 s | 1,03 s | 1,15 s | Durchgehende Du-Anrede in den geprüften Blasen, stellenweise noch wörtlich |

Alle 158 zuvor eingesetzten Texte blieben an denselben Positionen übersetzt. 16 Übersetzungen änderten sich. Ein zusätzliches Wort auf Seite 27 wurde eingesetzt. Der Bildvergleich enthält 36 Ausschnitte mit je drei Fassungen, davon 20 mit Änderungen an Wortlaut oder Bild. Die Zahlen beschreiben die Stichprobe. Sie erlauben keine Aussage über die Vollständigkeit des Kapitels.

## Dritte Windows-Stichprobe vom 14. Dezember 2026

Lokale Prüfung mit Koharu auf der RTX 4060 Laptop GPU, Baberu, Bergamot und dem aktuellen Serienglossar. Die OCR lief auf ganzen Seiten, die Übersetzung und der Satz anschließend jeweils für alle freigegebenen Texte der Seite. Das Profil wurde nur gelesen. Eine separate HTML-Datei zeigt 64 gezielt ausgewählte Stellen auf 24 Seiten. 59 wurden eingesetzt, zwei lautgleiche Texte und zwei Soundeffekte blieben erhalten. Eine Fußzeile wurde nur zur Prüfung gelesen. Die Auswahl misst weder die kapitelweite Erkennungsrate noch die sprachliche Qualität. Die Cloud-Übersetzung wurde nicht aufgerufen.

| Seite | Erkennung und OCR | Übersetzung | Satz | Sichtprüfung |
|---|---:|---:|---:|---|
| 24 | 10,20 s | 0,51 s | 0,79 s | Einzeilige Frage auf dunklem Raster mit der Glossarform „Dämon?“ |
| 26 | 9,50 s | 0,10 s | 0,33 s | Titel zweimal als „Dämonenkönig“, einmal über zwei räumlich getrennte Stellen |
| 36 | 8,94 s | 0,08 s | 0,29 s | Verzerrter Ausruf einschließlich beider Satzzeichen, Wortlaut unverändert |
| 52 | 9,22 s | 0,05 s | 0,16 s | Unterbrochene Frage in drei Teilen, senkrechter Laut erhalten |
| 54 | 5,38 s | 0,02 s | 0,51 s | Vollständige Satzzeichen und wiederholtes Punktraster in Wolken |
| 58 | 21,69 s | 0,02 s | 0,06 s | Beide kleingedruckten Zeilen in Wortpaaren gelesen, im Original belassen |

Für die vier großen Schriftstellen auf Seite 24 und 26 wurde der Satz zusätzlich isoliert mit beiden Stellungen der Randoption wiederholt. Beide Läufe veränderten jeweils 24 675 Pixel auf Seite 24 und 25 268 Pixel auf Seite 26. Außerhalb der um sechs Pixel nach innen versetzten OCR-Rahmen änderte sich kein Pixel. Das prüft die räumliche Begrenzung. Die Rekonstruktion innerhalb der Schrift erfordert weiterhin Sichtkontrolle.

Die Zeiten sind Einzelmessungen. Die frühere Satzprobe verwendete ein leeres Glossar. Mit dem aktuellen Profil führte ein kürzerer Eintrag innerhalb eines längeren Begriffs zu unnötigen Nachübersetzungen. Der Abgleich erfolgt daher pro Vorkommen. Die deutsche Wortstellung wurde bei einer längeren Frage durch Ersetzen der übersetzten Bezeichnung im vollständigen Satz erhalten. Förmliche und vertraute Anrede wechseln bei Bergamot weiterhin.

## Zweite Windows-Stichprobe vom 14. Dezember 2026

20 ausgewählte Seiten, davon 34 einzeln betrachtete Stellen. Lokale Originale, OCR-Daten und der HTML-Vergleich bleiben außerhalb des Repositorys. Englische OCR mit Baberu und Koharu auf CUDA, anschließender deutscher Probesatz mit Bergamot und aktivierter Randoption. 30 Stellen wurden eingesetzt. Zwei große Aufschriften und eine sehr kleine Fußzeile blieben zur Prüfung stehen, ein gedehnter Laut blieb als Soundeffekt erhalten. Die Stichprobe ist gezielt ausgewählt und liefert keine kapitelweite Trefferquote. Die Modellwahl des Nutzers für die eigentliche Übersetzung wurde nicht verändert.

| Stichprobe | Erkennung und OCR der Seite | Ergebnis |
|---|---:|---|
| 7 | 18,19 s | Vier Zeilen im zuvor leeren Erzählkasten |
| 16 | 15,88 s | Drei zusätzliche vollständige Lesungen auf dunklem Grund |
| 25 | 11,00 s | Letzte Zeile im Sprechblasentext enthalten |
| 27 | 19,51 s | Langer Absatz mit weißer Kontur und dreizeilige Frage |
| 35 | 15,31 s | Zwei getrennte Blasen anstelle eines gemeinsamen Panelrahmens |
| 47 | 8,19 s | Kleine Frage im eigenen Rahmen |

Einzelmessungen bei wechselnder Systemlast. Parallel gestartete GPU-Läufe führten zu längeren Laufzeiten und einmal zu einem CUDA-Fehler im Modelltest. Für vergleichbare Zeiten die Prozesse nacheinander starten. Die deutschen Beispiele zeigen bei Bergamot weiterhin Wechsel zwischen vertrauter und förmlicher Anrede.

## Windows-Stichprobe vom 14. Dezember 2026

Englisch, erweiterte Geometrie, Koharu auf der RTX 4060 Laptop GPU mit CUDA, Baberu auf der CPU. Lokale Originale und Ergebnisse bleiben außerhalb von Git. Die Zeiten sind Einzelmessungen in Sekunden. Den Satz mit gespeicherten und redigierten Texten separat geprüft.

| Seite | Regionen | OCR | Satz | Befund |
| --- | ---: | ---: | ---: | --- |
| 9 | 5,60 | 8,72 | 1,15 | Gedehnte Wiederholung in zwei Feldern. Im geprüften Gesichtsausschnitt und am linken Panelrand keine geänderten Pixel. |
| 10 | 2,85 | 17,23 | 0,95 | Zwei getrennte Lesungen pro Teil bestätigen auch den kleinen schrägen Nachsatz. |
| 14 | 6,29 | 6,32 | 0,51 | Alle fünf Menüoptionen und beide weiß umrandeten Dialoggruppen erkannt. |
| 17 | 4,32 | 4,29 | 0,39 | Siebenzeiliger Block vollständig gelesen. Einzelne andere Buchstaben bleiben falsch. |

Gemma 3 1B hielt auch den vorher fehlerhaften Nachsatz für plausibel. Das Votum genügt bei gescheiterter Bildprüfung nicht. In einem getrennten lokalen Bergamot-Lauf auf Seite 9 (0,51 s für fünf Einträge) blieb die Verneinung in der richtigen Reihenfolge. Die formelle Anrede passt schlecht zur Szene. Bei einem zusammengesetzten Substantiv auf Seite 17 variierte die deutsche Wortbildung bis hin zu Fantasiewörtern. Die ChatGPT-Übersetzung wurde nicht neu angefragt.

Von 43 früheren Positionswarnungen wurden 18 ausgewählte Originalbereiche mit gespeicherter Geometrie erneut gelesen. Zehn ließen sich mit deutschen Testtexten setzen. Das ist keine Trefferquote für vollständige Kapitel oder für bisher unentdeckte Regionen.

## Sprachplausibilität nach Baberu

- [Ollama-Bibliothek: Gemma 3 1B](https://ollama.com/library/gemma3:1b), ungefähr 806 MB, Gemma-Nutzungsbedingungen. Nur auf Nutzeranfrage geladen, Gewichte bleiben außerhalb des Projekts.
- [Ollama: strukturierte Ausgaben](https://docs.ollama.com/capabilities/structured-outputs). Der lokale Check liefert nur Ja/Nein je Text-ID und darf nichts umschreiben. Sprachplausibilität allein beweist keine genaue Transkription.
- Lokaler Kurztest mit dem Gemma-3-1B-Gewicht aus der Ollama-Bibliothek und llama.cpp: 13/13 synthetische englische, japanische und chinesische Beispiele wie erwartet, inklusive gedehnter Dialoge und Zeichenmüll. Keine Aussage über die Trefferquote auf ganzen Seiten; Ollama-HTTP und Übergabe an die Übersetzung sind zusätzlich mit Test-Doubles abgedeckt.

Die OCR-Vorschau bietet [Baberu OCR v1.2](https://huggingface.co/genshiai-daichi/baberu-ocr) als lokalen Vergleich auf ausgewählten Ausschnitten. Die Apache-2.0-Modelldateien werden aus Revision `b986843` separat geladen und geprüft. Die Trainingsdaten stammen unter anderem aus Manga109-s; sie werden nicht mitgeliefert.

## Koharu Layout HighRes

- [Original](https://huggingface.co/mayocream/koharu-layout-highres), Mayo Takanashi, Apache 2.0. [ONNX-Export mit Lizenz und NOTICE](https://huggingface.co/erdeneetemp/koharu-layout-highres-onnx), unveränderte Gewichte der Originalrevision `68077eb`, SHA-256 im Installer festgelegt. Keine Modellgewichte oder Trainingsbilder im Repository.
- Koharu unterscheidet Dialog/Text und SFX. Nur die beiden Textklassen erscheinen in der Vorschau; Koharu-Boxen und Masken lokalisieren die Region, die der bestehende OCR-/Renderpfad liest. Die normalen Regeln für sichere Bildbearbeitung bleiben aktiv.

Stand 10. Dezember 2026. Revisionen wurden über Git ermittelt, öffentliche Releases separat über GitHub geprüft. Für die eigenen Repositories waren weder in den geprüften Ständen noch in den GitHub-Repositorydaten explizite Lizenzen ausgewiesen. Der Prototyp enthält eigenen Code. Für spätere Übernahme und Verteilung sind die Rechte an den jeweiligen Komponenten und Assets zu dokumentieren.

## Eigene Referenzprojekte

| Projekt | Geprüfter Stand | Relevanz |
| --- | --- | --- |
| [OnePieceTube_to_PDF](https://github.com/theTscheZ/OnePieceTube_to_PDF) | `main` `1b0fdc3`, veröffentlichtes Android-APK 1.1.0 | `scraper.py` und `onepiece_downloader.py` bieten Kapitellisten, Seitenabruf und PDF-Export. Die quellenspezifische Seitenermittlung gehört später in einen Provider. |
| [Android-Branch](https://github.com/theTscheZ/OnePieceTube_to_PDF/tree/codex/android-manga-reader) | `e2b3b86`, App-Versionsname 1.1.1, zuletzt veröffentlichter Stand 1.1.0 | Wertvollste Reader-Grundlage. Kotlin/Compose, `MangaPageView.kt`, `ReadingOrder.kt`, `Library.kt`, `JpegPdfWriter.kt`, `DownloadWorker.kt` und `AutoUpdates.kt` decken PDF-Rendering, RTL, Lesefortschritt und automatische Downloads ab. Android SDK 35, Java 17, minSdk 26, AndroidX WorkManager, OkHttp und Jsoup. Reader- und Kapiteltests vorhanden. Der neuere Branch wurde hier gelesen, sein APK-Build und die Funktion des älteren Release-APKs wurden noch nicht geprüft. |
| [SD-Remote-Generation](https://github.com/theTscheZ/SD-Remote-Generation) | `main` `390d340`, im Quellcode 0.10.8, veröffentlichtes APK 0.10.3 | `PcControlClient.kt`, `A1111Api.kt`, `RemoteViewModel.kt`, `GenerationStatusService.kt`, `SecureStore.kt` und Python-PC-Helper zeigen Endpunktauswahl, Tailscale, Statusabfragen und sichere Speicherung. Interessant für Transfer und Auftragsstatus. |
| [DeviantArt-App-multi-img-download-fix](https://github.com/theTscheZ/DeviantArt-App-multi-img-download-fix) | `main` `de42fd0`, Versionsstand 0.1.8 im Commit, kein öffentliches GitHub-Release | Android-Bilddownload und Dateiverwaltung als ergänzende Referenz. |
| [Samsung-TV-Remote-for-Android](https://github.com/theTscheZ/Samsung-TV-Remote-for-Android) | `main` `62117c3`, im Code 0.16, veröffentlichtes APK 0.10 | Verbindungszustände und Wiederverbindung als Referenz für Android-Netzwerkfehler. |
| [Rhythm-Runner](https://github.com/theTscheZ/Rhythm-Runner) | `main` `b9641ed`, zusätzlicher Testbranch, kein öffentliches GitHub-Release | Struktur der Android-Oberfläche, langlebige Einstellungen und Hintergrundarbeit. |

## Externe Referenzen

| Projekt | Geprüfter Stand und Lizenz | Bewertung |
| --- | --- | --- |
| [Manga Image Translator](https://github.com/zyddnys/manga-image-translator) | `main` `89d7a8e`, Release `beta-0.3` als Modellquelle, GPL-3.0 im Repository | Vollständige lokale CLI und Renderer. CTD, 48px-OCR, M2M100 und LaMa-MPE sind gemeinsam ausführbar. Das Projekt warnt beim Start vor der experimentellen Python-Version. Die empfohlene Rust-Neufassung ist ein eigener, ungeprüfter Kandidat. |
| [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) | `dev` `e170663`, Release 1.5.26, GPL-3.0 | Automatische Schriftgröße und Farben, Qt6-Satz, Headless-Modus, Plugin-Registry. Vorschau, manuelle Editorfunktionen und YSGDetector für SFX sind interessant. Modellzugriff auf Hugging Face war in der Cloud gesperrt. Offizielle GitHub-Release-Dateien von Manga Image Translator lieferten dieselben SHA-256-Werte für CTD, 48px-OCR und LaMa-MPE und ermöglichten den alternativen Vergleich. YSG-Gewichte und die optionale Yuzu-Schrifterkennung wurden nicht vermessen. |
| [Manga OCR](https://github.com/kha-white/manga-ocr) | `master` `c333b5d`, 0.1.16, Apache-2.0 im Repository | Japanisches Spezialmodell für zugeschnittene Texte, auch vertikal. Benötigt Torch, Transformers und Modellgewichte. Gewichte am vorgesehenen Hugging-Face-Endpunkt waren hier nicht abrufbar. |
| [Comic Text Detector](https://github.com/dmMaze/comic-text-detector) | `master` `440b978`, GPL-3.0 | ONNX auf CPU für Textregionen und Masken. In beiden großen Engines auf denselben Seiten gemessen. Keine verlässliche eigenständige SFX-Klassifizierung. |
| [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) | `main` `5cf9233`, 3.8.0, Apache-2.0 | Mehrsprachige OCR mit separaten Detektoren und Modellen. Kandidat für einen Vergleich an realen Panels, ohne End-to-End-Messung in diesem Lauf. |
| [LaMa](https://github.com/advimman/lama) | `main` `786f593`, Apache-2.0 | Basis für KI-Inpainting. Die MPE-Variante aus den Manga-Engines wurde auf CPU ausgeführt. Modellgewichte sind separat zu lizenzieren. |
| [Mihon](https://github.com/mihonapp/mihon) | `main` `aa491cf`, 0.21.3, Apache-2.0 | Modularer Android-Reader, Downloadverwaltung und Bibliothek. Der eigene Reader bleibt die Grundlage mit höherer Priorität. |
| [Ollama](https://github.com/ollama/ollama) | `main` `ffc796e`, 0.40.21, MIT | Lokale API für Kapitelkontext und Glossar. Installationsgröße, RAM und Geschwindigkeit hängen von Modell und Plattform ab. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | `master` `7de1119`, GitHub „Latest“ 1.1.1, MIT | GGUF und quantisierte lokale Modelle. Interessant für einen Windows-GPU-Test mit demselben Dialogkorpus und ausgewiesenen Kontextgrößen. |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | `main` `7047368`, 2.2, AGPL-3.0 oder kommerziell | Ausgereifte PDF-Bibliothek. Der Prototyp verwendet PDFium für die Rasterung und img2pdf für den verlustfreien Export. |

## Entscheidung für den Prototyp

- **OCR und Regionen:** Tesseract 5.5 mit Apache-2.0-`tessdata_fast` für vier Sprachen. OpenCV-Regionen sind bei klaren Blasen schnell und reduzieren Änderungen außerhalb der Dialoge. Die Modell-OCR aus den Referenzengines ist ein konkret belegter Kandidat für schwierige vertikale Texte.
- **Übersetzung:** Bergamot v0.4.4 mit WASM, EN→DE direkt und JA/KO/ZH über EN. Die vier Mozilla-Gewichte werden aus den versionierten `@langle/mt-*`-Paketen installiert und sind laut beigefügten Modellhinweisen MPL-2.0. Der Prototyp lädt nur das deutsche Zielmodell und höchstens ein CJK-Modell gleichzeitig. Die Runner-Version und Modellpakete sind gepinnt. Bergamot selbst wird unter MPL-2.0 veröffentlicht.
- **Bildbearbeitung:** Helle, gleichmäßige Hintergründe werden mit der lokalen Hintergrundfarbe rekonstruiert. Für kleine Masken auf ungleichmäßigen Flächen kommt OpenCV Telea zum Einsatz. OpenCV steht unter Apache-2.0. Der Prototyp behält LaMa als späteren Kandidaten für schwierige Hintergründe.
- **Satz:** Comic Neue (SIL OFL 1.1) mit Regular, Bold, Italic und BoldItalic. Die Schrift deckt deutsche Sonderzeichen ab. Der Satz verwendet die Binnengrenze der erkannten Region und versucht balancierte Zeilen. Tintenfarbe und Strichstärke werden lokal geschätzt.
- **PDF:** pypdfium2/PDFium für Import und img2pdf für PNG-Einbettung. Kein PDF-Optimierungsdienst oder kostenpflichtiger Renderer erforderlich.
- **Kapitelkontext:** Lokale Instruct-Modelle sind für spätere Dialogkonsistenz interessant. Bergamot und M2M100 sind im Vergleich satzbasierte Maschinenübersetzung. Aussagen zu deutscher Qualität, Kontextfenster, Tokenrate oder VRAM von Instruct-Modellen erfordern einen eigenen Benchmark.

Setup lädt Software und Gewichte aus den verlinkten Ursprüngen. Upstream-Quellcode aus den Manga-Engines und Modellgewichte werden nicht mit diesem Checkout verteilt. Bei einer späteren Distribution die Lizenz jedes eingebundenen Komponentenstands separat prüfen.

## Benchmark

Cloud-Linux x86_64 mit 2 CPU-Kernen Rechenbudget und 8 GiB Container-RAM. Keine GPU sichtbar. Vier selbst gezeichnete Seiten mit 840 × 1080 Pixeln, ovaler Dialogregion, getöntem Erzählerkasten, einem freien und einem umrandeten Soundeffekt pro Seite. Die japanische Dialogblase enthält vertikalen Satz. Alle drei Varianten erhielten dieselben PNG-Quellseiten. Alle Zeitmessungen erfolgten mit bereits installierten Gewichten. Die Messintervalle sind unter der Tabelle angegeben.

Die vier Seiten liefern acht Dialoge und acht SFX-Regionen. `scripts/verify_demo.py` prüft Pixel außerhalb der freigegebenen Dialogzonen und in den SFX-Rechtecken sowie Maß und Inhalt jedes PDF-Bildes. Sprachliche Qualität und OCR-Fehler wurden zusätzlich anhand des erkannten Texts und der deutschen Ausgabe geprüft. Die Stichprobe erlaubt keine Aussagen über beliebige gedruckte oder gescannte Manga.

| Variante | Laufzeit auf den vier Seiten | Veränderte SFX-Zonen | Pixeländerungen außerhalb der Dialogrechtecke |
| --- | ---: | ---: | ---: |
| Universal Manga Translator · Tesseract, Bergamot, OpenCV, PNG/PDF | **12,9 s** Median, drei Läufe zwischen 12,4 und 14,1 s | **0 von 8** | **0** |
| BallonsTranslator · CTD, 48px-OCR, lokaler Bergamot-Testadapter, LaMa-MPE, PNG | 53,4 s, ein Lauf | 7 von 8 | 148.267 |
| Manga Image Translator · CTD, 48px-OCR, M2M100 418M, LaMa-MPE, PNG | Drei PNGs nach 180 s Zeitlimit, chinesische Seite separat in 53,0 s | 6 von 8 | 64.638 |

BallonsTranslator wurde mit seinem Headless-Modus, explizitem Ziel German und einem lokalen Testadapter über die Plugin-Registry ausgeführt. Der Adapter übergab die per Schriftzeichen zugeordnete OCR-Ausgabe an denselben Bergamot-Prozess wie der Prototyp. Sein reguläres M2M100-1.2B-Modell war in der Cloud nicht verfügbar. Manga Image Translator lief im lokalen Python-Modus mit `ctd` bei 1024 px, `48px`, `m2m100` mit Ziel `DEU`, `lama_mpe` bei 1024 px und horizontalem Satz. Die Messung des Prototyps verwendet das CLI-interne Intervall nach Prüfung der Eingaben, die Referenzmessungen enthalten zusätzlich Interpreter- und Programmstart. Die MIT-Messung umfasst einen Abbruch und einen separaten Neustart für die letzte Seite.

Der Prototyp ersetzte acht Dialogblöcke. Drei umrandete SFX erkannte er als Soundeffekte. Ein koreanischer SFX blieb wegen unsicherer OCR stehen, die vier freistehenden SFX wurden von der Auswahl ausgeschlossen. Die Pixelprüfung schloss die Blasenränder aus dem bearbeitbaren Bereich aus. Alle vier PDF-Seiten enthielten genau ein RGB-Bild, das pixelgleich zum erzeugten PNG war. Ein echtes Original-PDF wurde wieder eingelesen und vollständig übersetzt. Ein CBZ-Test bestätigte numerische Sortierung (`2.png` vor `10.png`). Leere Eingaben und bestehende Ausgabeverzeichnisse wurden mit Fehler beendet.

Im mittleren Lauf entfielen rund 10,0 s auf OCR, 2,6 s auf Modellstart und Übersetzung, 0,10 s auf Entfernen und Satz, 0,09 s auf PNG-Export und 0,03 s auf PDF-Export. Die CPU-Prozessgruppe belegte in den drei Läufen maximal rund 1,0 GiB beobachtetes RSS. Messwerte für VRAM und größere Originalseiten stehen aus.

### Stichproben zur Textqualität

- **Englisch:** Der Prototyp las „The storm is getting closer.“ vollständig und erzeugte „Der Sturm rückt näher.“ CTD zerlegte dieselbe Blase in den beiden Referenzläufen in zwei Blöcke. Manga Image Translator erzeugte „Die Sturm ist“ und „Genießen sich näher“, BallonsTranslator „Der Sturm ist“ und „näher kommen“.
- **Japanischer Vertikalsatz:** Der Prototyp las `嵐` als `内`. 48px-OCR las `嵐が近づいている。` in beiden Referenzläufen korrekt. M2M100 erzeugte „Der Sturm nimmt nahe.“ Bergamot mit der 48px-OCR-Ausgabe erzeugte „Der Sturm nähert sich.“
- **Koreanisch und Chinesisch:** Der Prototyp erkannte beide Ausgangssprachen und ersetzte sämtliche vier Dialoge. In „Der Sturm kommt.“ und „Wir warten bis zum Morgen.“ ging jeweils ein Detail verloren. Das reicht als Funktionsnachweis und zeigt den Bedarf an stärkerer Kontextübersetzung.

Für den Prototyp bleibt die leichte, konservative Pipeline die Basis. Der stärkste Kandidat für einen nächsten OCR-Vergleich ist 48px-OCR auf zugeschnittenen sicheren Regionen, zusammen mit Manga OCR oder PaddleOCR für vertikale und komplexe Seiten. Vor einer Übernahme stehen Modelllizenz, Windows-Installation, größere Testseiten und eine eindeutige SFX-Rückfallstrategie an. Die gezeigten Messungen belegen die gewählten Konfigurationen und erlauben keine allgemeine Rangfolge der Projekte.

## Meilenstein 2 · Kapitelprüfung

Ein selbst erstelltes englisches Testkapitel mit drei Seiten wurde zweimal mit derselben Glossarvorgabe verarbeitet. „Captain Vale“ erschien durchgängig als „Kapitän Vale“. Die Standardeinstellung ersetzte sechs Dialoge und erhielt alle Soundeffekte. Der aktivierte Auftrag ersetzte zusätzlich drei sicher erkannte `BANG!` durch `KNALL!`. Die drei freistehenden `KRAK!` blieben erhalten. Gemessen wurden 2,6 s und 2,2 s pro vollständigem Lauf auf der Cloud-CPU mit bereits installierten Gewichten. Das sind einzelne Läufe auf kleinen, ähnlichen Seiten.

Ein automatisierter Regressionstest beendete den Prozess nach dem ersten geschriebenen Ergebnis. Der Neustart übernahm alle OCR-Daten und die fertige Seite aus der Warteschlange. Weitere Tests prüfen beschädigte Archivseiten, beide Soundeffekt-Einstellungen, Pause und Abbruch, die Kapitelgrenzen von Glossar und Notizen sowie das Format der Ollama-Anfragen. Letztere wurden gegen einen lokalen Testserver ausgeführt. Die Cloud konnte beim Test den veröffentlichten Modellendpunkt nicht erreichen.

## Meilenstein 3 · Modellwahl

Qwen3 ist für den lokalen Kapitelmodus gewählt. Die Modellfamilie deckt Deutsch, Englisch, Japanisch, Koreanisch und Chinesisch ab, bietet einen Modus ohne Denkprozess und wird mit offenen Modellgewichten unter Apache 2.0 veröffentlicht. Der Projekt-README nennt Ollama ab Version 0.9 für die Anbindung. Die App empfiehlt 4B für PCs mit ungefähr 8 GB RAM und 8B ab ungefähr 16 GB RAM. Die Schätzung beruht auf dem physischen RAM und dient als Ausgangspunkt für die Auswahl. Installierte Speichergröße, Hintergrundlast und GPU-Speicher beeinflussen die tatsächliche Laufzeit. 4B und 8B belegen im Ollama-Standardpaket ungefähr 2,5 GB beziehungsweise 5,2 GB Download. [Qwen3-Projekt](https://github.com/QwenLM/Qwen3) · [Ollama-Modellvarianten](https://ollama.com/library/qwen3/tags)

Die Live-Registry war in der Cloud netzseitig gesperrt. Der Installationsfluss, der Downloadfortschritt und die lokale Chat-Anfrage mit deaktiviertem Denkmodus wurden mit Testantworten geprüft. Für die Übersetzungsqualität der konkret installierten Variante ist ein Windows-Lauf mit repräsentativen Kapiteln nötig.

## Desktop-Qualitätsrunde · Texterkennung

Eine selbst erstellte Seite mit drei Dialogregionen prüft eine kleine weiße Blase, eine graue Beschriftung sowie zwei zusammengehörende offene Dialogzeilen auf einheitlichem hellem Grund. Die bisherige Suche las einen Dialog. Die erweiterte Geometrie las zwei. Der optionale lokale Comic-Textdetektor ergänzte den offenen Dialogblock, sodass alle drei gesetzt werden konnten. Der Effekt im dunklen Bildbereich blieb stehen. Das optionale Modell stammt aus dem öffentlich angebotenen ONNX-Release von Manga Image Translator. Der Installer prüft SHA-256 und lädt die Gewichte separat. [Modellquelle](https://github.com/zyddnys/manga-image-translator/releases/tag/beta-0.3)

Der Test prüft gezielt die Wiedererkennung verschiedener Regionen. Daraus folgt keine gemessene Erkennungsquote für gescannte Kapitel. Die bekannten Fehler beim Lesen vertikalen japanischen Textes betreffen eine spätere OCR-Stufe. Der tatsächliche Beitrag eines Qwen-Modells ist anhand derselben erkannten Texte getrennt zu messen.

### Zehn Beelzebub-Testseiten

Auf den bereitgestellten Seiten liefen der Comic-Textdetektor, Tesseract mit Englisch und Bergamot mit Ziel Deutsch. Vor der Korrektur wurden 37 Regionen neu gesetzt, danach 63. Unsichere OCR sank von 20 auf 6 Regionen, Abbrüche wegen Tinte am Rand von 14 auf 2. Die Zahl der Regionen mit Platzmangel stieg von 4 auf 9. Der Anteil korrekt erkannter und übersetzter Dialoge wurde nicht erhoben. Gezeichnete Schrift fehlt weiterhin teilweise, und ein vollständig gelesener Satz auf Seite 8 wurde von Bergamot falsch übersetzt. Für Qwen gab es in diesem Vergleich keinen lokalen Modellserver.

Mit der nachfolgenden Korrektur der Großschreibung und dem engeren Satz wurden 69 Regionen neu gesetzt. Vier davon brauchten den engeren Satz. Platzmangel allein führte zu keinem Abbruch. Die übrigen elf erfassten Regionen scheiterten an unsicherer OCR oder Tinte am Rand. Die zuvor falsche Übersetzung auf Seite 8 lautet jetzt „Muss ich das wirklich durchstehen?“ und wurde in der Originalblase gesetzt. Die Wortausrichtung für Fettschrift wurde mit echter Bergamot-Inferenz geprüft. Die kompakte Übersetzungsanfrage mit Blasennachbarn wurde gegen einen lokalen Ollama-Testserver geprüft.

Für den neuen Transkriptablauf lief die echte Texterkennung erneut auf denselben zehn Seiten. Ein lokaler Testserver simulierte die Modellantworten und verwendete für die Übersetzung vorhandene Bergamot-Ergebnisse. Der Export enthielt 74 Transkripteinträge, deren IDs jeweils der ursprünglichen Blase zugeordnet waren. Die Stichprobe prüft die technische Zuordnung. Die Qualität der Gruppierung und der Übersetzung mit Qwen bleibt offen.

Der offizielle Codex App Server erkannte im Entwicklungsrechner die vorhandene ChatGPT-Sitzung. Sein Katalog führte GPT-6.2 Sol mit Denkstufe Gering. Die Abfrage der Kontingentgrenzen wurde durch die Cloud-Netzwerkbeschränkung mit HTTP 403 blockiert. Ein Testserver prüfte Anmeldung, Ablehnung von Zusatzguthaben und den vollständigen Ablauf vom selbst erstellten Testbild über Transkript und Satz bis zum PDF.

Die sparsame ChatGPT-Option bündelt beide Modellschritte. Eine synthetische Seite mit zwei Blasen durchläuft Transkript und PDF mit genau einer Modellanfrage gegen den Protokolltestserver. Auf den Beelzebub-Originalen wurden die Furuichi-Blase und die Aufforderung auf der Farbseite erkannt. Die miteinander verbundenen Blasen auf Seite 6 ergeben zwei getrennte OCR-Einträge. Das Wort „DOWN“ auf Seite 8 wurde bei einem gezielten Satzversuch vollständig aus der Blase entfernt. Für frei gesetzten Text auf strukturiertem Hintergrund und für die Übersetzungsqualität und Kontingentkosten mit Luna steht ein weiterer Vergleich aus.

Auf den Beelzebub-Seiten 9 und 10 verbessert ein lokaler OCR-Zweitversuch mit entzerrter Schrift die Ausrufe „DON’T SPLIT HIM!!!“ und „ENOUGH!! …THAT’S IMPOSSIBLE!“. „ARE YOU MOCKING YOUR READERS?!“ wurde zuvor erkannt, bei der Bereinigung aber durch ein Randpixel im zusätzlichen Sicherheitsabstand blockiert. Alle drei Ausrufe ließen sich mit manuell eingesetzten deutschen Testtexten in ihre Originalblasen setzen. Freistehende Ausrufe über Zeichnungen bleiben offen.

Auf einer selbst erstellten Seite fanden die geometrischen Masken drei Textblöcke auf Schwarz und Weiß, darunter schwarze Schrift mit weißer Kontur. Ein separater Versuch mit Tesseract als Testleser erkannte die drei englischen Texte. Der Baberu-Download war mit HTTP 403 gesperrt. Auf den zehn vorhandenen Beelzebub-Seiten lieferte die Suche nach isolierter Schrift keine zusätzlichen Blöcke. Der Flächenfilter schloss den hellen Bereich um das Baby auf Seite 9 aus. Das erneute Setzen von vier vorgegebenen deutschen Texten mit gespeicherten Positionen auf den Seiten 8 bis 10 dauerte einschließlich Bildausgabe rund 3,2 Sekunden.
