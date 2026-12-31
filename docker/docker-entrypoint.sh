#!/bin/sh
# Daten- und Schlüsselverzeichnis dem App-Benutzer geben (Docker legt Bind-Mounts als root an),
# dann ohne Root-Rechte weiterlaufen.
set -e
if [ "$(id -u)" = "0" ]; then
  chown -R bankpocket:bankpocket /data
  if [ -d /schluessel ]; then
    chown -R bankpocket:bankpocket /schluessel
    chmod 700 /schluessel
  fi
  exec setpriv --reuid=bankpocket --regid=bankpocket --init-groups "$@"
fi
exec "$@"
