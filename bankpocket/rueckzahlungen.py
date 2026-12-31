"""Regelmäßige Rückzahlungen an einem Vertrag: Der Mitbewohner überweist jeden Monat seinen Teil der Miete.

Eine Regel hängt an einem Ausgaben-Vertrag und erkennt die Eingänge am Namen der Gegenpartei und an der Höhe. Andere
Beträge derselben Person (die geteilte Pizza) bleiben außen vor. Der Vertrag behält seinen vollen Betrag, der eigene Anteil
ist, was nach den laufenden Rückzahlungen übrig bleibt."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .contracts import AMOUNT_TOLERANCE, SCHWANKUNG_MAX, compute_status, detect_turnus, haendler_schluessel, naechster_termin
from .db import ContractRow, RueckzahlungRow, TransactionRow
from .models import monatsbetrag
from .waehrung import EURO

VORLAUF = timedelta(days=31)  # so lange vor der ersten Zahlung des Vertrags kann eine Rückzahlung schon dazugehören


def schluessel(t: TransactionRow) -> str:
    return haendler_schluessel(t.gegenpartei, t.verwendungszweck)[:200]


def regeln(s: Session, contract_id: int | None = None) -> list[RueckzahlungRow]:
    q = select(RueckzahlungRow).order_by(RueckzahlungRow.id)
    return list(s.scalars(q if contract_id is None else q.where(RueckzahlungRow.contract_id == contract_id)))


def _passt(r: RueckzahlungRow, betrag: Decimal, toleranz: Decimal = AMOUNT_TOLERANCE) -> bool:
    return abs(betrag - r.betrag) <= r.betrag * toleranz


def _zuordnen(t: TransactionRow, r: RueckzahlungRow, c: ContractRow) -> None:
    t.rueckzahlung, t.rueckzahlung_id, t.contract_id, t.kategorie = True, r.id, c.id, c.kategorie
    t.ausgeschlossen, t.ausschluss_id = False, None  # sie mindert den Vertrag, statt gar nicht zu zählen


def anwenden(s: Session) -> int:
    """Eingänge, die zu einer Regel passen, ihrem Vertrag zuordnen → Anzahl. Was der Nutzer an einer Buchung selbst
    entschieden hat (Vertrag, „Nicht berücksichtigen“), bleibt."""
    if not (alle := regeln(s)):
        return 0
    s.flush()
    vertraege = {c.id: c for c in s.scalars(select(ContractRow).where(ContractRow.entfernt.is_(False)))}
    erste = dict(s.execute(select(TransactionRow.contract_id, func.min(TransactionRow.buchungsdatum)).where(
        TransactionRow.contract_id.is_not(None), TransactionRow.betrag < 0).group_by(TransactionRow.contract_id)).all())
    je_person: dict[str, list[RueckzahlungRow]] = defaultdict(list)
    for r in alle:
        if r.contract_id in vertraege:
            je_person[r.schluessel].append(r)
    anzahl = 0
    for t in s.scalars(select(TransactionRow).where(
            TransactionRow.betrag > 0, TransactionRow.intern.is_(False), TransactionRow.rueckzahlung.is_(False),
            TransactionRow.vertrag_fix.is_(False), TransactionRow.waehrung == EURO)
            .order_by(TransactionRow.buchungsdatum, TransactionRow.id)):
        if t.ausgeschlossen and t.ausschluss_id is None:
            continue
        passend = [r for r in je_person.get(schluessel(t), []) if _passt(r, t.betrag)
                   and (r.contract_id not in erste or t.buchungsdatum >= erste[r.contract_id] - VORLAUF)]
        if passend:
            r = min(passend, key=lambda r: abs(t.betrag - r.betrag))
            _zuordnen(t, r, vertraege[r.contract_id])
            anzahl += 1
    s.flush()
    return anzahl


def status(r: RueckzahlungRow, heute: date) -> tuple[date | None, str, int]:
    """(nächster Termin, aktiv | ueberfaellig | inaktiv, Tage überfällig) wie bei Verträgen."""
    return compute_status(r.turnus, r.letzte, heute) if r.letzte else (None, "aktiv", 0)


def nachfuehren(s: Session, heute: date) -> None:
    """Höhe, Rhythmus und letzten Eingang jeder Regel aus ihren Buchungen bestimmen, dazu je Vertrag, was pro Zahlung
    zurückkommt. Bleibt eine Rückzahlung lange aus, zählt sie nicht mehr."""
    s.flush()
    buchungen: dict[int, list[TransactionRow]] = defaultdict(list)
    for t in s.scalars(select(TransactionRow).where(TransactionRow.rueckzahlung_id.is_not(None))
                       .order_by(TransactionRow.buchungsdatum, TransactionRow.id)):
        buchungen[t.rueckzahlung_id].append(t)
    summe: dict[int, Decimal] = defaultdict(Decimal)
    vertraege = {c.id: c for c in s.scalars(select(ContractRow))}
    for r in regeln(s):
        c = vertraege[r.contract_id]
        if zeilen := [t for t in buchungen[r.id] if t.contract_id == c.id]:
            r.betrag, r.letzte = zeilen[-1].betrag, zeilen[-1].buchungsdatum
            r.turnus = detect_turnus(sorted({t.buchungsdatum for t in zeilen})) or r.turnus
        if status(r, heute)[1] != "inaktiv":
            # zahlt er monatlich an einem Vertrag mit, der im Quartal abgeht, sind es drei Rückzahlungen je Zahlung
            summe[c.id] += monatsbetrag(r.betrag, r.turnus) / monatsbetrag(Decimal(1), c.turnus)
    for c in vertraege.values():
        c.rueckzahlung_erwartet = summe[c.id].quantize(Decimal("0.01")) if c.id in summe else Decimal(0)
    _einnahmen_ersetzen(s, vertraege.values(), [t for zeilen in buchungen.values() for t in zeilen])
    s.flush()


def _einnahmen_ersetzen(s: Session, vertraege, rueckzahlungen: list[TransactionRow]) -> None:
    """Ein selbst angelegter Einnahme-Vertrag, dessen Eingänge jetzt Rückzahlungen sind, zählte sonst daneben noch einmal.
    Er ruht, solange das so ist. Bei erkannten Verträgen erledigt das die Erkennung."""
    eigene = [c for c in vertraege if c.quelle == "manuell" and c.typ == "einnahme" and not c.entfernt]
    if not eigene:
        return
    from .contracts import muster
    from .service import _to_dataclass
    letzte: dict[str | None, date] = {}
    for t in rueckzahlungen:
        letzte[muster(_to_dataclass(t))] = t.buchungsdatum  # Reihenfolge je Regel nach Datum
    for c in eigene:
        ab = letzte.get(c.muster) if c.muster else None
        c.nicht_mehr_erkannt = ab is not None and not s.scalar(select(func.count()).select_from(TransactionRow).where(
            TransactionRow.contract_id == c.id, TransactionRow.buchungsdatum >= ab))


def anlegen(s: Session, c: ContractRow, t: TransactionRow) -> RueckzahlungRow:
    """Diese Buchung und alle künftigen wie sie gehören als Rückzahlung zum Vertrag. Danach sync_contracts aufrufen."""
    k = schluessel(t)
    # dieselbe Person mit ähnlichem Betrag: die Miete ist gestiegen, kein zweiter Posten
    r = next((r for r in regeln(s, c.id) if r.schluessel == k and _passt(r, t.betrag, SCHWANKUNG_MAX)), None)
    if r is None:
        r = RueckzahlungRow(contract_id=c.id, schluessel=k, name=(t.gegenpartei or t.verwendungszweck).strip()[:200],
                            betrag=t.betrag, turnus=c.turnus, letzte=t.buchungsdatum)
        s.add(r)
        s.flush()
    r.betrag = t.betrag
    _betrag_zuruecksetzen(s, c, t)
    _zuordnen(t, r, c)
    t.vertrag_fix = True
    for alt in s.scalars(select(TransactionRow).where(TransactionRow.contract_id == c.id, TransactionRow.rueckzahlung.is_(True),
                                                      TransactionRow.rueckzahlung_id.is_(None))):
        if schluessel(alt) == k and _passt(r, alt.betrag):  # früher einzeln eingetragen
            alt.rueckzahlung_id = r.id
    c.anteil_prozent = 100  # sonst ginge der Teil der anderen doppelt ab
    s.flush()
    return r


def _betrag_zuruecksetzen(s: Session, c: ContractRow, t: TransactionRow) -> None:
    """Steht am Vertrag schon der Betrag nach der Rückzahlung (einzeln eingetragen oder von Hand gesetzt), gilt wieder der
    volle. Sonst ginge sie doppelt ab."""
    letzte = s.scalar(select(TransactionRow).where(TransactionRow.contract_id == c.id, TransactionRow.betrag < 0)
                      .order_by(TransactionRow.buchungsdatum.desc(), TransactionRow.id.desc()).limit(1))
    if letzte is not None and abs(c.erwarteter_betrag - (letzte.betrag + t.betrag)) <= abs(letzte.betrag) * Decimal("0.02"):
        c.erwarteter_betrag, c.betrag_fix = letzte.betrag, False
        c.betrag_gestiegen, c.vorheriger_betrag = False, None


def loesen(t: TransactionRow) -> None:
    """Der Nutzer entscheidet über diese Buchung anders: Die Regel lässt sie künftig in Ruhe."""
    if t.rueckzahlung_id is not None:
        t.rueckzahlung_id, t.vertrag_fix = None, True


def loeschen(s: Session, r: RueckzahlungRow) -> None:
    """Künftige Eingänge zählen wieder als Einnahme. Was schon zugeordnet ist, bleibt eine Rückzahlung."""
    s.execute(update(TransactionRow).where(TransactionRow.rueckzahlung_id == r.id).values(rueckzahlung_id=None, vertrag_fix=True))
    s.delete(r)
    s.flush()


def vertrag_loeschen(s: Session, contract_id: int) -> None:
    ids = select(RueckzahlungRow.id).where(RueckzahlungRow.contract_id == contract_id)
    s.execute(update(TransactionRow).where(TransactionRow.rueckzahlung_id.in_(ids)).values(rueckzahlung_id=None),
              execution_options={"synchronize_session": False})
    s.execute(delete(RueckzahlungRow).where(RueckzahlungRow.contract_id == contract_id))


def mitnehmen(q: Session, z: Session, rows: list[TransactionRow], vertraege: dict[int, int]) -> dict[int, int]:
    """Umzug in eine andere Kasse: Regeln, zu denen diese Buchungen gehören → alte Nummer zu neuer."""
    gebraucht, nummern = {r.rueckzahlung_id for r in rows if r.rueckzahlung_id}, {}
    for r in regeln(q):
        if r.id not in gebraucht or r.contract_id not in vertraege:
            continue
        ziel = vertraege[r.contract_id]
        dort = next((x for x in regeln(z, ziel) if x.schluessel == r.schluessel and _passt(x, r.betrag, SCHWANKUNG_MAX)), None)
        if dort is None:
            dort = RueckzahlungRow(contract_id=ziel, schluessel=r.schluessel, name=r.name, betrag=r.betrag, turnus=r.turnus,
                                   letzte=r.letzte)
            z.add(dort)
            z.flush()
        nummern[r.id] = dort.id
    return nummern


def offen(r: RueckzahlungRow, heute: date, bis: date) -> list[date]:
    """Termine bis vor `bis`, an denen die Rückzahlung noch erwartet wird. Eine ausgebliebene zählt nicht dazu."""
    if r.letzte is None or status(r, heute)[1] == "inaktiv":
        return []
    termine, k = [], 1
    while (d := naechster_termin(r.letzte, r.turnus, k)) < bis:
        if d >= heute:
            termine.append(d)
        k += 1
    return termine


def out(r: RueckzahlungRow, heute: date) -> dict:
    naechste, stand, tage = status(r, heute)
    return {"id": r.id, "name": r.name, "betrag": r.betrag, "turnus": r.turnus, "letzte": r.letzte, "naechste": naechste,
            "status": stand, "tage_ueberfaellig": tage}
