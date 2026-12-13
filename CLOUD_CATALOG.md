# Privater Manga-Katalog: Supabase + Backblaze B2

Die lokale Warteschlange funktioniert weiterhin offline. Kein laufender Heimserver, keine öffentlichen Links und kein rückwirkender Upload deiner Bibliothek.

## Einmalige Einrichtung

1. **Supabase:** Ein kostenloses Projekt erstellen. Im SQL Editor die Migration [Privater Katalog](supabase/migrations/20261212004200_private_manga_catalog.sql) genau einmal anwenden. Sie erstellt den Kapitelkatalog und den separaten Lesestand. Nur eingeloggte Nutzer können ihre eigenen Zeilen lesen oder ändern; anonyme Zugriffe sind gesperrt. Unter **Authentication → Users** einen eigenen App-Benutzer mit E-Mail und Passwort anlegen bzw. bestätigen. Dieser App-Login ist nicht der Login für das Supabase-Dashboard. Öffentliche Registrierungen für das private Projekt deaktivieren.
2. **Backblaze B2:** Einen dedizierten **privaten** Bucket erstellen. Einen neuen **Read and Write**-Anwendungsschlüssel ausschließlich für diesen Bucket erstellen. Optional auf das Präfix `manga/` beschränken. Der Schlüssel muss den ausgewählten Bucket und seine Dateien auflisten und PDF-Dateien schreiben können; kein Master Key. Den Bucket-Namen und die Schlüssel-ID lokal notieren. Keine öffentlichen Downloadlinks erzeugen.
3. In der Windows-App **Einstellungen → Online-Katalog → Cloud einrichten …** öffnen. Projekt-URL, Supabase Publishable Key, E-Mail und Passwort des App-Benutzers, B2-Bucket, B2 keyID und B2 Application Key eintragen. Der Speichern-Button prüft die Verbindung, lädt aber keine Kapitel hoch. Windows verschlüsselt Passwort und Anwendungsschlüssel für das aktuelle Windows-Benutzerkonto. **Keinen** Supabase Secret-/Service-Role-Key verwenden. Keine Geheimnisse in Git, in die Befehlszeile oder in den Chat kopieren.

## Upload in der Windows-App

In der **Bibliothek** beliebig viele fertige PDFs markieren und **Online hochladen** wählen. Bestehende Dateien werden vor dem Upload bei Supabase und B2 geprüft und identische PDFs nicht erneut übertragen. Die Spalte **Online** zeigt den zuletzt geprüften Stand; **Nicht geprüft** bedeutet nicht, dass die PDF online fehlt. Alte Testkopien werden nicht als aktuelles Kapitel veröffentlicht.

Optional **Einstellungen → Fertige PDFs automatisch hochladen** aktivieren. Voreinstellung: aus. Das betrifft nur neu fertiggestellte PDF-Exporte, nicht die vorhandene Bibliothek. Ein Cloud-Fehler lässt die lokale PDF fertig und erscheint separat in der Bibliothek. Der manuelle Upload kann ihn später erneut versuchen.

Beim PDF-Export speichert die App direkt die kleinere, verlustfrei optimierte Datei, sofern sie kleiner ist. Es gibt keinen zusätzlichen Schritt. Ältere lokale PDFs werden nicht nachträglich überschrieben; falls nötig verwendet der Uploader dafür eine temporäre Kopie.

## Optionale Kommandozeile

Im PowerShell-Fenster nur die nicht geheimen Zugangsdaten setzen. Die beiden Geheimnisse fragt das Programm anschließend verdeckt im Terminal ab.

```powershell
$env:MANGA_SUPABASE_URL = 'https://DEIN-PROJEKT.supabase.co'
$env:MANGA_SUPABASE_PUBLISHABLE_KEY = 'sb_publishable_...'
$env:MANGA_SUPABASE_EMAIL = 'deine-app-email@example.org'
$env:MANGA_B2_BUCKET = 'dein-privater-bucket'
$env:MANGA_B2_KEY_ID = 'deine-schluessel-id'
.\manga-cloud.cmd check
```

Der Check authentifiziert sich bei beiden Anbietern und prüft Katalog und privaten Bucket. Er lädt keine Dateien hoch.

## Ein Kapitel hochladen

```powershell
.\manga.cmd queue list
.\manga-cloud.cmd publish --job 42
```

Die Nummer ist die lokale Auftrags-ID, nicht die Kapitelnummer. Der Uploader verlangt einen fertig exportierten Auftrag mit passendem Bericht. Er testet eine temporäre, verlustfrei optimierte PDF: keine geänderte Auflösung oder JPEG-Neukodierung. Hochgeladen wird sie nur, wenn sie kleiner ist. Danach prüft B2 Dateiname, Länge und Prüfsumme, erst dann wird der Katalogeintrag aktualisiert. Der Katalog speichert Titel, Quell-IDs, Dateigröße, Prüfsummen und eine private Objektkennung, aber keine lokalen Dateipfade oder Zugangsdaten. Derselbe Export wird nicht erneut hochgeladen, solange das bestätigte Objekt noch da ist. Frühere PDF-Versionen werden nicht automatisch aus B2 gelöscht; bei einer größeren Bibliothek Speicher und Limits kontrollieren.

Der spätere Android-Reader braucht denselben Katalog-Login, aber **keinen Schreibschlüssel**. Für den privaten B2-Download ist getrennt ein Nur-Lese-Zugang oder ein Dienst nötig, der nach Login kurzlebige Downloadlinks ausstellt. Weder Windows-Uploadschlüssel noch Supabase-Admin-Key gehören in eine APK.
