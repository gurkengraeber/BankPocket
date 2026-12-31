# Installation

## Was du brauchst

- Einen Rechner, der durchläuft: Heimserver, Raspberry Pi oder NAS mit Docker. Am einfachsten ist Linux mit Docker und
  Docker Compose.
- Ohne Docker: Python ab 3.11 und Node.js ab 20.
- Für die meisten deutschen Banken eine [FinTS-Produkt-ID](Konten-verbinden#fints-produkt-id). Sie ist kostenlos, die
  Zusendung dauert aber meist 10 bis 15 Werktage. **Beantrage sie am besten gleich.** Alles andere funktioniert schon vorher.

## Erst ausprobieren

Mit erfundenen Demo-Daten, ohne Bankzugang und ohne Docker:

```bash
git clone https://github.com/gurkengraeber/BankPocket.git bankpocket && cd bankpocket
python3 -m venv .venv && .venv/bin/pip install -r bankpocket/requirements.txt
cd frontend && npm ci && npm run build && cd ..
BANKPOCKET_DATA_DIR=demo-daten .venv/bin/python -m bankpocket.demo
BANKPOCKET_DATA_DIR=demo-daten BANKPOCKET_AUTH=aus BANKPOCKET_SCHEDULER=aus \
  .venv/bin/uvicorn bankpocket.main:app --port 8000
```

Dann `http://localhost:8000` öffnen. `BANKPOCKET_AUTH=aus` schaltet die Anmeldung ab. Nimm das nur für die Demo.

## Mit Docker

```bash
git clone https://github.com/gurkengraeber/BankPocket.git bankpocket && cd bankpocket
bash scripts/check_server.sh      # prüft, ob der Server alles hat
cp docs/env.example .env          # Produkt-ID eintragen, wenn du sie schon hast
docker compose up -d --build
```

Weiter geht es mit dem [Einrichten im Browser](#im-browser-einrichten).

## Ohne Docker

```bash
git clone https://github.com/gurkengraeber/BankPocket.git bankpocket && cd bankpocket
python3 -m venv .venv && .venv/bin/pip install -r bankpocket/requirements.txt
cd frontend && npm ci && npm run build && cd ..
cp docs/env.example .env
set -a; . ./.env; set +a
umask 077                         # Datenbank und Protokoll nur für dich lesbar
BANKPOCKET_DATA_DIR=$PWD/data BANKPOCKET_FRONTEND_DIR=$PWD/frontend/dist \
  .venv/bin/uvicorn bankpocket.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers
```

- Lass es bei genau einem Worker. Abrufe und Zeitplan laufen im selben Prozess.
- Für den Dauerbetrieb legst du die letzten vier Zeilen in ein Startskript `start.sh` im Projektordner und richtest es als systemd-Dienst ein. Oder du
  startest es mit `setsid nohup ./start.sh >> bankpocket.log 2>&1 &`.

## Im Browser einrichten

1. Öffne im Heimnetz `http://<IP-deines-Servers>:8000`.
2. Gib den Einrichtungscode ein. Er steht auf dem Server in `data/einrichtungscode.txt`, mit Docker zeigt ihn auch
   `docker compose logs bankpocket | grep Einrichtungscode`. So kann niemand anderes im Netz die Einrichtung übernehmen.
3. Lege Name, Bild und Passwort fest und wähle, ob Logos automatisch kommen oder
   [hoher Datenschutz](Sicherheit-und-Datenschutz#hoher-datenschutz) gilt.
4. Bewahre den Wiederherstellungscode außerhalb des Servers auf. Du brauchst ihn, wenn du das Passwort vergisst.

> [!IMPORTANT]
> Richte im Router keine Portfreigabe ein. BankPocket gehört nicht ins offene Internet. Von unterwegs geht es
> [über Tailscale](HTTPS-und-Zugriff-von-unterwegs).

Danach geht es weiter mit den [ersten Schritten](Erste-Schritte).

## Einstellungen in der .env

| Eintrag | Wofür |
|---|---|
| `BANKPOCKET_FINTS_PRODUCT_ID` | Pflicht für Banken über FinTS |
| `BANKPOCKET_ABRUFZEITEN` | Uhrzeiten der automatischen Abrufe, voreingestellt vier am Tag |
| `TZ` | Zeitzone |
| `BANKPOCKET_PORT` | Port im Heimnetz, voreingestellt 8000 |
| `BANKPOCKET_BACKUP_PASSWORT`, `BANKPOCKET_BACKUP_ZIEL` | [verschlüsselte Sicherung außer Haus](Datensicherung#kopie-außer-haus) |
| `BANKPOCKET_DB_KEY_FILE` | [Datenbank verschlüsseln](Datensicherung#datenbank-verschlüsseln) |
| `BANKPOCKET_EINRICHTUNGSCODE=aus` | Einrichtung ohne Code. Dann kann jedes Gerät im Netz sie übernehmen |

Alle Einträge mit Erklärung stehen in
[docs/env.example](https://github.com/gurkengraeber/BankPocket/blob/main/docs/env.example). Nach einer Änderung startest du
BankPocket neu, mit Docker über `docker compose up -d`.

## Aktualisieren

**Mit Docker:**

```bash
docker compose exec -u bankpocket bankpocket python -m bankpocket.backup vor-update   # vorher sichern
git pull && docker compose up -d --build
```

Nutzt du Tailscale oder Caddy, gib das Profil mit, zum Beispiel `docker compose --profile tailscale up -d --build`.

**Ohne Docker:**

```bash
git pull
.venv/bin/pip install -r bankpocket/requirements.txt
cd frontend && npm ci && npm run build && cd ..
```

Danach BankPocket neu starten, aber nicht während eines Abrufs. Die Datenbank passt BankPocket beim Start selbst an.

### Automatisch aktualisieren

Das geht ohne Docker und ohne Node auf dem Server. Der Zweig `release` enthält den fertigen Stand, sobald alle Tests
bestanden sind. Im Projektordner:

```bash
git fetch origin release && git checkout -f -B release FETCH_HEAD
```

Dann mit `crontab -e` eintragen:

```
*/5 * * * * /bin/bash ~/bankpocket/scripts/auto_deploy.sh
```

Das Skript braucht ein Startskript `start.sh` im Projektordner. Vor jedem Update mit Neustart sichert es die Daten. Startet der
neue Stand nicht, kommt der vorige zurück. Ausschalten kannst du es mit einer Datei `.autodeploy_aus`, das Protokoll steht in
`auto_deploy.log`.

Bedenke: So laufen neue Stände auf deinem Server, bevor du sie dir angesehen hast. Willst du das nicht, aktualisiere von Hand.
