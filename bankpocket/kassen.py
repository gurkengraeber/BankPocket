"""Kassen: getrennte Bestände in einer Installation, jede mit eigener Datenbankdatei.

Die erste Kasse ist die Datenbank, die es schon immer gab (data/bankpocket.db). Weitere liegen in
data/kassen/<Nummer>/bankpocket.db. Konten, Regeln, Verträge und Abrufe der einen Kasse kann eine Abfrage in der
anderen gar nicht erreichen. Gemeinsam sind nur die Schlüsseldateien und die Einstellungen aus der Umgebung.

Wer welche Kasse sieht, steht in der zentralen Datenbank (personen.py).
"""
from __future__ import annotations

import logging
import threading
from dataclasses import replace
from pathlib import Path
from typing import Callable, Collection

from .config import Settings
from .context import AppContext
from .personen import DATEI as ZENTRALE

log = logging.getLogger(__name__)
ERSTE = 1
STILLGELEGT = ".entfernt"  # Endung des Ordners einer Kasse, die niemand mehr sieht


def _haupt_datenbank(settings: Settings) -> Path | None:
    url = settings.db_url or ""
    return Path(url.removeprefix("sqlite:///")) if url.startswith("sqlite:///") else None


def _weitere(settings: Settings) -> dict[int, Path]:
    """Nummer → Ordner aller Kassen neben der ersten."""
    ordner = settings.data_dir / "kassen"
    if not ordner.is_dir():
        return {}
    gefunden = {int(p.name): p for p in ordner.iterdir() if p.name.isdecimal() and (p / "bankpocket.db").is_file()}
    return {nr: gefunden[nr] for nr in sorted(gefunden) if nr > ERSTE}


def datenbanken(settings: Settings) -> dict[str, Path]:
    """Die SQLite-Datenbanken aller Kassen: Name in der Sicherung (relativ zu data/) → Datei. Leer, wenn die
    Datenbank kein SQLite ist oder noch keine angelegt wurde."""
    haupt = _haupt_datenbank(settings)
    if haupt is None or not haupt.exists():
        return {}
    return {"bankpocket.db": haupt,
            **{f"kassen/{nr}/bankpocket.db": p / "bankpocket.db" for nr, p in _weitere(settings).items()}}


def alle_dateien(settings: Settings) -> dict[str, Path]:
    """Wie datenbanken, dazu die zentrale Datei und stillgelegte Kassen – alles, was verschlüsselt gehört."""
    dbs = datenbanken(settings)
    zentrale = settings.data_dir / ZENTRALE
    if dbs and zentrale.is_file():
        dbs[ZENTRALE] = zentrale
    for p in sorted((settings.data_dir / "kassen").glob(f"*{STILLGELEGT}/bankpocket.db")):
        dbs[f"kassen/{p.parent.name}/bankpocket.db"] = p
    return dbs


class KasseUnklar(Exception):
    """Es gibt mehrere Kassen, aber die Anfrage nennt keine."""


class Kassen:
    """Alle geöffneten Kassen des laufenden Programms."""

    def __init__(self, settings: Settings, oeffnen: Callable[[int, Settings], AppContext],
                 belegt: Collection[int]):
        """belegt: Nummern der Kassen, die jemand sieht. Andere bleiben zu, damit für sie niemand Banken abruft."""
        self._settings, self._oeffnen = settings, oeffnen
        self._lock = threading.Lock()
        self._alle = {ERSTE: oeffnen(ERSTE, settings)}
        for nr, ordner in _weitere(settings).items():
            if nr not in belegt:
                log.warning("Kasse %s hat kein Mitglied und bleibt geschlossen", nr)
                continue
            self._alle[nr] = oeffnen(nr, self._einstellungen(ordner))

    def _einstellungen(self, ordner: Path) -> Settings:
        # key_file bleibt die der Installation: eine Schlüsseldatei für alle Kassen, auch außerhalb von data/
        return replace(self._settings, data_dir=ordner, db_url=None)

    @property
    def erste(self) -> AppContext:
        return self._alle[ERSTE]

    def alle(self) -> list[AppContext]:
        return list(self._alle.values())

    def finden(self, nr: int) -> AppContext | None:
        return self._alle.get(nr)

    def waehlen(self, angabe: str | None, erlaubt: Collection[int]) -> AppContext | None:
        """Die Kasse zur Angabe einer Anfrage (Kopfzeile X-Kasse). None, wenn es sie nicht gibt oder die Person sie
        nicht sehen darf (erlaubt) – von außen nicht zu unterscheiden. Ohne Angabe nur eindeutig, solange die Person
        eine einzige hat, sonst landete eine Buchung still in der falschen."""
        if angabe is None:
            if len(erlaubt) > 1:
                raise KasseUnklar
            nr = next(iter(erlaubt), None)
        else:
            nr = int(angabe) if angabe.isascii() and angabe.isdecimal() and len(angabe) < 10 else None
        return self._alle.get(nr) if nr in erlaubt else None

    def anlegen(self) -> AppContext:
        if _haupt_datenbank(self._settings) is None:
            raise RuntimeError("Mehrere Kassen gibt es nur mit der SQLite-Datenbank.")
        with self._lock:
            wurzel = self._settings.data_dir / "kassen"
            wurzel.mkdir(mode=0o700, exist_ok=True)
            # auch Ordner ohne Datenbank zählen, damit nie eine neue Kasse in einem alten Ordner landet
            namen = [p.name.removesuffix(STILLGELEGT) for p in wurzel.iterdir()]
            belegt = [int(n) for n in namen if n.isdecimal()]
            nr = max([ERSTE, *belegt]) + 1
            ordner = wurzel / str(nr)
            ordner.mkdir(mode=0o700)
            ctx = self._oeffnen(nr, self._einstellungen(ordner))
            self._alle = {**self._alle, nr: ctx}
            return ctx

    def stilllegen(self, nr: int) -> None:
        """Kasse schließen, die niemand mehr sieht: keine Abrufe mehr, nicht mehr in neuen Sicherungen. Gelöscht wird
        nichts, der Ordner heißt danach data/kassen/<Nummer>.entfernt."""
        with self._lock:
            ctx = self._alle.get(nr)
            if ctx is None or nr == ERSTE:
                return
            self._alle = {n: c for n, c in self._alle.items() if n != nr}
        for conn_id in ctx.manager.laufende():
            ctx.manager.abbrechen(conn_id)
        ctx.manager.warte_auf_ende(5)
        with ctx.manager.schreiben:  # eine Lieferung aus einer anderen Kasse erst fertig werden lassen
            ctx.manager.geschlossen = True
            ctx.session_factory.kw["bind"].dispose()
            ordner = ctx.settings.data_dir
            ordner.rename(ordner.with_name(ordner.name + STILLGELEGT))
