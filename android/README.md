# Universal Manga Reader

Eigenständige Android-App ab Android 8 (Paket `at.aaron.mangareader`). Bibliothek, Auswahl und PDF-Reader basieren auf dem Android-Branch [OnePieceTube Reader, e2b3b86](https://github.com/theTscheZ/OnePieceTube_to_PDF/tree/e2b3b86). Das Ursprungsprojekt wird nicht geändert.

1. Unter Windows fertige PDFs in den privaten Online-Katalog hochladen.
2. In [Backblaze Application Keys](https://secure.backblaze.com/app_keys.htm) einen **Read Only**-Schlüssel für genau diesen privaten Bucket anlegen. Das Präfix kann auf `manga/` begrenzt werden. Der Windows-Schreibschlüssel wird abgelehnt.
3. In der Android-App die Projekt-URL, den Publishable Key, denselben Supabase-App-Login und die beiden Felder des neuen B2-Schlüssels eingeben. Die Zugangsdaten bleiben mit Android Keystore verschlüsselt auf dem Gerät. Sie gehören nicht in Git und nicht in die APK.
4. Eine Serie öffnen und auf ein Kapitel tippen, um es herunterzuladen und zu lesen. Lange drücken und ziehen, um mehrere Kapitel zu laden. Lokale PDFs lassen sich löschen, ohne Cloud-Dateien zu verändern. Der Reader merkt sich lokal die letzte Seite. Aktuelle Kapitel erscheinen nach Tippen auf **Aktualisieren**. Kein laufender Windows-PC ist nötig.

Der Reader verwendet PDFs aus B2. Er lädt keine Manga aus anderen Quellen, übersetzt nicht auf Android und synchronisiert in dieser Version den Lesestand nicht zwischen Geräten. Die App lädt oder veröffentlicht keine Kapitel in die Cloud.

## Build und Signatur

Mit Android SDK 35 und Java 17+:

```sh
./gradlew testDebugUnitTest lintDebug assembleRelease
```

Der Release-Build ist zunächst unsigniert. Das für diese App eingerichtete private PKCS#12-Schlüsselpaar separat und privat aufbewahren. Release-APK mit `zipalign` ausrichten und mit `apksigner` und dem bestehenden Alias `manga-reader` signieren. `apksigner verify --print-certs` muss bei Updates denselben Zertifikatsfingerabdruck ergeben. `versionCode` für Updates erhöhen.

Zertifikat (SHA-256): `c46c95b5b04adbcb3a8cf9306cdf6d704ebfecd6612cddc15eea6a5da04ad57a`
