"""Selbst gewählte Logos, je Vertrag (ContractRow.logo) oder je Händler (HaendlerLogo).

Gewählt ist eine bekannte Adresse aus logos.py, KEINS für das Symbol der Kategorie oder „bild-…“ für ein eigenes Bild.
Die Bilder liegen in der zentralen Datei (LogoBild), damit sie mit gesichert und mit verschlüsselt werden.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from .contracts import haendler_schluessel
from .db import ContractRow, HaendlerLogo, TransactionRow
from .logos import NICHTSSAGEND, domain_fuer

KEINS = "keins"
BILD = "bild-"  # dahinter steht die Kennung des Bildes


def _gewaehlt(s: Session | None) -> tuple[dict[str, str], dict[int, str]]:
    """Eigene Logos je Händler und je Vertrag – einmal je Sitzung gelesen, Listen fragen für jede Zeile."""
    if s is None:
        return {}, {}
    if "logos" not in s.info:
        s.info["logos"] = (
            {k: w for k, w in s.execute(select(HaendlerLogo.schluessel, HaendlerLogo.logo))},
            {k: w for k, w in s.execute(select(ContractRow.id, ContractRow.logo).where(ContractRow.logo != ""))})
    return s.info["logos"]


def wahl_fuer_buchung(t: TransactionRow) -> str:
    """Was für den Händler festgelegt ist, sonst für den zugehörigen Vertrag. Leer: automatisch."""
    haendler, vertraege = _gewaehlt(object_session(t))
    if not haendler and not vertraege:
        return ""
    return haendler.get(haendler_schluessel(t.gegenpartei, t.verwendungszweck)) or vertraege.get(t.contract_id, "")


def wahl_fuer_vertrag(c: ContractRow) -> str:
    return c.logo or _gewaehlt(object_session(c))[0].get(haendler_schluessel(c.name), "")


def anzeigen(wahl: str, name: str) -> str | None:
    """Womit die Oberfläche das Logo lädt; None: das Symbol der Kategorie."""
    if wahl:
        return None if wahl == KEINS else wahl
    domain = domain_fuer(name)
    return None if domain in NICHTSSAGEND else domain


def benutzte_bilder(s: Session) -> set[str]:
    return {x.removeprefix(BILD) for spalte in (ContractRow.logo, HaendlerLogo.logo)
            for x in s.scalars(select(spalte).where(spalte.startswith(BILD)))}
