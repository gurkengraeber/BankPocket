#!/bin/bash
# Automatisches Update auf dem Heimserver (Cronjob alle 5 Minuten, wie beim eventbot):
#
#     */5 * * * * /bin/bash /home/<benutzer>/bankpocket/scripts/auto_deploy.sh
#
# Holt den Zweig „release“ von GitHub (siehe scripts/veroeffentlichen.sh) und übernimmt ihn, wenn er sich
# geändert hat. Nur der Code und die Oberfläche werden ersetzt – .env, data/ und .venv bleiben unberührt.
# Neu gestartet wird nur, wenn sich bankpocket/ oder requirements.txt geändert haben (die Oberfläche liest
# BankPocket direkt von der Platte), und nie mitten in einem Abruf. Davor installiert es neue Pakete und sichert die
# Daten nach data/backups/. Klappt eines davon nicht, bleibt der alte Stand in Betrieb und es versucht es nach einer Stunde
# wieder. Läuft BankPocket nach dem Neustart nicht, geht es mit Code und Paketen auf den vorigen Stand zurück und
# versucht denselben Stand nicht noch einmal. Die Datenbank bleibt dabei, wie sie ist: der vorige Stand kommt mit neuen
# Spalten zurecht, und zwischenzeitliche Buchungen gingen sonst verloren.
# Ausschalten: Datei .autodeploy_aus im Ordner anlegen.
# Alles in einer Funktion, damit das Skript sich selbst ersetzen darf (bash liest sonst mitten im Lauf weiter).
export PATH=/usr/local/bin:/usr/bin:/bin

main() {
    cd "$(dirname "$(readlink -f "$0")")/.." || exit 1
    [ -e .autodeploy_aus ] && exit 0
    local LOG="$PWD/auto_deploy.log"
    exec 9>.auto_deploy.lock
    flock -n 9 || exit 0
    log() { echo "[$(date -Is)] $*" >> "$LOG"; }
    if [ -f "$LOG" ] && [ "$(stat -c %s "$LOG")" -gt 200000 ]; then
        tail -n 300 "$LOG" > "$LOG.neu" && mv "$LOG.neu" "$LOG"
    fi

    git fetch -q origin release 2>>"$LOG" || { log "git fetch fehlgeschlagen"; exit 0; }
    local lokal neu geaendert neustart=0
    lokal=$(git rev-parse HEAD 2>/dev/null || echo "-")
    neu=$(git rev-parse FETCH_HEAD)
    [ "$lokal" = "$neu" ] && exit 0
    [ "$neu" = "$(cat .auto_deploy_fehler 2>/dev/null)" ] && exit 0   # dieser Stand lief schon einmal nicht
    [ "$neu" = "$(cat .auto_deploy_warten 2>/dev/null)" ] && [ -n "$(find .auto_deploy_warten -mmin -60)" ] && exit 0

    geaendert=$(git diff --name-only "$lokal" "$neu" 2>/dev/null || echo "bankpocket/")
    echo "$geaendert" | grep -qE '^(bankpocket/|requirements[a-z-]*\.txt$)' && neustart=1
    if [ "$neustart" = 1 ] && [ "$(abrufe_laufen)" != 0 ]; then
        log "Update ${neu:0:7} wartet: gerade läuft ein Abruf"
        exit 0
    fi

    log "Update ${lokal:0:7} -> ${neu:0:7} ($(echo "$geaendert" | wc -l) Dateien, Neustart: $neustart)"
    local pakete=0
    if echo "$geaendert" | grep -q '^requirements'; then
        pakete=1
        if ! pakete_installieren "$neu"; then
            log "Pakete nicht installiert – ${lokal:0:7} läuft weiter, neuer Versuch in einer Stunde"
            pakete_zurueck
            echo "$neu" > .auto_deploy_warten
            exit 0
        fi
    fi
    # erst jetzt: Wiederholte Versuche verdrängten sonst die älteren Archive
    if [ "$neustart" = 1 ] && ! sichern; then
        log "Sicherung vor dem Update fehlgeschlagen – ${lokal:0:7} läuft weiter, neuer Versuch in einer Stunde"
        [ "$pakete" = 1 ] && pakete_zurueck
        echo "$neu" > .auto_deploy_warten
        exit 0
    fi
    rm -f .auto_deploy_warten
    git reset -q --hard "$neu" 2>>"$LOG" || { log "git reset fehlgeschlagen"; exit 0; }
    git clean -fdxq -- frontend/dist   # alte Dateien der Oberfläche
    [ "$neustart" = 0 ] && { log "Fertig (nur Oberfläche, kein Neustart)"; exit 0; }

    neu_starten
    if gesund; then
        log "Fertig, BankPocket läuft auf ${neu:0:7}"
    else
        log "FEHLER: BankPocket startet mit ${neu:0:7} nicht – zurück auf ${lokal:0:7}"
        echo "$neu" > .auto_deploy_fehler
        [ "$pakete" = 1 ] && pakete_zurueck
        [ "$lokal" != "-" ] && git reset -q --hard "$lokal" && neu_starten
        gesund && log "Zurückgesetzt, BankPocket läuft wieder" || log "FEHLER: läuft auch nach dem Zurücksetzen nicht"
    fi
}

# Anzahl laufender Abrufe; bei jeder Unsicherheit „1“, damit nicht mitten in einem Abruf neu gestartet wird
abrufe_laufen() {
    local n
    # verschlüsselte Datenbank: das Werkzeug von BankPocket kennt den Schlüssel (aus .env, wie beim Start)
    n=$( (set -a; [ -f .env ] && . ./.env; set +a; export BANKPOCKET_DATA_DIR="$PWD/data"
          .venv/bin/python -m bankpocket.datenbank abrufe) 2>/dev/null | tail -n 1)
    case "$n" in ''|*[!0-9]*) ;; *) echo "$n"; return ;; esac
    # ältere Version ohne dieses Werkzeug (unverschlüsselte Datenbank)
    n=$(.venv/bin/python -c '
import sqlite3
c = sqlite3.connect("file:data/bankpocket.db?mode=ro", uri=True)
print(c.execute("select count(*) from connections where status=?", ("laeuft",)).fetchone()[0])' 2>/dev/null)
    case "$n" in ''|*[!0-9]*) echo 1 ;; *) echo "$n" ;; esac
}

# Alle Datenbanken und Schlüssel als eigenes Archiv, noch mit dem laufenden Stand
sichern() {
    (set -a; [ -f .env ] && . ./.env; set +a; export BANKPOCKET_DATA_DIR="$PWD/data"; umask 077
     .venv/bin/python -m bankpocket.backup vor-update) >> "$LOG" 2>&1
}

# Die Paketlisten des neuen Stands installieren, bevor er selbst an seinen Platz kommt
pakete_installieren() {
    local datei
    .venv/bin/pip freeze > .auto_deploy_pakete 2>>"$LOG" || return 1
    rm -rf .auto_deploy_neu && mkdir .auto_deploy_neu || return 1
    for datei in $(git ls-tree --name-only "$1" | grep '^requirements.*\.txt$'); do
        git show "$1:$datei" > ".auto_deploy_neu/$datei" || return 1
    done
    .venv/bin/pip install -q -r .auto_deploy_neu/requirements.txt -r .auto_deploy_neu/requirements-verschluesselung.txt >> "$LOG" 2>&1
}

pakete_zurueck() {
    [ -s .auto_deploy_pakete ] || return 0
    .venv/bin/pip install -q -r .auto_deploy_pakete >> "$LOG" 2>&1 || log "Vorige Pakete nicht vollständig wiederhergestellt"
}

neu_starten() {
    pkill -f "[u]vicorn bankpocket"
    for _ in $(seq 1 100); do pgrep -f "[u]vicorn bankpocket" >/dev/null || break; sleep 1; done   # wartet auf laufende Abrufe
    # 9>&-: BankPocket erbt sonst die Sperrdatei (Dateinummer 9) und hielte sie, solange es läuft
    setsid nohup ./start.sh >> bankpocket.log 2>&1 < /dev/null 9>&- &
}

# Antworten Startseite und API, und läuft wirklich der Stand, der auf der Platte liegt?
gesund() {
    local stand
    stand=$(cat VERSION 2>/dev/null)
    for _ in $(seq 1 60); do
        [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/)" = 200 ] \
            && curl -s http://127.0.0.1:8000/api/health | grep -qF "\"gestartet\":\"$stand\"" && return 0
        sleep 1
    done
    return 1
}

main "$@"; exit $?
