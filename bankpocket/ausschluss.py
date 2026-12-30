"""Regeln „künftig nicht berücksichtigen“: Buchungen derselben Gegenpartei zählen von selbst nirgends mit, etwa der
Mietanteil, den ein Mitbewohner jeden Monat überweist.

Eine Regel wirkt einmal, wenn sie angelegt wird oder eine Buchung neu dazukommt. Was der Nutzer danach an einer
einzelnen Buchung umstellt, bleibt so."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .contracts import haendler_schluessel
from .db import AusschlussRow, TransactionRow


def schluessel(t: TransactionRow) -> tuple[str, str]:
    return "einnahme" if t.betrag > 0 else "ausgabe", haendler_schluessel(t.gegenpartei, t.verwendungszweck)[:200]


def regeln(s: Session) -> list[AusschlussRow]:
    return list(s.scalars(select(AusschlussRow).order_by(AusschlussRow.name, AusschlussRow.id)))


def passende(t: TransactionRow, alle: Iterable[AusschlussRow]) -> AusschlussRow | None:
    if not alle:
        return None
    k = schluessel(t)
    return next((r for r in alle if (r.typ, r.schluessel) == k and (r.betrag is None or r.betrag == abs(t.betrag))), None)


def anwenden(rows: Iterable[TransactionRow], alle: list[AusschlussRow]) -> list[TransactionRow]:
    """Buchungen, auf die eine Regel passt, aus der Rechnung nehmen → die geänderten. Als Rückzahlung markierte
    mindern bewusst eine Ausgabe und bleiben."""
    geaendert = []
    for t in rows:
        if not t.ausgeschlossen and not t.rueckzahlung and (r := passende(t, alle)):
            t.ausgeschlossen, t.ausschluss_id = True, r.id
            geaendert.append(t)
    return geaendert


def loeschen(s: Session, r: AusschlussRow) -> int:
    """Regel entfernen. Was nur ihretwegen nicht zählte, zählt wieder → Anzahl."""
    betroffen = list(s.scalars(select(TransactionRow).where(TransactionRow.ausschluss_id == r.id)))
    for t in betroffen:
        t.ausgeschlossen, t.ausschluss_id = False, None
    s.delete(r)
    s.flush()
    return len(betroffen) - len(anwenden(betroffen, regeln(s)))  # eine andere Regel kann weiter passen


def vertraege(s: Session) -> set[int]:
    """Verträge, deren jüngste Zahlung wegen einer Regel nicht zählt. Auch die nächste wird nicht zählen, also gehören
    sie in keine Summe und keine Vorschau."""
    if not (alle := regeln(s)):
        return set()
    letzte = {t.contract_id: t for t in s.scalars(select(TransactionRow).where(TransactionRow.contract_id.is_not(None),
                                                                                    TransactionRow.rueckzahlung.is_(False))
                                                  .order_by(TransactionRow.buchungsdatum, TransactionRow.id))}
    return {cid for cid, t in letzte.items() if t.ausgeschlossen and passende(t, alle)}
