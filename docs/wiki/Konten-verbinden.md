# Konten verbinden

*Konto hinzufügen* → Quelle wählen. Du findest es unten in der Übersicht.

| Bank oder Dienst | Weg |
|---|---|
| Sparkasse, Volksbank, DKB, ING, comdirect, Consorsbank und rund 2.000 weitere | [FinTS](#banken-über-fints) |
| N26, Revolut, Commerzbank, Santander, bunq, Wise, PayPal, Bank Norwegian | [Enable Banking](#banken-über-enable-banking) |
| Trade Republic | [direkt](#trade-republic) |
| Binance | [Lese-Schlüssel](#binance) |
| Splitwise | [Stand eintragen oder API-Schlüssel](#splitwise) |
| Alles andere | [CSV-Import](#csv-import) oder [von Hand](#manuelle-konten) |

Nicht jede Bank ist mit einem echten Konto getestet. Klappt es bei dir, oder klappt es nicht?
[Schreib es gern](https://github.com/gurkengraeber/BankPocket/issues/new/choose).

## Banken über FinTS

FinTS ist die Schnittstelle, die auch andere Banking-Programme nutzen. Der Abruf geht direkt von deinem Server zur Bank.

### FinTS-Produkt-ID

Jede Installation braucht eine eigene Nummer der Deutschen Kreditwirtschaft:

1. Beantrage sie kostenlos auf [fints.org](https://www.fints.org/de/hersteller/produktregistrierung). Die Zusendung dauert in der
   Regel 10 bis 15 Werktage.
2. Trag sie in der `.env` als `BANKPOCKET_FINTS_PRODUCT_ID` ein.
3. Starte BankPocket neu.

### Bank verbinden

1. Suche deine Bank nach Name, Ort, BLZ oder IBAN.
2. Gib die Zugangsdaten deines Online-Bankings ein.
3. Bestätige die Anfrage in deiner Banking-App, zum Beispiel S-pushTAN, SecureGo plus, SecurePlus oder ING-App.

**Consorsbank:** Als Login dient die Kontonummer mit `001` am Ende.

**ING und Consorsbank** geben nur die letzten 90 Tage heraus. Älteres kommt per [CSV-Import](#csv-import).

> [!WARNING]
> Lehnt die Bank deine PIN ab, probiere nicht mehrmals. Nach drei Fehlversuchen sperren Banken den Zugang. BankPocket stoppt
> deshalb alle automatischen Versuche, bis du die Zugangsdaten korrigiert hast.

## Banken über Enable Banking

Diese Banken laufen über den Dienst [Enable Banking](https://enablebanking.com). Umsätze und Salden gehen also durch einen
Zwischendienst. Der kostenlose Zugang gilt nur für deine eigenen Konten. BankPocket führt dich Schritt für Schritt durch:

1. Registriere auf enablebanking.com kostenlos eine App für „Production“. Dein Browser lädt dabei eine Datei herunter, die auf
   `.pem` endet. Das ist dein Schlüssel.
2. Trag dort als Redirect-URL die Adresse ein, die BankPocket dir anzeigt.
3. Schalte dein Konto dort über „Activate by linking accounts“ frei.
4. Trag in BankPocket die Application-ID ein und wähle die `.pem`-Datei aus.
5. Gib den Zugriff bei deiner Bank frei. Danach landest du wieder in BankPocket.

**Weitere Bank:** Verknüpfe sie erst bei Enable Banking über „Link accounts“, dann gibst du sie in BankPocket frei.
Application-ID und Schlüssel gelten für alle Banken.

Die Freigabe erneuerst du etwa alle 90 bis 180 Tage.

**Ohne HTTPS** läuft die Rückkehr zu BankPocket über eine kleine Weiterleitungsseite auf GitHub. Möchtest du das nicht, trag als
Redirect-URL `https://localhost/api/enablebanking/callback` ein. Nach der Freigabe erscheint dann eine Fehlerseite. Kopiere ihre
Adresse und füge sie in BankPocket ein.

**PayPal:** Zieht PayPal einen Einkauf von deinem Bankkonto ein, verbindet BankPocket beide Buchungen, damit er nur einmal zählt.
Beträge in fremder Währung rechnet es nicht um.

## Trade Republic

1. Gib deine Handynummer mit Ländervorwahl (`+49 …`) und deine PIN ein.
2. Hast du die Zwei-Faktor-Anmeldung per Authenticator eingerichtet, gib erst den Code ein.
3. Bestätige die Anmeldung in der Trade-Republic-App. Sei zügig, nach rund zwei Minuten läuft sie ab.

Die Schnittstelle ist inoffiziell und kann ausfallen, wenn Trade Republic etwas ändert. Läuft deine Anmeldung ab, bekommst du
einen Hinweis und meldest dich mit einem Tipp neu an.

Ist Trade Republic verbunden, holt BankPocket darüber auch Kursverläufe für Wertpapiere aus deinen anderen Depots.

## Binance

Lege bei Binance unter *Profil → API-Verwaltung* einen Schlüssel an, der **nur lesen** darf. Füge Key und Secret in BankPocket ein.
Du siehst dein Guthaben in Euro und seinen Verlauf, aber keine einzelnen Umsätze.

## Splitwise

- **Ohne Splitwise Pro:** Leg Splitwise als Konto an und tippe den Stand über *Stand eintragen* ein.
- **Mit Splitwise Pro:** Registriere auf `secure.splitwise.com/apps` eine App und füge den „API key“ ein.

Mit Splitwise Pro zählt auch bei geteilten Ausgaben nur dein Anteil.

## CSV-Import

Für Banken ohne Anbindung und für ältere Buchungen: *Konto hinzufügen → Kontoauszug importieren*.

- BankPocket erkennt die Spalten selbst, unter anderem bei ING, Consorsbank, N26, Revolut, Wise, bunq, Commerzbank, PayPal und Bank
  Norwegian.
- Ältere Buchungen importierst du **in dasselbe Konto**. Was schon da ist, wird nicht doppelt angelegt. Ist BankPocket sich nicht
  sicher, fragt es unter „Schon vorhanden?“ nach.
- Steht im Auszug kein Kontostand, trag ihn über *Stand eintragen* nach. Erst dann zählt das Konto zum Vermögen.
- Revolut: Exportiere nur ein Konto je Datei.
- Andere Währungen als Euro stehen in ihrer Währung da und zählen in keiner Summe mit. Umgerechnet wird nicht.
- Eine Depotübersicht, etwa von der Consorsbank, wird zum Depot mit allen Positionen. Es behält seine Währung.

## Manuelle Konten

Für Bargeld, Kautionen, Schulden oder Wallets: *Konto hinzufügen → Manuelles Konto*. Du trägst Buchungen einzeln ein oder hältst
den aktuellen Stand über *Stand eintragen* fest.

## Konten verwalten

Über den Stift auf der Kontoseite:

- **Umbenennen** oder in eine andere Gruppe legen
- **Ausblenden:** Das Konto zählt nicht mehr zur Summe, Buchungen und Abrufe bleiben. Zurück geht es unten in der Übersicht.
- **In ein anderes Konto übernehmen:** praktisch, wenn ein altes CSV-Konto neben dem neuen Bankkonto steht. Beide
  brauchen dieselbe Währung. Ist nicht klar, ob eine Buchung in beiden dieselbe ist, fragt BankPocket unter *Unklare Buchungen* nach.
- **Löschen:** Nimmt alle Buchungen mit und damit auch die Verträge daran. Meist ist Ausblenden besser.

Die Reihenfolge änderst du unter *Einstellungen → Konten sortieren*.
