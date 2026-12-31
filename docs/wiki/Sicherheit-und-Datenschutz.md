# Sicherheit und Datenschutz

Es gibt keine BankPocket-Cloud und keine Nutzungsstatistik. Deine Daten liegen auf deinem Server.

## Was deinen Server verlässt

Die vollständige Liste mit allen Einzelheiten steht in der
[README](https://github.com/gurkengraeber/BankPocket#was-deinen-server-verlässt). Kurz gefasst:

| Wohin | Wann |
|---|---|
| Deine Banken, Trade Republic, Binance, Splitwise | nur für verbundene Konten |
| Enable Banking | nur für Banken, die darüber laufen |
| Weiterleitungsseite auf GitHub | nur bei Freigaben über Enable Banking ohne HTTPS |
| Google oder DuckDuckGo | einmal je Anbieter, um das Logo zu holen. Abschaltbar unter *Einstellungen → Datenschutz* |
| Mistral oder dein KI-Dienst | nur, wenn du eine KI einrichtest |
| Push-Dienst des Browsers | nur mit Push, Ende-zu-Ende verschlüsselt |
| Dein Sicherungsziel | nur, wenn du eins einrichtest, verschlüsselt |

### Hoher Datenschutz

Beim Einrichten wählst du, ob Logos automatisch kommen oder ob „Hoher Datenschutz“ gilt. Dann fragt der Server weder Google
noch DuckDuckGo nach Logos und Trade Republic nicht nach Kursverläufen deiner anderen Depots. Eigene Logos lädst du hoch: Tippe in
einer Buchung oder einem Vertrag auf das Symbol. Beides lässt sich später unter *Einstellungen → Datenschutz* einzeln ändern.

Die Wahl betrifft nicht, was du selbst einrichtest: Banken, KI, Push und Sicherung in der Cloud.

## So sind deine Daten geschützt

- Bank-PINs liegen verschlüsselt, der Schlüssel getrennt von der Datenbank.
- Auf Wunsch ist die [ganze Datenbank verschlüsselt](Datensicherung#datenbank-verschlüsseln).
- Nach mehreren falschen Passwörtern bremst die Anmeldung.
- Nach einer abgelehnten PIN stoppt BankPocket die Abrufe, damit die Bank deinen Zugang nicht sperrt.
- Im Protokoll stehen keine PINs, Buchungen oder Bankdialoge.

## Was du selbst tun solltest

- **Keine Portfreigabe im Router.** Von unterwegs geht es [über Tailscale](HTTPS-und-Zugriff-von-unterwegs).
- **Gib nie eine TAN oder App-Anfrage frei, die du nicht selbst ausgelöst hast.** BankPocket kann nichts überweisen, dafür gibt es keinen
  Code. Deine Zugangsdaten könnten je nach Bank aber mehr.
- **Ohne HTTPS** geht dein Passwort unverschlüsselt durchs Heimnetz. Nutze es nur in einem WLAN, dem du traust.
- **Automatisch sperren:** Unter *Einstellungen → Automatisch sperren* sperrt sich BankPocket nach 1, 5, 15 oder 60 Minuten. Entsperrt
  wird mit PIN oder Passwort.

## Bekannte Schwachpunkte

- Wer den laufenden Server übernimmt, kommt an alles, auch an die Bank-PINs. BankPocket muss sie für den Abruf entschlüsseln.
- Einen zweiten Faktor für die Anmeldung gibt es nicht.
- Eine Prüfung durch unabhängige Fachleute gab es bisher nicht, nur eine durch KI. Auch der Code entsteht zum großen Teil mit KI. Schau ihn
  dir an, bevor du Bankdaten einträgst.

## Lücke gefunden?

Bitte nicht mit Einzelheiten als öffentliches Issue. [Bitte erst nur um
Kontakt](https://github.com/gurkengraeber/BankPocket/issues/new?template=frage.yml).
