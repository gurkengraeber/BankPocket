"""Währungen: BankPocket rechnet nur in Euro und rechnet nichts um. Beträge in anderen Währungen werden angezeigt, zählen
aber in keiner Summe und keiner Auswertung mit – 100 US-Dollar sind nicht 100 Euro."""
from __future__ import annotations

import json
import re

from sqlalchemy import func, select, update
from sqlalchemy.engine import Engine

EURO = "EUR"
_ZEICHEN = {"€": "EUR", "EURO": "EUR", "$": "USD", "US$": "USD", "£": "GBP"}
_KUERZEL = re.compile(r"[A-Z]{3,5}")  # auch Krypto-Kürzel
SPALTEN = ("währung", "waehrung", "currency")
BETRAG_IN_EURO = ("betrag (eur)", "amount (eur)")  # diese Spalten gehen vor, die Währungsspalte meint dann etwas anderes

_BETRAG_FRUEHER = ("betrag", "betrag (eur)", "umsatz", "amount (eur)", "amount")


def kuerzel(text) -> str | None:
    """„usd“, „$“ → „USD“. None, wenn es keine Währung ist."""
    t = str(text or "").strip().upper()
    t = _ZEICHEN.get(t, t)
    return t if _KUERZEL.fullmatch(t) else None


def aus_csv(spalten: dict[str, str]) -> str | None:
    """Währung einer CSV-Zeile {Spaltenname klein: Inhalt}."""
    if any(spalten.get(s) for s in BETRAG_IN_EURO):
        return EURO
    return next((w for s in SPALTEN if (w := kuerzel(spalten.get(s)))), None)


def aus_rohdaten(roh: str) -> str | None:
    """Währung aus der gespeicherten Originalzeile – für Buchungen von früher, als sie nicht festgehalten wurde."""
    try:
        d = json.loads(roh or "null")
        if isinstance(d, list):
            spalten: dict[str, str] = {}
            for name, wert in d:  # bei doppelten Spalten zählt die erste, wie beim Import
                spalten.setdefault(str(name).strip().lower(), wert)
            # Früher ging „Betrag“ vor „Betrag (EUR)“: Gespeichert ist der Betrag aus der ersten gefüllten Spalte
            betrag = next((s for s in _BETRAG_FRUEHER if spalten.get(s)), "")
            return aus_csv(spalten if betrag in BETRAG_IN_EURO else {s: w for s, w in spalten.items() if s not in BETRAG_IN_EURO})
        betrag = d.get("transaction_amount") if isinstance(d, dict) else None  # Enable Banking
        return kuerzel(betrag.get("currency")) if isinstance(betrag, dict) else None
    except (ValueError, TypeError):
        return None


def nachtragen(engine: Engine) -> None:
    """Buchungen von vor dem Update haben noch keine Währung: aus der Originalzeile holen, sonst gilt die des Kontos."""
    from .db import Account, TransactionRow
    ohne = TransactionRow.waehrung.is_(None)
    with engine.connect() as conn:  # erst nur lesen: Ein Schreibzugriff müsste auf einen laufenden Abruf warten
        if conn.scalar(select(TransactionRow.id).where(ohne).limit(1)) is None:
            return
        konten = dict(conn.execute(select(Account.id, Account.waehrung)).all())
        anders: dict[str, list[int]] = {}
        for nr, konto, roh in conn.execute(select(TransactionRow.id, TransactionRow.account_id, TransactionRow.rohdaten).where(
                ohne, func.length(TransactionRow.rohdaten) > 2)):
            if (w := aus_rohdaten(roh)) and w != kuerzel(konten.get(konto)):
                anders.setdefault(w, []).append(nr)
    with engine.begin() as conn:
        for w, nummern in anders.items():
            for i in range(0, len(nummern), 500):
                conn.execute(update(TransactionRow).where(TransactionRow.id.in_(nummern[i:i + 500])).values(waehrung=w))
        des_kontos = select(func.coalesce(func.nullif(Account.waehrung, ""), EURO)).where(
            Account.id == TransactionRow.account_id).scalar_subquery()
        conn.execute(update(TransactionRow).where(ohne).values(waehrung=func.coalesce(des_kontos, EURO)))
        # CSV-Konten galten immer als Euro-Konten. Steht darin nur eine andere Währung, ist es die des Kontos.
        for konto in conn.scalars(select(Account.id).where(Account.connection_id.is_(None), Account.quelle != "manuell",
                                                           Account.waehrung == EURO, Account.typ != "depot")).all():
            arten = conn.scalars(select(TransactionRow.waehrung).where(TransactionRow.account_id == konto).distinct()).all()
            if len(arten) == 1 and arten[0] != EURO:
                conn.execute(update(Account).where(Account.id == konto).values(waehrung=arten[0]))
