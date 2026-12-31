# BankPocket

Selbst gehosteter Finanz-Tracker: Python-Backend (FastAPI, SQLAlchemy, SQLite) und Svelte-Oberfläche. Er liest nur und
löst keine Überweisungen aus. Funktionen: `README.md` und `docs/FUNKTIONEN.md`, Einstellungen: `docs/env.example`.

Code, Kommentare, Commits und Texte in der App sind deutsch. Die App duzt.

## Das Repo ist öffentlich

- Keine privaten Daten in Code, Tests, Bildern, Commits oder PR-Texten: keine echten Namen, IBANs, Beträge, Buchungen,
  Adressen oder Serverpfade. Auch nichts, was echt aussieht, aber nicht als erfunden erkennbar ist.
- Bilder entstehen nur aus den Demo-Daten (`bankpocket/demo.py`).
- `.env`, `data/`, Datenbanken, Schlüssel und CSV-Exporte bleiben draußen (`.gitignore`). Einzige Ausnahme sind
  erfundene CSV-Dateien unter `tests/fixtures/`.

## Befehle

Alles vom Hauptordner aus. Python ab 3.11, Node ab 20.

```bash
python3 -m venv .venv && .venv/bin/pip install -r tests/requirements.txt
.venv/bin/python -m pytest -q                             # alle Tests, etwa eine Minute
.venv/bin/python -m pytest -q tests/test_kassen.py        # nur ein Bereich

(cd frontend && npm ci && npm run check && npm run build) # Typen prüfen und bauen
.venv/bin/python scripts/oberflaeche_pruefen.py           # öffnet jede Seite mit Demo-Daten, braucht chromium-browser
```

Demo-Server starten: README, Abschnitt „Erst ausprobieren“. Für die Arbeit an der Oberfläche dazu `npm run dev` in
`frontend/`, das leitet `/api` an Port 8000 weiter.

Vor jedem PR selbst laufen lassen: die Tests, bei Änderungen an der Oberfläche auch `check`, `build` und
`oberflaeche_pruefen.py`. Neue Seiten dort in `SEITEN` eintragen. `.github/workflows/tests.yml` prüft dasselbe bei jedem PR
und vor jeder Veröffentlichung.

Die Android-App baut und prüft `.github/workflows/android.yml`, auch im Emulator mit echter Push-Nachricht. Mit Android-SDK geht es
in `android/` auch selbst: `./gradlew testDebugUnitTest lintDebug assembleDebug`.

Python-Pakete: Was gebraucht wird, steht in `requirements.txt`, die genauen Versionen in `requirements-versionen.txt`. Nach
jeder Änderung und für Updates `scripts/pakete_aktualisieren.sh` ausführen (braucht `uv`).

## Aufbau

| Ort | Inhalt |
|---|---|
| `bankpocket/api.py` | App, Anmeldeprüfung, Wahl der Kasse, Sicherheits-Header |
| `bankpocket/routes/` | API-Routen je Thema |
| `bankpocket/service.py`, `contracts.py`, `analysen.py` | Import, Einordnung, Vertragserkennung, Auswertungen |
| `bankpocket/abgleich.py` | dieselbe Buchung aus Abruf, CSV-Datei und zweitem Konto erkennen |
| `bankpocket/bereiche.py`, `rueckzahlungen.py`, `ausschluss.py` | Kosten nach Bereich, regelmäßige Rückzahlungen am Vertrag, dauerhaft nicht berücksichtigen |
| `bankpocket/waehrung.py` | Währungen, in Summen zählt nur Euro |
| `bankpocket/datenschutz.py`, `logos.py`, `logo_wahl.py` | Schalter für Abfragen nach außen, Logos holen und selbst wählen |
| `bankpocket/lernen.py` | Lernen aus Korrekturen, ohne KI-Dienst |
| `bankpocket/marken.json` | Marken aus dem OpenStreetMap-Index, erzeugt mit `scripts/marken_aktualisieren.py` |
| `bankpocket/sync.py`, `scheduler.py` | Bankabrufe im Hintergrund und Zeitplan |
| `bankpocket/fetchers/` | eine Datei je Datenquelle, gemeinsame Typen in `base.py` |
| `bankpocket/kassen.py`, `personen.py`, `teilen.py`, `umzug.py` | getrennte Bestände, Personen, gemeinsame Kassen |
| `bankpocket/db.py` | Tabellen und Migration |
| `frontend/src/pages/`, `components/`, `lib/` | Seiten, Bausteine, API-Zugriff und Zustand |
| `android/` | Android-App (Prototyp): Hülle um die Oberfläche des eigenen Servers und Push ohne HTTPS, siehe `android/README.md` |
| `docs/webseite/` | Weiterleitungsseite für Enable Banking (GitHub Pages) |

- **Kasse:** ein getrennter Bestand mit eigener Datenbankdatei. Die erste ist `data/bankpocket.db`, weitere liegen in
  `data/kassen/<Nummer>/`. Wer welche sieht, steht in `data/zentrale.db`. „Bereich“ heißt in der App etwas anderes
  (Lebensbereiche wie Wohnung oder Auto).
- Routen nehmen Kasse und Datenbank aus `routes/deps.py` (`get_ctx`, `get_db`). `app.state.ctx` ist immer die
  erste Kasse, also nichts für Konten oder Buchungen. Das Frontend ruft die API über `lib/api.ts` auf, das die Kopfzeile `X-Kasse` mitschickt.
- Regeln zur Einordnung gelten je Kasse. Wer einen eigenen Thread startet, muss darin `ctx.aktiv()` öffnen.
- Der Bankzugang bleibt in der privaten Kasse der Person, auch wenn ein Konto einer gemeinsamen Kasse zugeordnet ist.
- Es läuft genau ein Worker, weil Abrufe und Zeitplan im selben Prozess arbeiten.

## Stolperfallen

- **Datenbank:** `ensure_schema` ergänzt beim Start nur fehlende Tabellen und Spalten. Umbenennen, Löschen oder ein
  anderer Typ brauchen eine eigene Umstellung. Neue Spalten brauchen einen einfachen Standardwert oder müssen leer sein
  dürfen, sonst scheitern alte Datenbanken.
- **Kennung einer Buchung:** `transaction_hash` nicht ändern, sonst kommt jede vorhandene Buchung noch einmal. Kommt dieselbe
  Buchung aus einer zweiten Quelle, steht deren Hash zusätzlich in `kennungen`. Ob zwei dieselbe sind, entscheidet nur `abgleich.py`:
  sicher verbinden oder fragen (`doppelt_id`), nie still weglassen.
- **Verschlüsselte Datenbank:** Dateien nicht direkt mit `sqlite3` öffnen, sondern mit `db.roh_verbinden`.
- **PIN-Sperre:** Lehnt eine Bank die PIN ab, darf kein automatischer Versuch folgen. Sonst sperrt sie den Zugang.
- **Freigaben:** Hintergrund-Abrufe fordern bei Trade Republic bewusst keine neue Anmeldung an.
- **Protokoll:** Das FinTS-Log enthält Kontodaten und bleibt auf `WARNING`.
- **KI:** Gesendet werden nur Händlername und gekürzter Verwendungszweck, nie IBAN, Beträge oder Überweisungen an
  Privatpersonen. Einzige Ausnahme: „Von der KI erkennen lassen“ schickt auf Knopfdruck genau diese Buchung, auch mit
  privatem Namen. Bei Fragen zu Buchungen gehen nur Frage, Datum und Kategorienamen raus.
- **Währung:** In Summen, Auswertungen und Verträgen zählt nur Euro, umgerechnet wird nicht. Neue Abfragen über Buchungen
  filtern auf `TransactionRow.waehrung == EURO`, Summen über Konten auf `Account.waehrung`.
- **Logos und fremde Kurse** nur holen, wenn `datenschutz.erlaubt(...)` es zulässt. „Hoher Datenschutz“ schaltet beides aus.
- **Neue Verbindungen nach außen** gehören in die Tabelle „Was deinen Server verlässt“ in beiden READMEs. Der Browser
  lädt nur vom eigenen Server (Content-Security-Policy in `api.py`).
- **Öffentliche Routen** stehen in `OEFFENTLICH` in `api.py`. Neue Einträge brauchen einen eigenen Schutz.
  Bei gesperrter App antworten sonst nur die Routen in `TROTZ_SPERRE`.
- **Android-App:** `frontend/src/lib/app.ts` und `befehl()` in `MainActivity.kt` gehören zusammen. Installierte Apps sind oft älter als
  der Server: Befehle nur ergänzen, nie ändern. `inApp` statt der Browser-Prüfung nehmen, wo es um Push oder Installation geht.
- **Tests** sprechen nie mit echten Banken. Für FinTS gibt es `tests/fints_fake.py`, andere Quellen, Datum und KI lassen
  sich über `create_app(...)` ersetzen.

## Veröffentlichen und Server-Update

Jeder Push auf `main` baut den Zweig `release`, sobald die Tests bestehen. Server mit `scripts/auto_deploy.sh`
übernehmen ihn innerhalb weniger Minuten von selbst. Ein Merge ist also eine Auslieferung an echte Finanzdaten: nur mergen, wenn der Betreiber des Repos es
ausdrücklich sagt, und nie direkt auf `main` arbeiten.

Damit das Update nicht bricht:

- Im Zweig `release` müssen alle `bankpocket/requirements*.txt` im Hauptordner liegen. Das
  erledigen `.github/workflows/release.yml` und `scripts/veroeffentlichen.sh`. Beide immer gemeinsam ändern.
- `python -m bankpocket.datenbank abrufe` muss als letzte Zeile eine Zahl ausgeben, sonst wartet das Update endlos.
- Die Startseite muss auf Port 8000 mit 200 antworten, sonst setzt das Skript auf den vorigen Stand zurück.
  `/api/health` muss unter `gestartet` den Inhalt von `VERSION` nennen.
- `python -m bankpocket.backup vor-update` muss mit 0 enden, sonst bleibt der alte Stand in Betrieb.
- Die Datenbank wird beim Zurücksetzen nicht zurückgeholt: Der vorige Stand muss mit neuen Spalten laufen.
- `.env`, `data/`, `.venv` und das Startskript `start.sh` gehören dem Server. `start.sh` liegt nicht im Repo.
- Alte Datenbanken und eine alte `.env` müssen ohne Handarbeit weiterlaufen. Geht das nicht, gehört es deutlich nach
  `docs/AENDERUNGEN.md`.

## Oberfläche

- Wenig Text. Nebensächliche Erklärungen kommen hinter das i (`Info.svelte`).
- Je Seite ein gefüllter Hauptknopf. Karten ohne Rahmen (`karte`), Farbe nur mit Bedeutung.
- Keine Trennpunkte („ · “) zwischen Angaben.
- Verständlich für Leute ohne IT-Kenntnisse. Die App muss auch am Handy ohne HTTPS im Heimnetz funktionieren: Was nur
  über HTTPS geht (Push, Zwischenablage), braucht einen Ausweg.
- Farben aus `frontend/src/app.css` nehmen und hell, dunkel, Handy und PC prüfen.
- Emojis bei Kategorien bleiben, weil Nutzer sie selbst wählen.

## Doku mitziehen

- **Bei jeder Änderung prüfen**, ob beide READMEs, `docs/FUNKTIONEN.md`, `docs/wiki/` und diese Datei noch stimmen, und
  Abweichungen im selben PR beheben. Hierher gehören neue Module, Befehle und Stolperfallen, nicht jede neue Funktion.
- Sichtbare Änderungen in `docs/AENDERUNGEN.md` eintragen, neueste zuerst.
- `README.md` und `docs/README.en.md` immer zusammen ändern.
- `docs/FUNKTIONEN.md` nennt Beschriftungen aus der App wörtlich. Bei Umbenennungen anpassen.
- `docs/wiki/` ist die Quelle des GitHub-Wikis, eine Datei je Seite. `.github/workflows/wiki.yml` überträgt sie nach dem Merge
  und überschreibt dabei, was direkt im Wiki geändert wurde. Neue Seiten in `_Sidebar.md` eintragen.
- Haben sich gezeigte Seiten geändert, die Bilder mit `scripts/bildschirmfotos.py` neu erzeugen.
- Den Hauptordner klein halten: neue Dateien in einen passenden Unterordner legen.
