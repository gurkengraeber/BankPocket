# BankPocket für Android (Prototyp)

Eine kleine App, die die Oberfläche deines eigenen Servers anzeigt. Beim ersten Start gibst du seine Adresse ein. Push-Nachrichten
gehen auch ohne HTTPS, das ist der Hauptgrund für die App. Worum es geht und was noch kommt:
[Issue 59](https://github.com/gurkengraeber/BankPocket/issues/59).

**Noch ein Prototyp:** nicht veröffentlicht und nur zum Testen signiert. CSV-Dateien und Bilder auswählen oder herunterladen geht
noch nicht. Der Server muss auf einem Stand sein, der die App kennt, sonst zeigt er bei Push „braucht HTTPS“.

## Bauen

Mit Android Studio den Ordner `android/` öffnen, oder mit JDK 17 und Android-SDK:

```bash
./gradlew testDebugUnitTest lintDebug assembleDebug   # app/build/outputs/apk/debug/app-debug.apk
```

`.github/workflows/android.yml` baut bei jedem passenden Pull Request, die APK hängt am Lauf unter „Artifacts“. Der Test im Emulator
(`AblaufTest`) braucht einen Demo-Server ohne Anmeldung auf Port 8000 und Internet für die Push-Nachricht.

## Aufbau

| Datei | Inhalt |
|---|---|
| `MainActivity.kt` | Einrichten, Anzeige der Oberfläche, Befehle von `frontend/src/lib/app.ts` |
| `Adresse.kt`, `Server.kt` | Eingabe verstehen, prüfen, ob dort BankPocket läuft; ohne HTTPS nur im privaten Netz |
| `Push.kt`, `PushDienst.kt` | Anmeldung über UnifiedPush oder die Google-Dienste, Nachrichten anzeigen |

- Der Server verschickt dieselben Web-Push-Nachrichten wie an einen Browser. Ein Firebase-Projekt braucht niemand.
- Nur Seiten der eingetragenen Adresse kommen an die Befehle der App. Alles andere öffnet sich im Browser.
- Auf dem Handy liegen nur Adresse, Anmeldung und Push-Schlüssel, und nichts davon kommt in eine Android-Sicherung.
