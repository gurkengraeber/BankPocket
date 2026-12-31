# Hilfe bei Problemen

## Bankabruf

| Was du siehst | Was du tun kannst |
|---|---|
| „Keine FinTS-Produkt-ID eingetragen“ | [Produkt-ID](Konten-verbinden#fints-produkt-id) in die `.env` eintragen und BankPocket neu starten |
| „PIN ungültig“, Meldung 9942 | **Nicht mehrfach probieren**, sonst sperrt die Bank den Zugang. Erst auf der Website der Bank anmelden, dann die Zugangsdaten in BankPocket neu eintragen. Consorsbank: Login ist die Kontonummer mit `001` am Ende |
| „Abruf unvollständig“ | Die Bank hat nur einen Teil geliefert. Der nächste Abruf versucht es wieder. Bleibt es dabei, melde es |
| „nur wenige Male am Tag“ | Die Bank begrenzt Abrufe über Enable Banking. Du musst nichts tun, der nächste Abruf versucht es wieder |
| Eine andere „Meldung der Bank“ | Nummer und Text kommen direkt von der Bank. Suche danach, oft hilft ein Forum zu Banking-Programmen |
| Nur 90 Tage Buchungen | Mehr geben viele Banken nicht heraus. Älteres per [CSV-Import](Konten-verbinden#csv-import) in dasselbe Konto laden |
| Trade Republic: „Fehler 401“ oder Zeitüberschreitung | Erst den Authenticator-Code eingeben, dann zügig in der App bestätigen. Nach mehreren Fehlversuchen sperrt Trade Republic für einige Zeit |
| Enable Banking: Fehlerseite unter `https://localhost/…` | Gewollt, wenn du diese Redirect-URL nutzt. Adresse kopieren und in BankPocket einfügen. Steht darin `error=…`, ist das Konto bei Enable Banking noch nicht verknüpft |

## Konten und Verträge

| Was du siehst | Was du tun kannst |
|---|---|
| Altes CSV-Konto neben dem neuen Bankkonto | Altes Konto öffnen → Stift → *In ein anderes Konto übernehmen* |
| „Doppelte Buchungen?“ | Dieselbe Buchung kam zweimal, etwa per CSV und per Abruf, nur anders benannt? Dann *Ja, dieselbe*, sonst *Nein, zwei* |
| Verträge sind nach dem Löschen eines Kontos weg | Sie hängen an den Buchungen. Aus der [Sicherung](Datensicherung#wiederherstellen) zurückholen. Künftig lieber ausblenden |
| „Frei verfügbar“ fehlt | Gehalt unter *Verträge* bestätigen |
| „Frei verfügbar“ stimmt nicht | [Typische Ursachen](Frei-verfügbar-und-Budgets#die-zahl-stimmt-nicht) |

## App und Handy

| Was du siehst | Was du tun kannst |
|---|---|
| Kein Push, keine Installation als App | Beides geht nur [über HTTPS](HTTPS-und-Zugriff-von-unterwegs) |
| Die Tailscale-Adresse wird nicht gefunden | [DNS am Handy prüfen](HTTPS-und-Zugriff-von-unterwegs#die-adresse-wird-nicht-gefunden) |
| Passwort vergessen | [So setzt du es neu](Mehrere-Personen#passwort-vergessen) |

## Ins Protokoll schauen

```bash
docker compose logs bankpocket | tail -50     # mit Docker
tail -50 bankpocket.log                       # ohne Docker
```

PINs, Buchungen und Bankdialoge stehen dort nicht.

## Nichts hat geholfen?

[Melde es auf GitHub](https://github.com/gurkengraeber/BankPocket/issues/new/choose), am besten mit dem Namen der Bank und der „Meldung der
Bank“. Bitte **keine** Zugangsdaten, IBANs oder echten Kontoauszüge anhängen.
