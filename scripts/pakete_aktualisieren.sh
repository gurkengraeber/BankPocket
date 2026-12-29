#!/usr/bin/env bash
# Schreibt bankpocket/requirements-versionen.txt neu: die genauen Versionen aller Python-Pakete, auch der mitgezogenen.
# So bekommt jeder Server dieselben Pakete, mit denen die Tests gelaufen sind. Danach testen und als PR einreichen.
#
#     scripts/pakete_aktualisieren.sh                 # alles auf den neuesten Stand
#     scripts/pakete_aktualisieren.sh starlette       # nur dieses Paket, etwa wegen einer Sicherheitslücke
#
# Braucht uv (https://docs.astral.sh/uv/). Die Liste gilt für alle Python-Versionen ab 3.11 und jeden Rechnertyp.
set -euo pipefail
cd "$(dirname "$0")/../bankpocket"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
grep -hv '^-c ' requirements.txt requirements-verschluesselung.txt > "$tmp/pakete.in"
cp requirements-versionen.txt "$tmp/versionen.txt" 2>/dev/null || true   # bisherige Versionen gelten weiter, wenn nichts anderes verlangt ist
if [ $# -gt 0 ]; then welche=(); for p in "$@"; do welche+=(--upgrade-package "$p"); done; else welche=(--upgrade); fi
uv pip compile -q --universal --python-version 3.11 --no-header --no-annotate "${welche[@]}" "$tmp/pakete.in" -o "$tmp/versionen.txt"
{ echo "# Genaue Versionen, geschrieben von scripts/pakete_aktualisieren.sh – nicht von Hand ändern"
  grep -v '^#' "$tmp/versionen.txt"; } > requirements-versionen.txt
git diff --stat -- requirements-versionen.txt
