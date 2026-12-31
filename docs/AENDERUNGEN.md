# Änderungen

Die wichtigsten Änderungen, neueste zuerst.

## 30.12.2026

**Neu**

- *Passwort ändern* meldet jetzt auch deine anderen Push-Geräte ab. Ein altes Handy bekommt danach keine Nachrichten mehr.
- Hinweise dort, wo du sie brauchst: am Knopf „Von der KI erkennen lassen“, was dabei gesendet wird, und beim Verbinden von
  Trade Republic, dass auch nach Kursen anderer Depots gefragt wird.
- Andere Währungen zählen nicht mehr als Euro: Guthaben und Buchungen in Dollar oder Pfund stehen in ihrer eigenen Währung
  da, neben der Summe steht „dazu 100,00 $“. In Summen, Auswertungen und Verträgen zählt nur Euro, umgerechnet wird nicht.
  Vorhandene Buchungen bekommen ihre Währung beim ersten Start. Deine Summen können sich dadurch ändern, und Verträge, die nur in
  einer anderen Währung laufen, gelten als beendet. Das betrifft auch CSV-Dateien und Depotübersichten.
- Hoher Datenschutz: Beim Einrichten wählst du, ob der Server Logos bei Google oder DuckDuckGo holt oder ob du sie selbst
  hinzufügst. Hoher Datenschutz schaltet auch die Frage nach Kursverläufen anderer Depots bei Trade Republic aus. Bestehende
  Installationen behalten ihre Einstellung. Ändern: *Einstellungen → Datenschutz*, dort steht jetzt auch „Logos online holen“.
- Logos selbst wählen: Tippe in einem Vertrag oder einer Buchung auf das Logo. Du kannst suchen, eine Internetadresse
  angeben, ein Bild hochladen oder das Symbol der Kategorie zeigen. Bei einer Buchung gilt die Wahl für alle Buchungen des
  Empfängers. Der Rundfunkbeitrag zeigt nicht mehr von selbst einen nichtssagenden Pfeil.
- *Analysen* zeigt unter „Noch fällig im …“, welche Verträge in diesem Monat noch abgebucht werden und wie viel das zusammen ist.
- Der Vermögensverlauf in *Analysen* lässt sich auf ein einzelnes Konto umstellen.
- Modell, API-Schlüssel und Dienst der KI lassen sich über „Ändern“ anpassen, ohne die KI zu entfernen. Auch bei Mistral
  ist das Modell jetzt frei wählbar.
- Zahlt dir jemand regelmäßig seinen Teil zurück, trägst du das jetzt direkt am Vertrag ein: *Rückzahlung eintragen*, den
  Eingang antippen, „Ja, regelmäßig“. Dort stehen dann Kosten, Rückzahlung und dein Anteil, und überall zählt nur dein Anteil.
  Frühere und künftige Eingänge in etwa dieser Höhe kommen von selbst dazu. Fehlt einer, bekommst du einen Hinweis. Ein bisher
  eingestellter Anteil („Die Hälfte“) entfällt dabei, sonst ginge der Teil der anderen doppelt ab.
- Verträge lassen sich nach Bereich gruppieren, zum Beispiel Miete, Strom und Internet als „Wohnung“: *Verträge → Nach
  Bereich*. Jeder Bereich zeigt seine Kosten im Monat mit deinem Anteil. Zuordnen kannst du auch auf der Vertragsseite, und
  Einnahmen wie eine Untermiete mindern die Kosten.
- „Nicht berücksichtigen“ geht jetzt auch dauerhaft: Zahlt dir dein Mitbewohner jeden Monat seinen Mietanteil, öffnest du
  eine der Buchungen, schaltest „Nicht berücksichtigen“ ein und wählst darunter „Jeden Betrag“ oder nur diesen Betrag.
  Vorhandene und neue Buchungen zählen dann von selbst nicht mit. Die Regeln stehen unter *Kategorien und Regeln*.
- Rund 2.700 weitere Marken und Ketten werden von selbst erkannt. Die Liste stammt aus dem freien Markenverzeichnis von
  OpenStreetMap und liegt der App bei, es wird nichts abgefragt. Deine Regeln und Korrekturen haben Vorrang.
- BankPocket lernt aus deinen Korrekturen, ganz ohne KI-Dienst: Einen Händler, den du schon eingeordnet hast, erkennt es
  auch mit Filialnummer, Ort oder abgekürztem Namen. Das gilt auch für vorhandene Buchungen ohne Kategorie. Für neue
  Händler stehen unter „Unklare Buchungen“ farbige Vorschläge. Was so erkannt wird, geht nicht mehr an die KI. Abschalten:
  *Einstellungen → Kategorien*.
- Die KI ist in den Einstellungen eingeklappt und als optional gekennzeichnet. Zum Einordnen brauchst du sie nicht.
- BankPocket kann sich nach 1, 5, 15 oder 60 Minuten ohne Nutzung sperren. Entsperrt wird mit einer PIN oder dem Passwort.
  Einschalten unter *Einstellungen → Automatisch sperren*, vorher bleibt alles wie bisher.
- Bisherige Buchungen können in eine gemeinsame Kasse mit umziehen, samt Kategorien, Notizen und Verträgen. Beim Zuordnen
  eines Kontos wählst du „Mitnehmen“, bei schon zugeordneten Konten geht es über den Stift im Konto. Holst du ein Konto zurück
  oder wird die Kasse aufgelöst, bekommt deine eigene Kasse eine Kopie aller Buchungen.

**Buchungen aus mehreren Quellen**

- Der Vergleich von Abruf, CSV-Datei und zusammengeführten Konten ist neu. Alle Buchungen eines Tages mit gleichem Betrag
  werden zusammen betrachtet, die Reihenfolge spielt keine Rolle mehr. Verbunden wird nur, was eindeutig zusammengehört, sonst
  fragt BankPocket unter „Unklare Buchungen“ nach. Das gilt jetzt auch beim Zusammenführen und beim Umziehen in eine andere Kasse.
- Der Vergleich mit CSV-Zeilen läuft bei jedem Abruf, nicht nur beim ersten. Eine verbundene Buchung erkennen danach beide wieder,
  der nächste Abruf und ein erneuter Import derselben Datei.
- Gleicher Text in anderer Währung oder mit anderer Mandatsreferenz zählt als eigene Buchung.
- Nach „Nein, zwei“ kommt die nächste Buchung, die es sein könnte.
- Konten mit verschiedenen Währungen lassen sich nicht mehr zusammenführen.
- CSV: Eine Spalte „Betrag (EUR)“ geht vor „Betrag“. Depotübersichten nennen auch Zeilen, in denen Stückzahl und WKN fehlen,
  und ein Depot in Euro lässt sich nicht mehr mit einer Datei in Dollar überschreiben.
- **Beim Update** ändert sich an vorhandenen Buchungen nichts. Fehlt dir eine, importiere den CSV-Auszug dieses Zeitraums noch
  einmal in dasselbe Konto: Was fehlt, kommt dazu oder wird abgefragt.

**Datensicherung – bitte lesen**

- **Zurückspielen:** Neben der Datenbank liegen Dateien mit der Endung `.db-wal` und `.db-shm`. Blieben sie beim Entpacken
  stehen, kam nach dem Start still wieder der neuere Stand zum Vorschein. Neue Sicherungen ersetzen sie von selbst. **Bei
  Sicherungen von vor diesem Update lösch sie vorher**, die Befehle stehen in der README unter „Datensicherung“.
- **Verschlüsselte Datenbank ohne Sicherungspasswort:** Der Schlüssel liegt nicht mehr im Klartext in der Sicherung. Setz
  `BANKPOCKET_BACKUP_PASSWORT` oder bewahre die Schlüsseldatei selbst getrennt auf, sonst lässt sich die Sicherung nach einem
  Plattenausfall nicht öffnen. BankPocket weist einmal darauf hin.
- Mit Sicherungspasswort werden frühere unverschlüsselte Sicherungen nachträglich verschlüsselt.
- „Jetzt sichern“ ersetzt die Sicherung vom selben Tag erst, wenn die neue vollständig geschrieben ist.
- War das Ziel in der Cloud nicht erreichbar, reicht die nächste Sicherung die fehlenden nach.
- Ein falsches Passwort fällt beim Entschlüsseln jetzt immer auf.

**Datenschutz**

- **KI:** Ob eine Buchung nach Händler aussieht, wird strenger geprüft. Vorher konnten einzelne Überweisungen an
  Privatpersonen mitgehen, etwa bei Nachnamen, die wie eine Rechtsform aussehen. Bei Überweisungen an Firmen geht nur
  noch der Name raus. Beträge, Anschriften und dein eigener Name (aus *Einstellungen → Umbuchungen*) fallen aus dem
  Verwendungszweck weg. Dadurch bleiben mehr Händler ohne Vorschlag, die ordnest du selbst ein.
- **Server-Log:** Suchbegriffe und Buchungsdaten in Fehlermeldungen werden nicht mehr mitgeschrieben. Ältere Einträge
  bleiben stehen, bis du das Log löschst (ohne Docker `bankpocket.log`).
- **Logos:** Das Laden bei Google und DuckDuckGo lässt sich unter *Einstellungen → Datenschutz* abschalten.

**Updates**

- Neue Stände werden erst veröffentlicht, wenn alle Tests bestehen.
- `scripts/auto_deploy.sh` sichert vor jedem Update mit Neustart die Daten als `data/backups/vor-update-…`. Klappt das oder die
  Installation neuer Pakete nicht, läuft der alte Stand weiter. Beim Zurücksetzen kommen auch die vorigen Pakete zurück.
- Alle Python-Pakete haben feste Versionen (`bankpocket/requirements-versionen.txt`). So läuft auf jedem Server, was getestet
  wurde. Das gilt auch für `pip install -r bankpocket/requirements.txt` und das Docker-Image.

**Behoben**

- Holt ein Abruf die ganze Historie nach, konnte eine Buchung fehlen, wenn aus einer CSV-Datei schon eine andere mit gleichem
  Datum und Betrag da war. Jetzt bleiben beide stehen, und BankPocket fragt unter „Unklare Buchungen“ nach, ob es dieselbe ist.
- **Enable Banking und Trade Republic:** Zu viele Abrufe oder Anmeldungen galten als gesperrter Zugang, bis du die
  Zugangsdaten neu eingetragen hast. Bei Enable Banking versucht es jetzt der nächste Abruf wieder, bei Trade Republic
  meldest du dich einfach später neu an. Bereits so gesperrte Verbindungen gibt das Update frei.
- **Depotübersicht als CSV:** Fehlt bei einem Wertpapier Stückzahl oder Wert, fragt der Import nach. Bisher fiel es still weg.
- „Alles aktuell“ erscheint nicht mehr, wenn ein Abruf unvollständig war.
- **Splitwise:** Sinkt dein Anteil an einer Ausgabe nachträglich auf 0, zählt sie nicht mehr mit.
- **DKB:** Der Abruf nutzt jetzt den neuen FinTS-Server der Bank (`https://fints.dkb.de/fints`), der bisher hinterlegte
  ist seit November 2024 abgelöst. Bestehende Verbindungen werden beim Update umgestellt, starte danach den Abruf einmal neu.
- Kann eine Bank über FinTS den Kontostand liefern, die Umsätze aber nicht (oder umgekehrt), galt die Verbindung trotzdem
  als aktuell. Jetzt steht dort „Abruf unvollständig“ und was fehlt. BankPocket versucht es beim nächsten Abruf wieder.
- Scheitert der allererste Abruf der Umsätze, holt der nächste Abruf in der App die ganze Historie nach. Bisher blieb es
  bei rund 90 Tagen.
- CSV-Import: Verschiedene Buchungen mit gleichem Datum und Betrag gingen verloren, wenn sie in getrennten Dateien standen.
  Jetzt werden sie übernommen. Ist unklar, ob eine Buchung schon da ist, fragt der Import nach („Schon vorhanden?“).
  Fehlt dir eine Buchung aus einem früheren Import, importiere die Datei noch einmal.
- Ältere Umsätze lassen sich per CSV auch in ein Konto mit Bankanbindung laden. Die README beschrieb das schon, in der
  Auswahl fehlten diese Konten.

## 29.12.2026

**Sicherheit – bitte aktualisieren**

- Die Prüfung der Anmeldung richtet sich nicht mehr nach Angaben, die der Aufrufer selbst bestimmt. Zusammen mit einer
  älteren Version des Pakets Starlette (bis 1.0.0) ließ sie sich im selben Netz umgehen. BankPocket verlangt jetzt
  mindestens Starlette 1.0.1. Ohne Docker nach dem Update einmal `pip install -r bankpocket/requirements.txt` ausführen,
  mit Docker das Image neu bauen.
- Andere Webseiten und Dienste auf demselben Rechner können in BankPocket nichts mehr auslösen.
- Die Bremse bei falschen Passwörtern zählt jetzt auch viele gleichzeitige Versuche.
- Die Rückkehr-Adresse für Enable Banking kann keine anderen Abrufe mehr stören.
- Die Seite `/api/docs` ist weg, weil sie Skripte von einem fremden Server lud. Die Beschreibung der API gibt es weiter
  unter `/api/openapi.json`.
- Werkzeuge zum Bauen der Oberfläche aktualisiert (betraf nur die Entwicklung).

**Neu**

- Mehrere Personen können dieselbe Installation nutzen, jede mit eigenem Passwort und eigenen Konten. Einladen geht unter
  *Einstellungen → Personen*. Wer den Server betreibt, kann technisch weiterhin alles lesen.
- Gemeinsame Kasse: Mehrere Personen führen ein Konto samt Verträgen, Budgets und Regeln zusammen, die eigenen Konten bleiben
  privat. Anlegen geht unter *Einstellungen → Gemeinsame Kassen*, umgeschaltet wird oben links. Überweisungen dorthin erkennt
  BankPocket als „Beitrag“.
- Das Passwort lässt sich in den Einstellungen ändern.
- Ersteinrichtung im Browser mit Name, Bild und Passwort. Der Einrichtungscode dafür steht auf dem Server, abschalten
  lässt er sich mit `BANKPOCKET_EINRICHTUNGSCODE=aus`.
- *Passwort vergessen?* auf der Anmeldeseite: Mit einem Wiederherstellungscode setzt du selbst ein neues Passwort. Wer BankPocket
  schon nutzt, erstellt sich den Code einmal unter *Einstellungen → Wiederherstellungscode*.
- Name und Bild lassen sich oben in den Einstellungen ändern.
- **Nach dem Update musst du dich auf jedem Gerät einmal neu anmelden**, das Passwort bleibt dasselbe.
- Die KI ist frei wählbar: jeder OpenAI-kompatible Dienst, auch ein lokales Modell.
- PayPal lässt sich über Enable Banking abrufen.
- Die Datenbank lässt sich auch mit Docker verschlüsseln (Server mit x86_64). Der Schlüssel liegt im neuen Ordner
  `schluessel/` neben `data/`, der Ablauf steht in der README unter „Datensicherung“.
- Verbinden über Enable Banking: Schritt-für-Schritt-Anleitung für Verknüpfung, Freigabe und die Fehlerseite unter
  `https://localhost`. Die eingefügte Adresse wird sofort erkannt, die Schlüsseldatei lässt sich direkt auswählen.
- Freigaben über Enable Banking gehen auch ohne HTTPS von selbst weiter, wenn dort
  `https://gurkengraeber.github.io/BankPocket/rueckkehr/` als Redirect-URL eingetragen ist. Eine
  bebilderte Anleitung in der App führt durch den Eintrag und prüft ihn.
- Häufige Fragen und das Ergebnis einer Sicherheitsprüfung stehen in der README.

**Unter der Haube**

- Jede Person und jede gemeinsame Kasse hat eine eigene Datenbankdatei, Anmeldungen stehen in `data/zentrale.db`. Bestehende Daten bleiben
  unverändert.

## 27.12.2026

- Verträge bleiben erhalten, wenn sich Preis, Name oder Mandat ändert; neue Abos werden früher erkannt.
- Kategorien werden besser erkannt, sieben neue sind dazugekommen.
- Unklare Buchungen lassen sich einzeln ansehen und ausblenden.
- Binance zeigt den Verlauf des Kontostands.
- Selbst eingetragene Kontostände und Buchungen gelten nicht mehr als neu.
- Consorsbank: Die Freigabe in der App wird bei der Anmeldung erkannt.
