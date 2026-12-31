# HTTPS und Zugriff von unterwegs

Im Heimnetz läuft BankPocket auch ohne HTTPS. Für Push-Nachrichten und die Installation als App verlangt der Browser es aber.

| Weg | Von unterwegs | Aufwand |
|---|---|---|
| [Tailscale](#tailscale-mit-docker) (empfohlen) | ja | gering, echtes Zertifikat |
| [Caddy](#nur-im-heimnetz-mit-caddy) | nein | Zertifikat muss auf jedes Gerät |

Bei beiden bleibt dein Router zu.

## Tailscale mit Docker

BankPocket wird ein eigenes Gerät in deinem privaten Tailscale-Netz.

> Der Zugang im Heimnetz über Port 8000 (ohne HTTPS) bleibt dabei offen. Willst du BankPocket nur über Tailscale erreichen, trag
> `BANKPOCKET_PORT=127.0.0.1:8000` in die `.env` ein. Prüf vorher, dass die Tailscale-Adresse funktioniert.

**In der Tailscale-Verwaltung** (login.tailscale.com):

1. Unter *DNS* **MagicDNS** und **HTTPS Certificates** einschalten.
2. Unter *Settings → Keys* einen Auth Key erzeugen, einmalig verwendbar reicht. In der `.env` als `TS_AUTHKEY` eintragen.

**Auf dem Server:**

```bash
docker compose --profile tailscale up -d
docker compose logs tailscale | tail
```

**Danach:**

3. In der Verwaltung beim Gerät `bankpocket` *Disable key expiry* wählen, sonst musst du es alle 180 Tage neu anmelden.
4. `TS_AUTHKEY` in der `.env` wieder leeren.

Weiter mit [Aufs Handy](#aufs-handy).

## Tailscale ohne Docker

Installiere Tailscale auf dem Server, schalte in der Verwaltung „Serve“ und HTTPS-Zertifikate frei und führe einmal aus:

```bash
sudo tailscale serve --bg 8000
```

BankPocket ist dann unter `https://<servername>.<dein-tailnet>.ts.net` erreichbar, nur für deine Tailscale-Geräte.

## Aufs Handy

1. Installiere die Tailscale-App und melde dich an.
2. Öffne in Chrome `https://bankpocket.<dein-tailnet>.ts.net`. Die genaue Adresse steht in der Tailscale-App beim Gerät. Das erste Laden
   dauert ein paar Sekunden.
3. Wähle im Chrome-Menü *Zum Startbildschirm hinzufügen*.
4. Schalte in BankPocket unter *Einstellungen → Benachrichtigungen* den Push ein und schick dir einen Test.

## Die Adresse wird nicht gefunden

Namen mit `.ts.net` kennt nur Tailscale. Ein „Privates DNS“ in Android oder eine DNS-App wie AdGuard fragt woanders. So löst du es:

1. Trag deinen DNS-Anbieter in der Tailscale-Verwaltung unter *DNS → Global nameservers* ein und schalte „Override DNS servers“ ein.
2. Stell am Handy „Privates DNS“ auf „Aus“.
3. Schalte in der Tailscale-App „Use Tailscale DNS settings“ ein.

Notlösung ohne Namen: `http://<Tailscale-IP>:8000`. Push geht dort nicht.

## Nur im Heimnetz mit Caddy

Trag die IP deines Servers als `BANKPOCKET_HOST` in die `.env` ein, dann:

```bash
docker compose --profile https up -d
```

BankPocket läuft damit unter `https://<BANKPOCKET_HOST>:8443`. Installiere das Zertifikat
`caddy-daten/caddy/pki/authorities/local/root.crt` einmal auf dem Handy, in Android unter *Einstellungen → Sicherheit → Verschlüsselung
& Anmeldedaten → Zertifikat installieren → CA-Zertifikat*.
