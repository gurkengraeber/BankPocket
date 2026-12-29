"""Kassen: getrennte Bestände in einer Installation, jede mit eigener Datenbankdatei.

Die erste Kasse ist die Datenbank, die es schon immer gab (data/bankpocket.db). Weitere liegen in
data/kassen/<Nummer>/bankpocket.db. Konten, Regeln, Verträge und Abrufe der einen Kasse kann eine Abfrage in der
anderen gar nicht erreichen. Gemeinsam sind nur die Schlüsseldateien und die Einstellungen aus der Umgebung.

Noch legt die Oberfläche keine weiteren Kassen an, das kommt mit den Logins für mehrere Personen.
"""
from __future__ import annotations

import threading
from dataclasses import replace
from pathlib import Path
from typing import Callable

from .config import Settings
from .context import AppContext

ERSTE = 1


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
    """Alle SQLite-Datenbanken der Installation: Name in der Sicherung (relativ zu data/) → Datei. Leer, wenn die
    Datenbank kein SQLite ist oder noch keine angelegt wurde."""
    haupt = _haupt_datenbank(settings)
    if haupt is None or not haupt.exists():
        return {}
    return {"bankpocket.db": haupt,
            **{f"kassen/{nr}/bankpocket.db": p / "bankpocket.db" for nr, p in _weitere(settings).items()}}


class KasseUnklar(Exception):
    """Es gibt mehrere Kassen, aber die Anfrage nennt keine."""


class Kassen:
    """Alle geöffneten Kassen des laufenden Programms."""

    def __init__(self, settings: Settings, oeffnen: Callable[[int, Settings], AppContext]):
        self._settings, self._oeffnen = settings, oeffnen
        self._lock = threading.Lock()
        self._alle = {ERSTE: oeffnen(ERSTE, settings)}
        for nr, ordner in _weitere(settings).items():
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

    def waehlen(self, angabe: str | None) -> AppContext | None:
        """Die Kasse zur Angabe einer Anfrage (Kopfzeile X-Kasse), None wenn es sie nicht gibt. Ohne Angabe nur
        eindeutig, solange es eine einzige gibt – sonst landete eine Buchung still in der falschen."""
        if angabe is None:
            if len(self._alle) > 1:
                raise KasseUnklar
            return self.erste
        return self._alle.get(int(angabe)) if angabe.isascii() and angabe.isdecimal() and len(angabe) < 10 else None

    def anlegen(self) -> AppContext:
        if _haupt_datenbank(self._settings) is None:
            raise RuntimeError("Mehrere Kassen gibt es nur mit der SQLite-Datenbank.")
        with self._lock:
            wurzel = self._settings.data_dir / "kassen"
            wurzel.mkdir(mode=0o700, exist_ok=True)
            # auch Ordner ohne Datenbank zählen, damit nie eine neue Kasse in einem alten Ordner landet
            belegt = [int(p.name) for p in wurzel.iterdir() if p.name.isdecimal()]
            nr = max([ERSTE, *belegt]) + 1
            ordner = wurzel / str(nr)
            ordner.mkdir(mode=0o700)
            ctx = self._oeffnen(nr, self._einstellungen(ordner))
            self._alle = {**self._alle, nr: ctx}
            return ctx
