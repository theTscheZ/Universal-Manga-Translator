# Bekannte Einschränkungen

- Tesseract las im vertikalen japanischen Beispiel `嵐が近づいている。` als `内が近づいている。`. Die Folge war „Das Innere nähert sich“ statt „Der Sturm nähert sich“. Die hohe OCR-Konfidenz erkannte diesen Fehler nicht.
- Bergamot übersetzt satzweise. Bei Japanisch, Koreanisch und Chinesisch kostet das englische Zwischenmodell Nuancen. Aus „Warten wir hier bis zum Morgen“ wurde im japanischen Beispiel „Ich werde hier bis zum Morgen warten“. Kapitelkontext und Glossar stehen auf der Roadmap.
- Die Erkennung bevorzugt vollständig umrandete, helle und annähernd konvexe Blasen und Kästen. Dunkle, offene, filigrane oder stark strukturierte Textbereiche, freistehender Dialog und sehr kleine Blasen können ausfallen. Text in einer unerkannten Region erscheint nicht in der Regionsliste.
- Der SFX-Schutz nutzt Form, Lage und bekannte Lautwörter. Stilistisch ungewöhnliche Effekte innerhalb normaler Blasen können fehlklassifiziert werden. Im Test blieb das koreanische `쾅!` wegen unsicherer OCR stehen.
- Die Erkennung verwendet eine bevorzugte Ausgangssprache pro Seite. Seiten mit gemischten Sprachen und Seiten mit sehr wenig Text profitieren von einer expliziten Sprachwahl.
- Comic Neue ersetzt die Ausgangsschrift in wenigen Schnitten. Exakte Schriftidentifikation, Outline-Rekonstruktion, absichtliche Verzerrungen und allgemeine Schriftvergleiche fehlen. Zu große Texte bleiben unverändert, wenn der Satz in der Region scheitert.
- OpenCV Telea eignet sich für kleine Masken in leichten Texturen. Für komplexe Zeichnungen und Raster sind weitere Modelltests nötig.
- Unter Linux verifiziert. Installation und Inferenz unter Windows sowie GPU-Messungen stehen aus.
