# Datensicherung

BankPocket sichert einmal täglich nach `data/backups/`. Es behält die letzten 14 Tage und je Monat die erste Sicherung, ein Jahr
zurück. Den Stand und *Jetzt sichern* findest du unter *Einstellungen → Sicherung*.

Das hilft nicht, wenn die Festplatte ausfällt. Richte deshalb eine Kopie außer Haus ein.

## Kopie außer Haus

In der `.env`:

```
BANKPOCKET_BACKUP_PASSWORT=ein-langes-passwort
BANKPOCKET_BACKUP_ZIEL=meinecloud:Backup/BankPocket
```

Das Ziel ist ein Ordner, etwa auf einer zweiten Platte, oder ein [rclone](https://rclone.org)-Ziel. rclone kennt pCloud, Nextcloud, S3 und
viele mehr, eingerichtet wird es einmal mit `rclone config`. Hochgeladen wird nur verschlüsselt.

**Mit Docker** fehlt rclone im Image. Setz dort nur das Passwort und kopiere `data/backups/` vom Server aus.

> [!IMPORTANT]
> Das Passwort gehört in deinen Passwortmanager. Liegt es nur auf dem Server, ist die Sicherung nach einem Ausfall wertlos.

## Was gesichert wird

| Datei in `data/` | Inhalt |
|---|---|
| `bankpocket.db` | Konten, Umsätze, Verträge, Einstellungen |
| `zentrale.db` | Personen, Passwörter, gemeinsame Kassen, hochgeladene Logos |
| `kassen/<Nummer>/bankpocket.db` | die Kassen weiterer Personen und die gemeinsamen Kassen |
| `secret.key` | Schlüssel für die gespeicherten PINs. Ohne ihn sind sie nicht lesbar |
| `vapid_private.pem` | Schlüssel für Push-Nachrichten |

Nutzt du Tailscale mit Docker, sichere `tailscale-daten/` selbst dazu.

## Wiederherstellen

1. **Entschlüsseln**, falls die Datei auf `.enc` endet. Das geht auch ganz ohne BankPocket:

   ```bash
   openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 \
     -in bankpocket-2026-10-04.tar.gz.enc -out sicherung.tar.gz
   ```

2. **BankPocket beenden**, mit Docker über `docker compose stop bankpocket`.

3. **Zurückspielen:**

   ```bash
   cp -a data data.vorher                                          # falls doch noch etwas daraus gebraucht wird
   find data \( -name '*.db-wal' -o -name '*.db-shm' \) -delete     # sonst erscheint wieder der neuere Stand
   tar -xzf sicherung.tar.gz -C data/
   ```

4. Ist die Datenbank verschlüsselt, leg `data/db.key` an den Ort aus `BANKPOCKET_DB_KEY_FILE`.

5. **BankPocket starten.** Läuft alles, lösche `data.vorher` und `sicherung.tar.gz`.

## Datenbank verschlüsseln

Empfohlen: Mit SQLCipher ist eine kopierte Datenbank ohne Schlüssel nicht lesbar. Das schützt bei gestohlener Platte oder fremdem Zugriff
auf die Dateien, aber nicht gegen jemanden, der den laufenden Server übernimmt.

**Mit Docker** (x86_64):

```bash
docker compose build
docker compose run --rm bankpocket python -m bankpocket.backup                      # vorher sichern
docker compose stop bankpocket
echo 'BANKPOCKET_DB_KEY_FILE=/schluessel/db.key' >> .env
docker compose run --rm bankpocket python -m bankpocket.datenbank verschluesseln
docker compose up -d
```

**Ohne Docker**, BankPocket vorher beenden:

```bash
.venv/bin/pip install -r bankpocket/requirements-verschluesselung.txt
echo 'BANKPOCKET_DB_KEY_FILE=/home/bankpocket/.bankpocket/db.key' >> .env          # Pfad anpassen, außerhalb von data/
set -a; . ./.env; set +a
export BANKPOCKET_DATA_DIR=$PWD/data
.venv/bin/python -m bankpocket.backup                                              # vorher sichern
.venv/bin/python -m bankpocket.datenbank verschluesseln
```

Läuft BankPocket wieder, entferne die alte lesbare Kopie. Mit Docker:

```bash
docker compose exec -u bankpocket bankpocket python -m bankpocket.datenbank klartext-loeschen
```

> [!WARNING]
> Ohne Schlüssel und ohne Sicherung ist die Datenbank verloren. Mit gesetztem `BANKPOCKET_BACKUP_PASSWORT` liegt der Schlüssel in der
> verschlüsselten Sicherung. Ohne dieses Passwort bewahrst du ihn selbst getrennt auf.
