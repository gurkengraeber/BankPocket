# Mehrere Personen

Jede Person hat ihr eigenes Passwort und ihre eigenen Konten, Verträge und Regeln. Wer möchte, führt zusätzlich eine gemeinsame
Kasse, etwa für ein Gemeinschaftskonto.

> [!NOTE]
> Wer den Server betreibt, kann technisch alles lesen, auch die Bankzugänge der anderen. Ladet euch nur ein, wenn das für alle passt.

## Person einladen

1. *Einstellungen → Personen → Person einladen*.
2. Schick der Person den Link. Er gilt einmal und 24 Stunden lang.
3. Sie wählt ihr Passwort selbst und beginnt mit einer leeren Übersicht.

Sie muss BankPocket erreichen können, also im selben WLAN sein oder [über Tailscale](HTTPS-und-Zugriff-von-unterwegs). Bei Enable
Banking braucht jede Person eine eigene Anwendung.

## Gemeinsame Kasse

Ab der zweiten Person legst du sie unter *Einstellungen → Gemeinsame Kassen* an. Alle Mitglieder sehen und ändern dort dieselben
Konten, Verträge, Budgets und Regeln. Deine eigenen Konten bleiben privat. Oben links wechselst du zwischen den Kassen.

### Konto zuordnen

Öffne die gemeinsame Kasse, tippe auf *Konto hinzufügen* und wähle ein Konto aus deinem Bankzugang. Der Zugang selbst bleibt bei dir,
auch die Freigaben bekommst nur du. Für die bisherigen Buchungen hast du die Wahl:

| Auswahl | Was passiert |
|---|---|
| Mitnehmen | Buchungen, Notizen und Verträge ziehen in die gemeinsame Kasse um |
| Privat behalten | Sie bleiben bei dir, gemeinsam erscheint nur, was die Bank nachliefert |
| Löschen | Sie werden bei dir endgültig gelöscht, gemeinsam erscheint nur, was die Bank nachliefert |

Die Bank liefert meist 90 Tage nach. Mitnehmen geht auch später, über den Stift im Konto.

### Beiträge

Überweist du von deinem eigenen auf das gemeinsame Konto, erkennt BankPocket das an der IBAN. Bei dir ist es eine Ausgabe, in der
gemeinsamen Kasse eine Einnahme, jeweils in der Kategorie „Beitrag“.

### Wieder trennen

*Wieder privat führen* findest du im Konto über den Stift. Du bekommst eine Kopie aller Buchungen, in der gemeinsamen Kasse bleiben
sie stehen. Dasselbe passiert, wenn du die Kasse verlässt oder sie aufgelöst wird.

## Person entfernen

*Person entfernen* löscht die Anmeldung und beendet die Abrufe. Die Daten bleiben auf dem Server in
`data/kassen/<Nummer>.entfernt`, bis du den Ordner löschst.

## Passwort vergessen

- **Mit Wiederherstellungscode:** auf der Anmeldeseite *Passwort vergessen?* antippen. Der Code gilt einmal, danach bekommst du den
  nächsten.
- **Ohne Code:** Wer den Server betreibt, erstellt unter *Einstellungen → Personen* einen neuen Link.
- **Du betreibst den Server selbst:** Setz das Passwort dort neu. Die Daten bleiben erhalten.

```bash
docker compose exec -u bankpocket bankpocket python -m bankpocket.passwort
```

Mit einem Namen dahinter gilt der Befehl für diese Person.
