# Änderungen

Die wichtigsten Änderungen, neueste zuerst.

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

- Die KI ist frei wählbar: jeder OpenAI-kompatible Dienst, auch ein lokales Modell.
- PayPal lässt sich über Enable Banking abrufen.
- Verbinden über Enable Banking: Schritt-für-Schritt-Anleitung für Verknüpfung, Freigabe und die Fehlerseite unter
  `https://localhost`. Die eingefügte Adresse wird sofort erkannt, die Schlüsseldatei lässt sich direkt auswählen.
- Freigaben über Enable Banking gehen auch ohne HTTPS von selbst weiter, wenn dort
  `https://gurkengraeber.github.io/BankPocket/rueckkehr/` als Redirect-URL eingetragen ist.
- Häufige Fragen und das Ergebnis einer Sicherheitsprüfung stehen in der README.

**Unter der Haube**

- Vorbereitung für mehrere Personen und Gemeinschaftskonten: BankPocket kann intern mehrere getrennte Bestände führen,
  jeden mit eigener Datenbankdatei. In der App ist davon noch nichts zu sehen, bestehende Daten bleiben unverändert.

## 27.12.2026

- Verträge bleiben erhalten, wenn sich Preis, Name oder Mandat ändert; neue Abos werden früher erkannt.
- Kategorien werden besser erkannt, sieben neue sind dazugekommen.
- Unklare Buchungen lassen sich einzeln ansehen und ausblenden.
- Binance zeigt den Verlauf des Kontostands.
- Selbst eingetragene Kontostände und Buchungen gelten nicht mehr als neu.
- Consorsbank: Die Freigabe in der App wird bei der Anmeldung erkannt.
