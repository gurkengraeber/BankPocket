"""Buchungen eines Kontos in eine andere Kasse, also in eine andere Datenbankdatei, übernehmen.

Zwei Dateien lassen sich nicht in einem Schritt ändern. Darum wird erst vollständig kopiert und gespeichert, dann
nachgezählt und erst danach an der alten Stelle gelöscht (teilen.py). Bricht es dazwischen ab, sind die Buchungen
höchstens doppelt da, nie weg: Ein zweiter Anlauf erkennt die schon kopierten und räumt auf.
"""
from __future__ import annotations

import json
from collections import Counter

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import ausschluss, rueckzahlungen
from .contracts import BEITRAG, haendler_schluessel
from .db import (Account, AusschlussRow, Balance, Bereich, ContractRow, HaendlerLogo, Holding, KategorieRow, KiKategorieRow,
                 Notice, Price, RegelRow, TransactionRow)
from .service import kurse_ergaenzen, markiere_interne_umbuchungen, sync_contracts, umzug_hash, umzug_merken

# Nur in der eigenen Datenbank gültig: Nummern anderer Zeilen
_NICHT_KOPIEREN = {"id", "account_id", "contract_id", "gegenbuchung_id", "paar_nein", "hash", "ausschluss_id",
                   "rueckzahlung_id", "doppelt_id"}
_VERTRAGSDATEN = ("art", "frist_wert", "frist_einheit", "laufzeit_bis", "verlaengerung_monate", "vertragsnummer", "notiz",
                  "gekuendigt_zum", "verwaltet_ueber", "verwaltet_name", "versichert", "selbstbeteiligung", "kontakt",
                  "kuendigen", "folge_abgelehnt", "turnus_abgelehnt", "logo")


def _felder(zeile, ohne: set[str]) -> dict:
    return {c.key: getattr(zeile, c.key) for c in zeile.__table__.columns if c.key not in ohne}


def _buchungen(s: Session, konto: int) -> list[TransactionRow]:
    return list(s.scalars(select(TransactionRow).where(TransactionRow.account_id == konto).order_by(TransactionRow.id)))


def _entschieden(c: ContractRow) -> bool:
    return bool(c.gilt or c.bearbeitet or c.entfernt)


def _paare(rows: list[TransactionRow], dort: list[TransactionRow], konto: int) -> dict[int, TransactionRow]:
    """Buchung → dieselbe Buchung am Ziel, wo es sie schon gibt: von einem früheren Umzug, sonst mit gleichem Text,
    sonst mit gleichem Datum und Betrag. Es ist dasselbe Bankkonto, jede vorhandene entspricht höchstens einer."""
    paare: dict[int, TransactionRow] = {}
    frei = {r.id: r for r in dort}
    for kennung in (lambda r, da: r.hash if da else umzug_hash(konto, r.hash),
                    lambda r, da: (r.buchungsdatum, r.betrag, r.waehrung, r.gegenpartei, r.verwendungszweck),
                    lambda r, da: (r.buchungsdatum, r.betrag, r.waehrung)):
        nach: dict = {}
        for r in frei.values():
            nach.setdefault(kennung(r, True), []).append(r)
        for r in rows:
            if r.id not in paare and (treffer := nach.get(kennung(r, False))):
                paare[r.id] = treffer.pop(0)
                del frei[paare[r.id].id]
    return paare


def _einordnung_mitnehmen(q: Session, z: Session, rows: list[TransactionRow], vertraege: list[ContractRow], regeln: bool) -> None:
    """Eigene Kategorien, die diese Buchungen brauchen. Mit regeln auch die Regeln und KI-Ergebnisse, die auf sie
    zutreffen – ohne sie wären die Buchungen am Ziel anders eingeordnet. Was es dort schon gibt, bleibt."""
    namen = {x.kategorie for x in (*rows, *vertraege) if x.kategorie}
    if regeln:
        texte = {("einnahme" if r.betrag > 0 else "ausgabe", f"{r.gegenpartei} {r.verwendungszweck} {r.buchungstext}".lower())
                 for r in rows}
        da = {(r.stichwort.lower(), r.typ) for r in z.scalars(select(RegelRow))}
        for r in q.scalars(select(RegelRow).order_by(RegelRow.id)):
            wort = r.stichwort.lower()
            if (wort, r.typ) not in da and any(typ == r.typ and wort in text for typ, text in texte):
                z.add(RegelRow(**_felder(r, {"id"})))
                da.add((wort, r.typ))
                namen.add(r.kategorie)
        schluessel = {ausschluss.schluessel(r) for r in rows}
        vorhanden = {(a.typ, a.schluessel, a.betrag) for a in ausschluss.regeln(z)}
        z.add_all(AusschlussRow(**_felder(a, {"id"})) for a in ausschluss.regeln(q)
                  if (a.typ, a.schluessel) in schluessel and (a.typ, a.schluessel, a.betrag) not in vorhanden)
        haendler = {("einnahme" if r.betrag > 0 else "ausgabe", haendler_schluessel(r.gegenpartei, r.verwendungszweck))
                    for r in rows}
        for k in q.scalars(select(KiKategorieRow)):
            if (k.typ, k.schluessel) in haendler and z.get(KiKategorieRow, (k.typ, k.schluessel)) is None:
                z.add(KiKategorieRow(**_felder(k, set())))
                namen.add(k.kategorie)
        schluessel = {k for _, k in haendler}
        for x in q.scalars(select(HaendlerLogo)):
            if x.schluessel in schluessel and z.get(HaendlerLogo, x.schluessel) is None:
                z.add(HaendlerLogo(**_felder(x, set())))
    eigene = {k.name: k for k in q.scalars(select(KategorieRow))}
    namen |= {eigene[n].ober for n in namen if n in eigene}
    for n in sorted(namen & set(eigene)):
        if z.get(KategorieRow, n) is None:
            z.add(KategorieRow(**_felder(eigene[n], set())))
    z.flush()


def _vertraege_mitnehmen(q: Session, z: Session, rows: list[TransactionRow], paare: dict[int, TransactionRow]) -> dict[int, int]:
    """Verträge der Buchungen anlegen oder denselben am Ziel finden → alte Nummer zu neuer. Entscheidungen am Ziel
    gehen vor, fehlende Angaben werden ergänzt."""
    nummern: dict[int, int] = {}
    ids = {r.contract_id for r in rows if r.contract_id}
    for c in q.scalars(select(ContractRow).where(ContractRow.id.in_(ids)).order_by(ContractRow.id)):
        gleich = ([ContractRow.schluessel == c.schluessel] if c.schluessel else
                  [ContractRow.schluessel.is_(None), ContractRow.name == c.name, ContractRow.muster.is_(c.muster)
                   if c.muster is None else ContractRow.muster == c.muster])
        dort = z.scalar(select(ContractRow).where(*gleich).limit(1))
        if dort is None:  # dieselben Zahlungen können dort unter einem anderen Schlüssel erkannt sein
            zaehler = Counter(paare[r.id].contract_id for r in rows if r.contract_id == c.id and r.id in paare
                              and paare[r.id].contract_id and paare[r.id].contract_id not in nummern.values())
            dort = z.get(ContractRow, zaehler.most_common(1)[0][0]) if zaehler else None
        if dort is None:
            dort = ContractRow(**_felder(c, {"id"}))
            z.add(dort)
        elif _entschieden(c) and not _entschieden(dort):
            for feld, wert in _felder(c, {"id", "schluessel"}).items():
                setattr(dort, feld, wert)
            dort.schluessel = c.schluessel
        else:
            for feld in _VERTRAGSDATEN:
                if not getattr(dort, feld) and getattr(c, feld):
                    setattr(dort, feld, getattr(c, feld))
        z.flush()
        nummern[c.id] = dort.id
    return nummern


def _ergaenzen(dort: TransactionRow, r: TransactionRow, vertrag: int | None) -> None:
    """Die Buchung gibt es am Ziel schon: ergänzen, was nur die andere weiß."""
    dort.kategorie = dort.kategorie or (None if r.kategorie == BEITRAG else r.kategorie)
    dort.notiz = "\n".join(dict.fromkeys(filter(None, (dort.notiz, r.notiz))))
    dort.tags = ",".join(dict.fromkeys(t.strip() for t in f"{dort.tags},{r.tags}".split(",") if t.strip()))
    dort.steuer = dort.steuer or r.steuer
    dort.ausgeschlossen |= r.ausgeschlossen
    dort.rueckzahlung |= r.rueckzahlung
    dort.gesehen |= r.gesehen
    if not dort.vertrag_fix and (r.vertrag_fix or vertrag):
        dort.contract_id, dort.vertrag_fix = vertrag, r.vertrag_fix


def kopieren(q: Session, quelle: Account, z: Session, ziel: Account, heute, regeln: bool) -> dict[int, str]:
    """Buchungen, Verträge, Stände und Positionen von quelle nach ziel kopieren → alte Buchungsnummer zu Kennung am
    Ziel. Läuft innerhalb der Kasse des Ziels (AppContext.aktiv), committet nicht und ändert q nicht."""
    from . import ki
    from .routes.kategorien import regeln_laden
    rows, dort = _buchungen(q, quelle.id), _buchungen(z, ziel.id)
    paare = _paare(rows, dort, ziel.id)
    eigene_ibans = {i for i in q.scalars(select(Account.iban)) if i}
    ibans_dort = {i for i in z.scalars(select(Account.iban)) if i}
    vertraege = list(q.scalars(select(ContractRow).where(ContractRow.id.in_({r.contract_id for r in rows if r.contract_id}))))
    _einordnung_mitnehmen(q, z, rows, vertraege, regeln)
    if regeln:
        regeln_laden(z)
        ki.laden(z)
    nummern = _vertraege_mitnehmen(q, z, rows, paare)
    regel_nummern = rueckzahlungen.mitnehmen(q, z, rows, nummern)
    # Hier meldet die Quelle selbst, was eine Umbuchung ist (Kartenausgleich, Einzahlung): so bleibt es
    quelle_weiss_es = quelle.typ == "kreditkarte" or quelle.quelle in ("paypal", "trade_republic")
    kennungen = {}
    kopien: dict[int, TransactionRow] = {}
    ausschluesse = ausschluss.regeln(z)
    for r in rows:
        vertrag = nummern.get(r.contract_id)
        if (da := paare.get(r.id)) is not None:
            _ergaenzen(da, r, vertrag)
            if da.rueckzahlung and da.contract_id == vertrag:
                da.rueckzahlung_id = da.rueckzahlung_id or regel_nummern.get(r.rueckzahlung_id)
            kennungen[r.id] = da.hash
            continue
        t = TransactionRow(**_felder(r, _NICHT_KOPIEREN), account_id=ziel.id, contract_id=vertrag, hash=umzug_hash(ziel.id, r.hash),
                           rueckzahlung_id=regel_nummern.get(r.rueckzahlung_id))
        # Umbuchung nur, weil die andere Seite in derselben Kasse lag: das entscheidet sich am Ziel neu
        if t.intern and (t.intern_name or r.iban_gegenpartei in eigene_ibans or (r.gegenbuchung_id and not quelle_weiss_es)):
            t.intern = t.intern_fix = t.intern_name = False
        if t.kategorie == BEITRAG and r.iban_gegenpartei in ibans_dort:
            t.kategorie = None
        if r.ausschluss_id and (regel := ausschluss.passende(t, ausschluesse)):
            t.ausschluss_id = regel.id
        z.add(t)
        kennungen[r.id] = t.hash
        kopien[r.id] = t
    umzug_merken(quelle, ziel)
    z.flush()
    for r in rows:  # offene Fragen „Doppelte Buchung?“ mitnehmen
        if r.id in kopien and r.doppelt_id in kopien:
            kopien[r.id].doppelt_id = kopien[r.doppelt_id].id

    staende = set(z.scalars(select(Balance.datum).where(Balance.account_id == ziel.id)))
    z.add_all(Balance(account_id=ziel.id, datum=b.datum, saldo=b.saldo)
              for b in q.scalars(select(Balance).where(Balance.account_id == quelle.id)) if b.datum not in staende)
    tage = set(z.scalars(select(Holding.datum).where(Holding.account_id == ziel.id)))
    positionen = list(q.scalars(select(Holding).where(Holding.account_id == quelle.id)))
    z.add_all(Holding(account_id=ziel.id, **_felder(h, {"id", "account_id"})) for h in positionen if h.datum not in tage)
    for symbol in sorted({h.symbol for h in positionen}):
        kurse_ergaenzen(z, symbol, q.execute(select(Price.datum, Price.kurs).where(Price.symbol == symbol)).all())

    # Was als Vertrag abgelehnt wurde, soll am Ziel nicht wieder vorgeschlagen werden
    da = set(z.scalars(select(ContractRow.schluessel)))
    abgelehnt = [ContractRow(**{**_felder(c, {"id"}), "nicht_mehr_erkannt": False}) for c in q.scalars(
        select(ContractRow).where(ContractRow.entfernt, ContractRow.schluessel.is_not(None))) if c.schluessel not in da]
    z.add_all(abgelehnt)
    markiere_interne_umbuchungen(z)
    z.flush()
    sync_contracts(z, heute)
    for c in abgelehnt:
        if c.nicht_mehr_erkannt:  # betraf andere Konten
            z.delete(c)
    z.flush()
    return kennungen


def vollstaendig(z: Session, ziel: int, kennungen: dict[int, str]) -> bool:
    """Steht jede Buchung am Ziel? In einer frischen Sitzung nach dem Commit geprüft, bevor gelöscht wird."""
    da = set(z.scalars(select(TransactionRow.hash).where(TransactionRow.account_id == ziel)))
    return len(set(kennungen.values())) == len(kennungen) and set(kennungen.values()) <= da


def vertraege_entfernen(s: Session, konto: int) -> None:
    """Verträge löschen, die nur aus Buchungen dieses Kontos bestehen, samt Hinweisen und Zuordnung zu Bereichen."""
    zahlt = select(TransactionRow.contract_id).where(TransactionRow.contract_id.is_not(None))
    ids = set(s.scalars(zahlt.where(TransactionRow.account_id == konto))) - set(
        s.scalars(zahlt.where(TransactionRow.account_id != konto)))
    if not ids:
        return
    s.execute(delete(Notice).where(Notice.link.in_([f"#/vertrag/{i}" for i in ids])))
    for b in s.scalars(select(Bereich)):
        try:
            b.vertraege = json.dumps([i for i in json.loads(b.vertraege or "[]") if i not in ids])
        except ValueError:
            continue
    s.flush()
    s.execute(delete(ContractRow).where(ContractRow.id.in_(ids)), execution_options={"synchronize_session": False})
    s.expire_all()


def anzahl(s: Session, konto: int) -> int:
    return s.scalar(select(func.count()).select_from(TransactionRow).where(TransactionRow.account_id == konto))
