<p align="center"><img src="bilder/banner-en.png" alt="BankPocket: All your accounts in one pocket. Accounts, contracts and budgets at a glance, on your own server." width="100%"></p>

<p align="center">
  <a href="#try-it-first-no-bank-access-needed"><img src="bilder/button-try.png" alt="Try the demo" height="40"></a>
  <a href="#2-installation"><img src="bilder/button-install.png" alt="Install" height="40"></a>
  <a href="#3-connecting-accounts"><img src="bilder/button-banks.png" alt="Connect banks" height="40"></a>
  <a href="#what-leaves-your-server"><img src="bilder/button-privacy.png" alt="Privacy" height="40"></a>
</p>

<p align="center">
  <a href="https://ko-fi.com/wildwuchsleipzig"><img src="bilder/button-kofi.png" alt="Buy me a coffee on Ko-fi" height="48"></a>
</p>

<p align="center">
  <a href="../LICENSE"><img src="https://img.shields.io/github/license/gurkengraeber/BankPocket?label=License&color=1f5fd0" alt="License: AGPL-3.0"></a>
  <a href="https://github.com/gurkengraeber/BankPocket/commits/main"><img src="https://img.shields.io/github/last-commit/gurkengraeber/BankPocket?label=Updated&color=1f5fd0" alt="Last updated"></a>
</p>

<p align="center"><a href="../README.md">Deutsch</a> · English · <a href="https://github.com/gurkengraeber/BankPocket/wiki">Wiki (German)</a></p>

# BankPocket

BankPocket is a personal finance tracker you host yourself. It fetches transactions directly from your banks (some
banks via Enable Banking), stores them only on your server and shows what is left of your salary. Every outgoing
connection is listed under [What leaves your server](#what-leaves-your-server).

<p align="center">
  <img src="bilder/uebersicht.png" alt="Overview with freely available amount, budgets and accounts" width="155">
  <img src="bilder/buchungen-dunkel.png" alt="Transactions of a checking account with categories" width="155">
  <img src="bilder/vertraege.png" alt="Detected contracts waiting for confirmation" width="155">
  <img src="bilder/analysen-dunkel.png" alt="Net worth over time with forecast" width="155">
  <img src="bilder/unklar.png" alt="Unclear transactions with category suggestions" width="155">
</p>

<table>
<tr>
<td width="50%" valign="top"><img src="bilder/symbole/abruf.svg" alt="" width="40"><br><b>Automatic sync</b><br>Sparkassen, Volksbanken, DKB, ING, comdirect and around 2,000 more German banks via FinTS, four times a day.</td>
<td width="50%" valign="top"><img src="bilder/symbole/vertraege.svg" alt="" width="40"><br><b>Contracts and subscriptions</b><br>Detected from your transactions. You confirm them and get a warning when prices go up.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="bilder/symbole/gehalt.svg" alt="" width="40"><br><b>Available from your salary</b><br>Shows what is left per day until the next salary and which fixed costs are still due.</td>
<td width="50%" valign="top"><img src="bilder/symbole/analysen.svg" alt="" width="40"><br><b>Analytics</b><br>Net worth, monthly balance and spending by category. Every number leads to the transactions behind it.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="bilder/symbole/handy.svg" alt="" width="40"><br><b>Phone and desktop</b><br>Like an app on the phone, with push notifications, and a dashboard on the desktop. Light and dark.</td>
<td width="50%" valign="top"><img src="bilder/symbole/datenschutz.svg" alt="" width="40"><br><b>Your data stays with you</b><br>No BankPocket cloud and no usage statistics. PINs are stored encrypted on your server.</td>
</tr>
</table>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="bilder/pc-uebersicht-dunkel.png"><img src="bilder/pc-uebersicht.png" alt="Desktop overview with key figures and accounts" width="820"></picture></p>

<p align="center"><i>All screenshots show the bundled demo data (all made up).</i></p>

**Supported:** FinTS banks · Trade Republic · Binance · Splitwise · via Enable Banking also Bank Norwegian, N26,
Revolut, Commerzbank, Santander, bunq, Wise and PayPal · everything else by
[CSV import or by hand](#accounts-without-a-bank-connection)

> [!NOTE]
> **Status and liability:** BankPocket is a private project that comes without any warranty and is not affiliated
> with any of the banks or services mentioned. It is read-only – it cannot initiate transfers. Not every
> bank or service has been tested individually with a real account. Feedback is welcome.
>
> **Language:** The app itself is in German only, and it is built around German banks (FinTS). This page is a
> translation of the German README; menu names are given as they appear in the app.

<details>
<summary><b>All features at a glance</b></summary>

- **Automatic bank sync** via FinTS (Sparkassen, Volks- and Raiffeisenbanken, DKB, ING, comdirect,
  Consorsbank and around 2,000 more German banks), four times a day
- **Approval in your banking app** (ING app, SecurePlus app) – confirm once roughly every 90 days
- **Trade Republic** (cash account + portfolio with gain/loss since purchase and value history per position),
  **Bank Norwegian** (credit card), **N26**, **Revolut**, **Commerzbank**, **Santander**, **bunq**, **Wise** and **PayPal** (all via Enable Banking), **Binance** (crypto in euros) and **Splitwise**
- **Budgets** per category with a warning at 80 % and a projection to the end of the month
- **Overview** with account groups, balances, total and **“available from your salary”**: detects when your
  salary arrives (fixed day or e.g. last banking day, with weekends and public holidays), shows what is left per
  day, which fixed costs are still due and what will probably remain at the end
- **Contracts & subscriptions** are detected automatically (SEPA mandates, recurring payments, PayPal merchants,
  savings plans – weekly to yearly) and presented for confirmation; only confirmed contracts count. Plus warnings
  for price increases and overdue payments; your own contracts collect matching transactions.
  Grouped by area (“Nach Bereich”), they show what your home costs per month, for example.
  If your flatmate pays back their part, the contract shows your own share
- **Analytics**: net worth over time with forecast (also per account), monthly balance, what is still due this month,
  spending by category (pie chart) and by tag – every number leads to the transactions behind it
- **Transactions**: search by text, category and tag; per transaction category, tags, note, internal transfer
  and contract assignment; new transactions stay marked until you read them; unclear ones are sorted in bulk.
  Transactions that should not count anywhere are set to “Nicht berücksichtigen”, permanently if you like
- **Several people**: each with their own password and accounts, plus optional
  [shared spaces](#frequently-asked-questions), for a joint account for example
- **Categories** assigned automatically from a large merchant list and the bank's booking text; BankPocket learns
  from your corrections, right on your server. You do not need an AI
  for this. Optionally an **AI** (Mistral or your own OpenAI-compatible service, local ones
  included) classifies unknown merchants
- **Web app** in a light or dark design: like an app on the phone (with push notifications), a dashboard with
  key figures on the desktop, with an optional automatic lock (PIN)
- **Privacy**: no BankPocket cloud – PINs are stored encrypted on your server, FinTS banks are contacted directly;
  [everything that goes out](#what-leaves-your-server) is listed

</details>

## Try it first (no bank access needed)

With made-up demo data you can see within a few minutes whether BankPocket is for you. You need Python 3.11+ and
Node.js 20+:

```bash
git clone https://github.com/gurkengraeber/BankPocket.git bankpocket && cd bankpocket
python3 -m venv .venv && .venv/bin/pip install -r bankpocket/requirements.txt
cd frontend && npm ci && npm run build && cd ..
BANKPOCKET_DATA_DIR=demo-daten .venv/bin/python -m bankpocket.demo
BANKPOCKET_DATA_DIR=demo-daten BANKPOCKET_AUTH=aus BANKPOCKET_SCHEDULER=aus \
  .venv/bin/uvicorn bankpocket.main:app --port 8000
```

Then open `http://localhost:8000`. `BANKPOCKET_AUTH=aus` switches the login off – for the demo only.

## 1. Requirements

1. A machine that runs around the clock (home server, Raspberry Pi, NAS with Docker) – easiest is Linux with
   Docker and Docker Compose; check with `bash scripts/check_server.sh`. Without Docker, Python 3.11+ is enough,
   plus Node.js 20+ to build the frontend.
2. For banks via FinTS (Sparkassen, Volksbanken, DKB, ING, Consorsbank …) a **FinTS product ID** from Deutsche
   Kreditwirtschaft: https://www.fints.org/de/hersteller/produktregistrierung
   Registration is free, every installation needs its own ID, and according to Deutsche
   Kreditwirtschaft it usually takes 10 to 15 working days to arrive. Without it,
   banks reject the request – everything else (Trade Republic, Binance, CSV import, manual accounts) works before
   that.
3. Your bank's app on your phone for approvals (ING app, SecurePlus, S-pushTAN …).

## 2. Installation

```bash
git clone https://github.com/gurkengraeber/BankPocket.git bankpocket && cd bankpocket
cp docs/env.example .env          # enter the product ID, adjust sync times if you like
docker compose up -d --build
docker compose exec -u bankpocket bankpocket python -m bankpocket.seed       # optional: create cash account etc.
```

Then open it in your home network: `http://<your-server-ip>:8000` and choose a name, picture, password and privacy level. You need the setup
code (“Einrichtungscode”) from `docker compose logs bankpocket | grep Einrichtungscode` (also in `data/einrichtungscode.txt`),
so nobody else on the network can take over a fresh installation (turn it off with `BANKPOCKET_EINRICHTUNGSCODE=aus` in `.env`). At the end you get a recovery code in case you forget the
password: keep it somewhere other than the server.

**Important:** Do not set up port forwarding in your router – BankPocket does not belong on the open internet.
For access on the go see section 4 (Tailscale).

**Updating:** `git pull && docker compose up -d --build`. With Tailscale or Caddy (section 4) add the profile, e.g.
`docker compose --profile tailscale up -d --build`, otherwise their containers keep running with the old settings. BankPocket adds new database columns itself on start;
back up first with `docker compose exec -u bankpocket bankpocket python -m bankpocket.backup vor-update`.

### Without Docker

If Docker is not available on the server, BankPocket also runs directly with Python:

```bash
python3 -m venv .venv && .venv/bin/pip install -r bankpocket/requirements.txt
cd frontend && npm install && npm run build && cd ..      # or copy frontend/dist from another machine
cp docs/env.example .env
set -a; . ./.env; set +a
umask 077                                                 # database and log readable only by you
BANKPOCKET_DATA_DIR=$PWD/data BANKPOCKET_FRONTEND_DIR=$PWD/frontend/dist \
  .venv/bin/uvicorn bankpocket.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers
```

To set it up in the browser, enter the code from `data/einrichtungscode.txt` (also in the output of BankPocket).

Exactly one worker – syncs and the schedule run in the same process. For permanent operation put the last
command into a start script and launch it with `setsid nohup ./start.sh >> bankpocket.log 2>&1 &` (or as a
systemd service).

Updating without Docker: `git pull`, `.venv/bin/pip install -r bankpocket/requirements.txt`, rebuild the frontend
(`cd frontend && npm ci && npm run build`) and restart BankPocket – but not while a sync or a bank login is in
progress (on shutdown BankPocket waits up to 90 seconds for running syncs). If the server was off at a scheduled
time, the sync is caught up shortly after start.

**Updating automatically (without Docker, without Node on the server):** On every push to `main` all tests run. Only if they
pass, the GitHub Action (`.github/workflows/release.yml`) builds the frontend and publishes code plus the built frontend as the `release` branch;
`scripts/veroeffentlichen.sh` does the same by hand. On the server the project is a Git
checkout of that branch, and a cron job `*/5 * * * * /bin/bash ~/bankpocket/scripts/auto_deploy.sh` fetches it every
five minutes: the frontend is replaced without a restart, changed code restarts BankPocket – never in the middle of a
sync. It first saves the data as `data/backups/vor-update-…` (the last three are kept); if that or installing new packages
fails, the old version keeps running. If BankPocket does not come up afterwards, the previous code and packages return (log `auto_deploy.log`, switch off with a file `.autodeploy_aus`).
`.env`, `data/` and `.venv` are left alone. Setup: in the project folder
`git init -b release && git remote add origin <repo address> && git fetch origin release && git checkout -f -B release FETCH_HEAD`,
then add the cron job.

## 3. Connecting accounts

In the app: **Konto hinzufügen** (add account) → choose a source. On the first sync BankPocket fetches as much
history as the source provides.

| Source | How |
|---|---|
| **ING, Consorsbank** | Enter credentials → confirm in the ING or SecurePlus app if the bank asks. Consorsbank: the login is the account number followed by `001`. Both only return the last 90 days |
| **Sparkasse, Volksbank, DKB & co.** | Search the bank by name, city, BLZ or IBAN → enter credentials → confirm in the banking app (S-pushTAN, SecureGo plus, DKB app …) |
| **Trade Republic** | Phone number with country code (+49 …) + PIN → confirm the login in the Trade Republic app; if two-factor login with an authenticator is set up there, enter the code first, then confirm in the app. Unofficial interface (pytr) – may break when Trade Republic changes something |
| **Bank Norwegian, N26, Revolut, Commerzbank, Santander, bunq, Wise, PayPal** | Register a free app for “Production” on enablebanking.com, enter the address shown in BankPocket as redirect URL, activate your own account via “Activate by linking accounts”, then enter the application ID and choose the `.pem` file in BankPocket. Link every further bank there via “Link accounts” first, then approve it in BankPocket. After approval you are sent back to BankPocket, without HTTPS via a small redirect page on GitHub. To avoid that page, enter `https://localhost/api/enablebanking/callback` as redirect URL and paste the address of the error page into BankPocket. Approval roughly every 90 to 180 days. The same application covers all banks, so the application ID and key are entered once. Not every one of these banks has been tested with a real account. If Enable Banking does not offer a bank, use the CSV export (see below) |
| **Binance** | Create a read-only key (Profile → API Management, “Reading” only), paste key + secret |
| **Splitwise** | Without Pro: create it as an account and type in the current balance via “Stand eintragen”. With Splitwise Pro: register an app on secure.splitwise.com/apps and paste the “API key” |

After that everything runs automatically. Roughly every 90 days the bank asks for a new approval – BankPocket
then notifies you by push or with a notice in the app, and you tap **Jetzt freigeben**. When the Trade Republic
session expires, BankPocket deliberately does not request a new one in the background (otherwise the app would
ask at random times) – you get a notice and log in again with one tap.

Transfers between your own accounts (e.g. current account → Trade Republic) do not count as spending. If you
enter your name under *Einstellungen → Umbuchungen*, this also applies to transactions with your name as sender
or recipient – i.e. for accounts of yours that are not connected. Splitwise corrects your spending: if you pay
for others, only your share counts.

Protecting your access: if the bank rejects the PIN, BankPocket stops all automatic attempts until you correct
the credentials in the app – so the bank does not lock your access after three failed attempts.

## 4. HTTPS via Tailscale (for push, app mode and access on the go)

Browsers only allow push notifications and “Add to home screen” over HTTPS. The easiest way is Tailscale:
BankPocket gets its own device `bankpocket` in your tailnet with a real certificate – reachable only from your
own Tailscale devices, at home and on the go. No ports are occupied on the server, nothing is opened in the
router.

Access in the home network on port 8000 (without HTTPS) stays open. If you want to reach BankPocket via Tailscale only, put
`BANKPOCKET_PORT=127.0.0.1:8000` into `.env`. Check first that the Tailscale address works.

Once, in the Tailscale admin console (login.tailscale.com):

1. Enable **DNS → MagicDNS** and **HTTPS Certificates**
2. **Settings → Keys → Generate auth key** (single use is enough), put the key into `.env` as `TS_AUTHKEY`

On the server:

```bash
docker compose --profile tailscale up -d
docker compose logs tailscale | tail    # should show “bankpocket” as logged in
```

3. In the Tailscale admin console, on the device `bankpocket`: **⋯ → Disable key expiry** (otherwise you have to
   log in again every 180 days)
4. Empty `TS_AUTHKEY` in `.env` again – it is no longer needed
5. Install the Tailscale app on your phone and log in, then open `https://bankpocket.<your-tailnet>.ts.net` in
   Chrome (exact address: in the Tailscale app under the device) – the first load takes a few seconds because
   the certificate is fetched
6. Chrome menu → **Add to home screen**, then in BankPocket **Einstellungen → Push aufs Handy → Aktivieren**

**Without Docker** (BankPocket runs directly on the server): install Tailscale on the server and run
`sudo tailscale serve --bg 8000` once (first enable “Serve” and HTTPS certificates in the Tailscale admin console;
`sudo tailscale set --operator=$USER` once lets later changes run without root). BankPocket is then reachable at
`https://<servername>.<your-tailnet>.ts.net`, for your own Tailscale devices only.

**A fixed DNS on the phone:** the `….ts.net` name is only known to Tailscale. Android's “Private DNS” or a DNS app
(AdGuard, Blokada …) asks its provider instead and does not find it. Then add your DNS provider in the Tailscale admin
console under *DNS → Global nameservers*, switch on “Override DNS servers”, set “Private DNS” to off on the phone and
enable “Use Tailscale DNS settings” in the Tailscale app. Only connections to your own devices and DNS queries then go
through Tailscale; everything else goes straight to the internet (unless an “exit node” is chosen). Fallback without
name resolution: `http://<Tailscale IP>:8000`.

**Alternative without Tailscale** (home network only): `docker compose --profile https up -d` starts Caddy with
its own certificate authority on `https://<BANKPOCKET_HOST>:8443`. The root certificate
`caddy-daten/caddy/pki/authorities/local/root.crt` then has to be installed once on the phone.

## 5. Categories with AI (optional)

**You do not need an AI.** BankPocket classifies transactions by itself from the start, entirely on your server:

- A merchant list with around 2,700 brands from OpenStreetMap's free index, plus further keywords, recognises many
  well-known chains and services.
- BankPocket learns from your corrections: once you have classified a merchant, it also recognises it with a branch number
  or city in the name. This needs no graphics card and runs on small devices too.
- For entirely new merchants there are suggestions under “Unklare Buchungen” (unclear transactions), you pick once.

An AI saves you manual work with unknown merchants and answers “Frage zu deinen Buchungen” (questions about your
transactions). Under **Einstellungen → Kategorien mit KI**, store an API key from console.mistral.ai. After each sync Mistral
then classifies the merchants that no rule recognises – each one only once.

- Only the merchant name and a shortened payment reference are sent – no IBAN, amounts, balances, street addresses or
  longer numbers. Your own name is removed if it is entered under *Einstellungen → Umbuchungen*. The list of your
  categories is sent along.
- Transfers to private individuals are not sent at all; for transfers to companies only the company name is. Exception:
  “Von der KI erkennen lassen” in the transaction details sends exactly that one transaction,
  including a private name.
- If a merchant writes other names into the reference of a direct debit or card payment, they may be included. If you do
  not want that, use an AI on your own machine.
- Your rules and your own corrections always take precedence. Merchants BankPocket recognises from them are not sent to the AI.
- Model: Mistral 5 Nano, or another one via “Ändern”. Cost with Nano: a few cents on the first run, usually under 10 cents
  a month afterwards.

**Another or a local AI:** choose “Eigener Dienst (OpenAI-kompatibel)” there and enter address and model, for example
`http://192.168.1.10:11434/v1` for Ollama on your home network. A key is only needed if the service asks for one.
When BankPocket runs in Docker, `localhost` means the container – use the machine's address on your home network.
Small models classify less accurately.

## 6. Backup

Everything important is in `data/`:

| File | Content |
|---|---|
| `bankpocket.db` | Accounts, transactions, contracts, settings |
| `zentrale.db` | People, profile pictures, passwords, shared spaces, uploaded logos and push devices |
| `kassen/<number>/bankpocket.db` | Accounts and transactions of each additional person and each shared space |
| `secret.key` | Key for the stored PINs – **without it the PINs cannot be read** |
| `vapid_private.pem` | Key for push notifications |

With Tailscale, also back up `tailscale-daten/` – otherwise `bankpocket` has to log in again.

BankPocket backs up these files once a day (after the first automatic sync) as one archive to
`data/backups/` – the last 14 days and the first backup of each month, one year back. Status and “Jetzt sichern”
are under *Einstellungen → Sicherung*; if a backup fails, a notice appears.

**Encrypting the database (recommended):** With [SQLCipher](https://www.zetetic.net/sqlcipher/) (AES-256) a copied
`bankpocket.db` cannot be read without the key – neither amounts nor names nor payment references. The key lives in its
own file **outside `data/`**. Set up (stop BankPocket first):

```bash
.venv/bin/pip install -r bankpocket/requirements-verschluesselung.txt     # SQLCipher (Linux x86_64; otherwise build sqlcipher3 yourself)
echo 'BANKPOCKET_DB_KEY_FILE=/home/bankpocket/.bankpocket/db.key' >> .env
set -a; . ./.env; set +a
.venv/bin/python -m bankpocket.backup                          # backup as a safety net
.venv/bin/python -m bankpocket.datenbank verschluesseln        # creates the key, converts, verifies
```

**With Docker** (x86_64 server) the key lives in the folder `schluessel/` next to `data/`; for another place set
`BANKPOCKET_SCHLUESSELORDNER=/your/folder` in `.env`:

```bash
docker compose build
docker compose run --rm bankpocket python -m bankpocket.backup                      # backup as a safety net
docker compose stop bankpocket
echo 'BANKPOCKET_DB_KEY_FILE=/schluessel/db.key' >> .env
docker compose run --rm bankpocket python -m bankpocket.datenbank verschluesseln    # creates the key, converts, verifies
docker compose up -d
```

Later commands run inside the container, e.g. `docker compose exec -u bankpocket bankpocket python -m bankpocket.datenbank pruefen`.

The old unencrypted file stays behind as `bankpocket.db.klartext-…` (as do earlier copies such as `bankpocket.db.vor-…`).
Once BankPocket runs again, remove them with `python -m bankpocket.datenbank klartext-loeschen` (overwrites and deletes).
With `BANKPOCKET_BACKUP_PASSWORT` set (see below), the daily backup puts the key into the archive as `db.key`, so the backup
password is enough to restore. Without a backup password the key is not in the archive; keep the key file somewhere else
yourself. **Without the
key and without a backup the database is lost.** This protects against copies of the file (backups, a stolen disk, other
services on the machine) – not against someone working as BankPocket's user on the running server.

That alone does not help if the disk fails. For an encrypted off-site copy, in `.env`:

```
BANKPOCKET_BACKUP_PASSWORT=a-long-password
BANKPOCKET_BACKUP_ZIEL=mycloud:Backup/BankPocket
```

The target is an [rclone](https://rclone.org) remote (set it up once with `rclone config`) or a folder, e.g. on
a second disk. Uploads are always encrypted (AES-256); the cloud provider only sees an unreadable file. If the target was unreachable, the next backup
uploads what is missing. Earlier unencrypted backups are encrypted with the new password. **With Docker**, rclone is missing from the image; copy
`data/backups/` from the host instead (with a password set, the files are already encrypted). **The
password belongs in your password manager** – if it only lives on the server, the backup is worthless after a
failure.

Restoring:

```bash
python -m bankpocket.backup entschluesseln bankpocket-2026-10-04.tar.gz.enc   # with the password from .env
# or entirely without BankPocket:
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -in bankpocket-2026-10-04.tar.gz.enc -out backup.tar.gz
# stop BankPocket, then:
cp -a data data.before                                                        # in case you still need something from it
find data \( -name '*.db-wal' -o -name '*.db-shm' \) -delete                   # otherwise the newer state reappears
tar -xzf backup.tar.gz -C data/
```

If the database is encrypted, move `data/db.key` to the path in `BANKPOCKET_DB_KEY_FILE`. Once everything works, delete
`data.before` and the decrypted `backup.tar.gz`.

Encrypting the server's disk as well protects you if the server is stolen.

## Security at a glance

- Bank PINs and FinTS session data are encrypted (Fernet/AES), the key is kept separate from the database
- Optionally the whole database is encrypted (SQLCipher, AES-256, see “Backups”)
- Web app with password (scrypt), session cookie `HttpOnly` + `SameSite=Strict`, throttling after failed logins
- Optional automatic lock after a period of inactivity, unlocked with a PIN or the password. While locked, the server returns no
  data either
- Several people: one database file per person, invitation links work once and for 24 hours. Whoever runs the server can
  still technically read everything, including the others' bank credentials
- The browser loads scripts only from your own server (Content Security Policy); the database is readable only
  by the user BankPocket runs as
- Without HTTPS, password and session travel unencrypted through the home network – only use it in a Wi-Fi you
  trust
- Push contents are end-to-end encrypted
- The server log contains the course of events and where errors occurred, but no search terms, transaction texts or bank
  dialogs
- The container runs without root privileges

### Security review

On 29 December 2026 Claude (AI) reviewed the code for security issues: login and sessions, encryption and backup, the
connections to banks and services, CSV import, user interface and Docker setup. The findings are fixed and listed in the
[changelog (German)](AENDERUNGEN.md). **This does not replace a review by independent experts**, which has not happened yet.
Known weak points: whoever takes over the running server can read everything including bank PINs; there is no second
factor for the login, so keep BankPocket on your home network or VPN; `scripts/auto_deploy.sh` installs new versions
from GitHub as soon as the automatic tests pass, with nobody but the owner of the repository having looked at them.

Found a vulnerability? Please do not post details in a public issue, just [ask for contact](https://github.com/gurkengraeber/BankPocket/issues/new?template=frage.yml) first.

## What leaves your server

There is no BankPocket service and no usage tracking. Outgoing connections only go here:

| Where | What | When |
|---|---|---|
| Your bank (FinTS), Trade Republic, Binance, Splitwise | credentials and requests, directly | only for connected accounts |
| Trade Republic | additionally the ISINs in your other portfolios, to fetch their price history | only if Trade Republic is connected; can be switched off under *Einstellungen → Datenschutz* |
| Enable Banking | transactions and balances pass through this intermediary | only for Bank Norwegian, N26, Revolut, Commerzbank, Santander, bunq, Wise, PayPal |
| Redirect page on GitHub Pages | the bank's approval code and BankPocket's address in your home network; the code is short-lived and useless without your private key | on each Enable Banking approval without HTTPS, if you entered the page there as redirect URL |
| Google, DuckDuckGo as fallback | web address of merchants that are known or entered by you (e.g. `netflix.com`) to fetch the logo – this reveals which merchants you use, but no amounts or transactions | once per merchant; your choice during setup, later under *Einstellungen → Datenschutz* |
| Mistral or your own AI service | merchant name, shortened payment reference and your categories; for “Frage zu deinen Buchungen” the question, the date and your categories | only if you set up an AI |
| Your browser's push service, in the Android app Google's or your UnifiedPush app's | end-to-end encrypted notifications | only with push enabled |
| Your backup target | encrypted backup | only if set up |

## Accounts without a bank connection

- **Manual accounts** (cash, deposits & debts, crypto): *Konto hinzufügen → Manuelles Konto*, add transactions
  or enter the current balance (each with a date). Self-entered transactions can be edited and deleted later
- **CSV import** (PayPal, Norwegian, ING, Consorsbank, N26, Revolut, Wise, bunq and Commerzbank exports): *Konto hinzufügen → Kontoauszug importieren*.
  Column names are detected automatically; more aliases in `bankpocket/csv_import.py`. If the statement contains
  no balance, add it via “Stand eintragen” – only then does the account count towards your net worth.
  N26 and Revolut separate with commas (detected even if the default “;” is selected). For Revolut the fee is
  added to the amount and pending or reverted rows are skipped; export one account per file.
  Currencies other than the euro are shown separately and never count towards a total
- **Portfolio overview as CSV** (e.g. Consorsbank): same way, as a new account. It becomes a portfolio with all
  positions, purchase prices and gain/loss since purchase

## Frequently asked questions

- **Is FinTS being shut down because of PSD2?** Not in general; the standard is
  [still maintained](https://www.fints.org/de/spezifikation/aenderungen). Some banks restrict it, though: 1822direkt
  [dropped transfers in September 2025, balances and transactions still work](https://help.outbankapp.com/en/kb/articles/1822direkt-fints-zalungen-zum-16092025-eingestellt).
- **Is anyone between me and my bank?** Not for FinTS banks, Trade Republic and Binance. Bank Norwegian, N26, Revolut,
  Commerzbank, Santander, bunq, Wise and PayPal go through Enable Banking.
- **Can BankPocket transfer money?** No, there is no code for it. Never approve a request you did not trigger yourself.
- **Can several people use it?** Yes, each with their own password and accounts. Create an invitation link under
  *Einstellungen → Personen*. The other person must be able to reach the address, i.e. be on the same Wi-Fi or use
  Tailscale (which can share a single device with others). Enable Banking needs a separate application per person.
  Important: whoever runs the server can technically read everything.
- **Can we manage a joint account together?** Yes, create a shared space under *Einstellungen → Gemeinsame Kassen*. All
  members see the same accounts, contracts, budgets and rules there, while their own accounts stay private. The bank login
  stays with the person who added it.
- **I forgot my password.** Tap *Passwort vergessen?* on the login page and enter your recovery code. Without a code, whoever
  runs the server creates a new link under *Einstellungen → Personen* or runs `python -m bankpocket.passwort <name>` on the
  server (without a name: their own). Your data stays.

## Features in detail

What is behind the individual pages – contracts, “frei verfügbar”, analytics, savings, insurance, internal
transfers, categories – is described in [FUNKTIONEN.md](FUNKTIONEN.md) (German). The
[wiki](https://github.com/gurkengraeber/BankPocket/wiki) (German) explains it step by step.

## Troubleshooting

| What you see | What is behind it |
|---|---|
| “Keine FinTS-Produkt-ID eingetragen” | Set `BANKPOCKET_FINTS_PRODUCT_ID` in `.env` and restart BankPocket |
| “Die Bank hat die Anmeldung abgelehnt … Meldung der Bank: 9942 – PIN ungültig” | The bank does not accept the login or PIN. **Do not retry repeatedly** – banks lock the access after three failed attempts. Log in on the bank's website first, then re-enter the credentials in BankPocket. Consorsbank: the login is the account number followed by `001` |
| “Abruf unvollständig” (sync incomplete) | The bank delivered only part of the data. The page of the connection says what is missing; the next sync tries again. If it stays that way, please open an issue |
| Another “Meldung der Bank” (message from the bank) | Error number and text come straight from the bank – with them you usually find the cause in the forums of banking programs (Hibiscus, Subsembly); feel free to open an issue |
| Only 90 days of transactions | Many banks do not return more via sync. Export older transactions as CSV and load them via *Konto hinzufügen → Kontoauszug importieren* **into the same account** – transactions that already exist there are not created twice; if it is unclear, the import asks |
| Old CSV account and new bank account side by side | Open the old account → “Konto bearbeiten” → “In ein anderes Konto übernehmen”. Transactions, categories and contracts move to the bank account, duplicates are kept once. If it is unclear, BankPocket asks under “Unklare Buchungen”. Both accounts need the same currency |
| Trade Republic: “Fehler 401” or timeout | Enter the code from the authenticator app first, then confirm the request in the Trade Republic app – quickly, the login expires after about two minutes. After several failed attempts Trade Republic blocks for a while |
| Enable Banking: error page at `https://localhost/…` | Intended without HTTPS: copy the address from the address bar and paste it into BankPocket. To skip copying, also enter `https://gurkengraeber.github.io/BankPocket/rueckkehr/` as redirect URL at Enable Banking. If it contains `error=…`, the account is not linked at Enable Banking |
| No push, no “Add to home screen” | Only works over HTTPS – section 4 |
| Contracts are gone after deleting an account | Deleting takes the transactions with it, and the contracts depend on them – the confirmation tells you how many. Prefer “Konto ausblenden” (hide account) or moving it into another account; otherwise restore from the backup |

The log helps: `docker compose logs bankpocket | tail -50` (without Docker: `tail -50 bankpocket.log`). PINs,
transactions and the content of the bank dialogs are not in there.

## Known limitations

- Banks via FinTS need the product ID (see requirements); without it the sync fails.
- Bank Norwegian via Enable Banking only works for your own accounts linked there in the free tier.
- PayPal via Enable Banking: When PayPal collects a purchase from your bank
  account, BankPocket links the debit to the PayPal purchase so it counts once. If part was paid from the PayPal
  balance, both entries must name the same merchant. Amounts in foreign currencies are not converted.
  An earlier PayPal account from the CSV import can be merged into the new one when editing the account.
- Consorsbank cannot be linked via Enable Banking (as of October 2026); it runs via FinTS.
- ING and Consorsbank only return 90 days via sync; older data comes via CSV import.
- Binance only provides balances, no individual transactions. The history of earlier days is an approximation.
- Totals, analytics and contracts use euros only. Other currencies are shown separately and are not converted.
- Sessions last 180 days and cannot be ended individually; a new password logs out all devices of that person.
- The throttle after failed logins counts per name and is reset on restart.
- The interface is German only.

## Contributing

Bug reports and experience with further banks are welcome – ideally [as an issue](https://github.com/gurkengraeber/BankPocket/issues/new/choose) with the
“Meldung der Bank” and the name of the bank. The forms are in German, but you can write in English. Please do **not** attach credentials, IBANs or real statements; the tests run exclusively
on made-up data.

## Development

```bash
pip install -r tests/requirements.txt
pytest                                    # tests with a simulated bank, synthetic data only
python scripts/oberflaeche_pruefen.py     # opens every page with demo data and reports errors (needs Chromium)

# look at the frontend with demo data (no bank access)
BANKPOCKET_DATA_DIR=demo-daten python -m bankpocket.demo
cd frontend && npm install && npm run build && cd ..
BANKPOCKET_DATA_DIR=demo-daten BANKPOCKET_AUTH=aus BANKPOCKET_SCHEDULER=aus \
  uvicorn bankpocket.main:app --port 8000

# frontend with hot reload (API runs on :8000)
cd frontend && npm run dev
```

Test detection without a server: `python -m bankpocket.detect exports/my-export.csv`

API description (OpenAPI, after login): `/api/openapi.json`

Code, comments and identifiers are in German. The layout of the code base is listed in the
[German README](../README.md#aufbau).

## License

BankPocket is licensed under the [GNU Affero General Public License v3.0](../LICENSE) (AGPL-3.0): you may use,
modify and redistribute it. Anyone who distributes a modified version or offers it to others as a service must
publish its source code under the same license. There is no warranty.

It uses, among others, [python-fints](https://github.com/raphaelm/python-fints) (LGPL-3.0),
OpenStreetMap's [Name Suggestion Index](https://github.com/osmlab/name-suggestion-index) for brands (BSD-3-Clause),
[pytr](https://github.com/pytr-org/pytr) (MIT) and the bank list from
[fints-institute-db](https://github.com/jhermsmeier/fints-institute-db) (CC0).
