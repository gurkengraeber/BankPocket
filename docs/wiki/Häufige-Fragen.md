# Häufige Fragen

## Kann BankPocket Geld überweisen?

Nein, dafür gibt es keinen Code. Gib trotzdem nie eine TAN oder App-Anfrage frei, die du nicht selbst ausgelöst hast.

## Ist jemand zwischen mir und meiner Bank?

Bei Banken über FinTS, bei Trade Republic und bei Binance nicht. N26, Revolut, Commerzbank, Santander, bunq, Wise, PayPal und Bank Norwegian
laufen über den Dienst Enable Banking. Mehr unter [Sicherheit und Datenschutz](Sicherheit-und-Datenschutz).

## Brauche ich eine KI?

Nein. Händlerliste und Lernen laufen auf deinem Server. Eine KI kannst du [dazunehmen](Buchungen-und-Kategorien#kategorien-mit-ki), auch eine
lokale.

## Was kostet BankPocket?

Nichts. Auch die FinTS-Produkt-ID und der eigene Zugang bei Enable Banking sind kostenlos. Nur eine KI in der Cloud kostet etwas, meist
unter 10 Cent im Monat.

## Wird FinTS abgeschaltet?

Nicht allgemein, der Standard wird weiter gepflegt. Einzelne Banken schränken ihn aber ein. Für einige gibt es den Weg über Enable Banking,
für alle den [CSV-Import](Konten-verbinden#csv-import).

## Können wir es zu zweit nutzen?

Ja, mit getrennten Konten und auf Wunsch einer gemeinsamen Kasse. Siehe [Mehrere Personen](Mehrere-Personen).

## Gibt es eine App im Store?

Nein. Über [HTTPS](HTTPS-und-Zugriff-von-unterwegs) legst du BankPocket auf den Startbildschirm, dann verhält es sich wie eine App.

## Was ist anders als bei Actual Budget?

[Actual Budget](https://actualbudget.org/) ist vor allem ein Haushaltsbuch, in dem du dein Geld auf Umschläge verteilst. BankPocket schaut auf
das, was schon passiert: Es ruft deutsche Banken per FinTS ab, erkennt Verträge und rechnet aus, was bis zum nächsten Gehalt frei ist.

## Was, wenn das Projekt einschläft?

BankPocket ist ein privates Hobbyprojekt ohne Zusage für die Zukunft. Deine Daten liegen in SQLite-Dateien auf deinem Server, und der Code ist
frei (AGPL-3.0). Jeder darf ihn weiterführen.
