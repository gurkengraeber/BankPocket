"""Geschäftslogik zwischen Import, Erkennung und Datenbank."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, aliased

from . import ausschluss, lernen, rueckzahlungen
from .abgleich import SICHER, Merkmale, beleg, eigene_ibans, tagesgruppen, vertraeglich, zuordnen
from .contracts import (BEITRAG, FALLBACK, KEINE_IBAN, PRICE_CHANGE_THRESHOLD, SCHWANKENDE_ERTRAEGE, SCHWANKUNG_MAX, TURNI,
                        aehnlichkeit, compute_status, add_months, detect_contracts, haendler_schluessel, juengster_rhythmus, muster,
                        kasse_aktiv, naechster_termin, paypal_merchant, zuordnung)
from .db import Account, Balance, ContractRow, Holding, Price, TransactionRow, kv_get
from .models import Transaction
from .waehrung import EURO, kuerzel

GRUPPE_FUER_TYP = {
    "giro": "Tägliche Konten", "kreditkarte": "Tägliche Konten",
    "spar": "Sparkonten", "depot": "Sparkonten",
    "krypto": "Crypto", "virtuell": "Virtuell",
}
TURNUS_TEXT = {"woechentlich": "pro Woche", "zweiwoechentlich": "alle zwei Wochen", "vierwoechentlich": "alle vier Wochen",
               "halbmonatlich": "zweimal im Monat", "monatlich": "monatlich", "zweimonatlich": "alle zwei Monate", "quartalsweise": "pro Quartal",
               "halbjaehrlich": "halbjährlich", "jaehrlich": "jährlich"}


def euro(betrag: Decimal) -> str:
    return f"{betrag:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def transaction_hash(account_id: int, t: Transaction, occurrence: int | str) -> str:
    """Gleiche Buchungen (z. B. zwei Kaffees am selben Tag) werden über den Zähler unterschieden.
    Überlappende Abrufe/Exporte liefern dieselben Hashes und werden so nicht doppelt gespeichert."""
    key = f"{account_id}|{t.buchungsdatum}|{t.betrag}|{t.gegenpartei}|{t.verwendungszweck}|{occurrence}"
    return hashlib.sha256(key.encode()).hexdigest()


def _extern_hash(account_id: int, extern_id: str) -> str:
    return hashlib.sha256(f"{account_id}|extern|{extern_id}".encode()).hexdigest()


def umzug_hash(account_id: int, bisher: str) -> str:
    """Kennung einer Buchung, die aus einer anderen Kasse in dieses Konto umgezogen ist."""
    return hashlib.sha256(f"{account_id}|umzug|{bisher}".encode()).hexdigest()


def umzug_merken(quelle: Account, ziel: Account) -> None:
    """Kennungen enthalten die Kontonummer der alten Kasse. Mit dem Weg [alt, …, neu] lassen sie sich beim nächsten
    Abruf nachrechnen, sonst käme jede umgezogene Buchung noch einmal."""
    wege = json.loads(ziel.umzuege or "[]")
    for weg in ([quelle.id], *json.loads(quelle.umzuege or "[]")):
        if (neu := [*weg, ziel.id]) not in wege:
            wege.append(neu)
    ziel.umzuege = json.dumps(wege)


def _kennungen(account: Account, bilden) -> list[str]:
    """Unter welchen Kennungen dieselbe Buchung schon da sein kann. Neue bekommen die erste."""
    out = [bilden(account.id)]
    for erstes, *weitere in json.loads(account.umzuege or "[]"):
        h = bilden(erstes)
        for nr in weitere:
            h = umzug_hash(nr, h)
        out.append(h)
    return out


def _waehrung(account: Account, t: Transaction) -> str:
    return t.waehrung or kuerzel(account.waehrung) or EURO


def _zeilen(text: str | None) -> list[str]:
    return [z for z in (text or "").split("\n") if z]


def kennungen_von(r) -> list[str]:
    """Alle Kennungen, unter denen eine Quelle diese Buchung liefern kann."""
    return [r.hash, *_zeilen(r.kennungen)]


def _kennungen_ergaenzen(r: TransactionRow, *weitere: str) -> None:
    r.kennungen = "\n".join(dict.fromkeys(k for k in (*_zeilen(r.kennungen), *weitere) if k != r.hash))


def aus_datei(r) -> bool:
    """Steht die Buchung bisher nur in einer CSV-Datei? Kam sie auch vom Abruf, steht dessen Original in den Rohdaten."""
    return (r.rohdaten or "")[:2] == "[["


def herkunft(r) -> str:
    return "CSV-Datei" if aus_datei(r) else "Abruf" if r.rohdaten else "Eingetragen"


# Was nur die andere Buchung weiß, nicht verlieren
_ANGABEN = ("iban_gegenpartei", "glaeubiger_id", "mandatsreferenz", "buchungstext")
_UEBERNEHMEN = ("kategorie", "contract_id", "notiz", "tags", "gegenbuchung_id", *_ANGABEN)


def _extern_aendern(session: Session, row: TransactionRow, account: Account, t: Transaction) -> None:
    """Die Quelle liefert eine bekannte Buchung noch einmal, z. B. eine nachträglich geänderte Splitwise-Ausgabe."""
    row.buchungsdatum, row.betrag, row.waehrung = t.buchungsdatum, t.betrag, _waehrung(account, t)
    if not row.kennungen:  # mit einer CSV-Zeile verbunden: deren Text bleibt
        row.gegenpartei, row.verwendungszweck, row.buchungstext = t.gegenpartei, t.verwendungszweck, t.buchungstext
    row.rohdaten = t.rohdaten
    if not row.intern_fix:
        row.intern = t.intern
    row.kategorie = row.kategorie or t.kategorie or None


def speichere_transaktionen(session: Session, account: Account, txs: list[Transaction], eindeutig: bool = False,
                            abgleich: str = "", uebernehmen: Collection[str] = (),
                            unsicher: list[dict] | None = None) -> int:
    """Neue Buchungen speichern, Duplikate überspringen. eindeutig=True (manuelle Buchungen): nie Duplikat
    und gleich gelesen.

    Wiedererkannt wird eine Buchung zuerst an ihrer Kennung oder am gleichen Text. Unterscheiden sich dabei Währung,
    Mandat oder IBAN, sind es zwei. Alles andere vergleicht abgleich.py mit den vorhandenen Buchungen gleichen Datums und
    Betrags. Passt eine sicher, bekommt sie die neue Kennung dazu und wird künftig direkt erkannt.
    - abgleich="datei" (CSV-Import): Verglichen wird mit abgerufenen und eingetragenen Buchungen, dazu mit Zeilen
      derselben Gegenpartei aus früheren Dateien. Was sich nicht klären lässt, wird nicht gespeichert, sondern in
      „unsicher“ genannt; steht die Kennung beim nächsten Aufruf in „uebernehmen“, wird es gespeichert.
    - abgleich="abruf": Verglichen wird mit Buchungen, die bisher nur aus einer CSV-Datei kommen. Unklare werden
      gespeichert und zur Rückfrage vorgemerkt (doppelt_id), denn beim Abruf ist niemand da, der gefragt werden kann."""
    ausschluesse = ausschluss.regeln(session)
    vorhanden = {r.id: r for r in session.execute(select(
        TransactionRow.id, TransactionRow.hash, TransactionRow.kennungen, TransactionRow.buchungsdatum, TransactionRow.betrag,
        TransactionRow.waehrung, TransactionRow.gegenpartei, TransactionRow.verwendungszweck, TransactionRow.iban_gegenpartei,
        TransactionRow.mandatsreferenz, func.substr(TransactionRow.rohdaten, 1, 2).label("rohdaten"))
        .where(TransactionRow.account_id == account.id).order_by(TransactionRow.id))}
    nach_kennung = {k: r.id for r in vorhanden.values() for k in kennungen_von(r)}
    nach_text: dict[tuple, list[int]] = defaultdict(list)
    for r in vorhanden.values():
        nach_text[r.buchungsdatum, r.betrag, r.waehrung, r.gegenpartei, r.verwendungszweck].append(r.id)
    eigene = eigene_ibans((*vorhanden.values(), *txs), account.iban)
    vergeben: set[int] = set()  # vorhandene Buchungen, die dieser Import schon nennt
    offen: dict[str, Transaction] = {}
    fragekennung: dict[str, str] = {}
    gleicher_text: Counter = Counter()
    ganz_gleich: Counter = Counter()

    def bekannt(t: Transaction, waehrung: str, genau: list[str], nach_dem_text: list[str]) -> int | None:
        for k in genau:
            if (nr := nach_kennung.get(k)) is not None and nr not in vergeben:
                return nr
        text = (t.buchungsdatum, t.betrag, waehrung, t.gegenpartei, t.verwendungszweck)
        for nr in (*(nach_kennung[k] for k in nach_dem_text if k in nach_kennung), *nach_text.get(text, ())):
            r = vorhanden[nr]
            # Eine verbundene Buchung trägt vielleicht Mandat oder IBAN der anderen Quelle
            if nr not in vergeben and r.waehrung == waehrung and (r.kennungen or vertraeglich(r, t, eigene)):
                return nr
        return None

    for t in txs:
        if t.extern_id:
            kennungen = _kennungen(account, lambda konto: _extern_hash(konto, t.extern_id))
            nr = next((nach_kennung[k] for k in kennungen if k in nach_kennung), None)
            if nr is not None:
                vergeben.add(nr)
                if (row := session.get(TransactionRow, nr)) is not None:
                    if t.geloescht:
                        session.delete(row)
                    else:
                        _extern_aendern(session, row, account, t)
            elif not t.geloescht:
                offen[kennungen[0]] = t
            continue
        if eindeutig:
            offen[transaction_hash(account.id, t, uuid.uuid4().hex)] = t
            continue
        waehrung = _waehrung(account, t)
        text = (t.buchungsdatum, t.betrag, t.gegenpartei, t.verwendungszweck)
        merkmale = (waehrung, t.iban_gegenpartei, t.mandatsreferenz)
        n, m = gleicher_text[text], ganz_gleich[text, merkmale]
        gleicher_text[text] += 1
        ganz_gleich[text, merkmale] += 1
        # Die einfache Kennung kennt nur den Text. So sind alle früheren gebildet, darum bleibt sie die erste Wahl.
        einfach = _kennungen(account, lambda konto: transaction_hash(konto, t, n))
        genau = _kennungen(account, lambda konto: transaction_hash(konto, t, "|".join((str(m), *merkmale))))
        nr = bekannt(t, waehrung, genau, [*einfach, *(_kennungen(account, lambda konto: transaction_hash(konto, t, m)) if m != n else ())])
        if nr is not None:
            vergeben.add(nr)
            continue
        h = next((k for k in (einfach[0], genau[0]) if k not in nach_kennung and k not in offen), None)
        offen[h or transaction_hash(account.id, t, uuid.uuid4().hex)] = t
        fragekennung[h or genau[0]] = genau[0]

    fragen: dict[str, list[int]] = {}
    if abgleich and not eindeutig:
        frei = [r for r in vorhanden.values() if r.id not in vergeben]
        if abgleich == "datei":
            _mit_datei_abgleichen(session, account, offen, frei, eigene, fragekennung, uebernehmen,
                                  unsicher if unsicher is not None else [])
        else:
            fragen = _mit_abruf_abgleichen(session, account, offen, [r for r in frei if aus_datei(r)], eigene)
    for h, t in offen.items():
        neue = TransactionRow(
            account_id=account.id, buchungsdatum=t.buchungsdatum, betrag=t.betrag, gegenpartei=t.gegenpartei,
            iban_gegenpartei=t.iban_gegenpartei, verwendungszweck=t.verwendungszweck,
            glaeubiger_id=t.glaeubiger_id, mandatsreferenz=t.mandatsreferenz, hash=h, rohdaten=t.rohdaten,
            buchungstext=t.buchungstext, kategorie=t.kategorie or None, intern=t.intern,
            gesehen=eindeutig,  # selbst eingetragen: nicht als neu melden
            waehrung=_waehrung(account, t),
        )
        if h in fragen:
            fragen_stellen(neue, fragen[h])
        ausschluss.anwenden([neue], ausschluesse)
        session.add(neue)
    return len(offen)


def _mit_abruf_abgleichen(session: Session, account: Account, offen: dict[str, Transaction], datei: list,
                          eigene: Collection[str]) -> dict[str, list[int]]:
    """Abgerufene Buchungen, die schon aus einer CSV-Datei da sind, aus „offen“ nehmen → offene Fragen."""
    fragen: dict[str, list[int]] = {}
    for neue, da in tagesgruppen(offen.items(), ((r.id, r) for r in datei), lambda t: _waehrung(account, t)):
        erg = zuordnen(neue, da, eigene)
        fragen |= erg.fragen
        for h, nr in erg.paare.items():
            t, row = offen.pop(h), session.get(TransactionRow, nr)
            _verbinden(row, h, t.rohdaten or "{}")
            for feld in _ANGABEN:
                if not getattr(row, feld) and getattr(t, feld):
                    setattr(row, feld, getattr(t, feld))
            if t.intern and not row.intern_fix:
                row.intern = True
            _fragen_erledigen(session, row)
    return fragen


def _mit_datei_abgleichen(session: Session, account: Account, offen: dict[str, Transaction], vorhanden: list,
                          eigene: Collection[str], fragekennung: dict[str, str], uebernehmen: Collection[str],
                          unsicher: list[dict]) -> None:
    """Zeilen einer CSV-Datei, die schon da sind oder erst zu klären sind, aus „offen“ nehmen."""
    def fragen(h: str, moeglich: list) -> None:
        t = offen.pop(h)
        kurz = [{"gegenpartei": r.gegenpartei, "verwendungszweck": r.verwendungszweck} for r in moeglich]
        unsicher.append({"kennung": fragekennung[h], "datum": t.buchungsdatum, "betrag": t.betrag, "waehrung": _waehrung(account, t),
                         "gegenpartei": t.gegenpartei, "verwendungszweck": t.verwendungszweck,
                         "vorhanden": kurz[0], "weitere": kurz[1:]})

    zu_klaeren = {h: t for h, t in offen.items() if fragekennung[h] not in uebernehmen}
    for neue, da in tagesgruppen(zu_klaeren.items(), ((r.id, r) for r in vorhanden), lambda t: _waehrung(account, t)):
        nach_nr = dict(da)
        erg = zuordnen(neue, [(nr, r) for nr, r in da if not aus_datei(r)], eigene)
        for h, nr in erg.paare.items():  # beim nächsten Import derselben Datei direkt bekannt
            offen.pop(h)
            _kennungen_ergaenzen(session.get(TransactionRow, nr), h)
        frueher = [r for _, r in da if aus_datei(r)]
        for h, t in neue:
            if h in erg.paare:
                continue
            # Zweiter Einkauf oder derselbe aus einem anders geschriebenen Export?
            gleich = [r for r in frueher if (beleg(Merkmale(t, eigene), Merkmale(r, eigene)) or 0) >= SICHER]
            if moeglich := gleich + [nach_nr[nr] for nr in erg.fragen.get(h, ())]:
                fragen(h, moeglich)


def saldo_setzen(session: Session, account: Account, datum: date, saldo: Decimal) -> None:
    snap = session.scalar(select(Balance).where(Balance.account_id == account.id, Balance.datum == datum))
    if snap:
        snap.saldo = saldo
    else:
        session.add(Balance(account_id=account.id, datum=datum, saldo=saldo))


def salden_ergaenzen(session: Session, account: Account, verlauf: dict[date, Decimal], heute: date) -> None:
    """Fehlende frühere Tagesstände nachtragen; selbst abgerufene bleiben stehen."""
    vorhanden = set(session.scalars(select(Balance.datum).where(Balance.account_id == account.id)))
    session.add_all(Balance(account_id=account.id, datum=tag, saldo=saldo) for tag, saldo in verlauf.items()
                    if tag < heute and tag not in vorhanden)


def holdings_setzen(session: Session, account: Account, datum: date, holdings) -> None:
    session.execute(delete(Holding).where(Holding.account_id == account.id, Holding.datum == datum))
    for h in holdings:
        session.add(Holding(account_id=account.id, datum=datum, symbol=h.symbol or h.name[:20], name=(h.name or "")[:120],
                            einstand=getattr(h, "einstand", None),
                            menge=h.menge, kurs=h.kurs or Decimal(0), wert=h.wert))
        # Kursverlauf fortschreiben: geliefert von der Quelle, sonst wenigstens der heutige Kurs
        symbol = h.symbol or h.name[:20]
        kurse = dict(getattr(h, "kurse", None) or [])
        if h.kurs:
            kurse[datum] = h.kurs
        if account.waehrung != EURO:  # der Kursverlauf gilt für alle Depots und ist in Euro
            kurse = {}
        if kurse:
            session.execute(delete(Price).where(Price.symbol == symbol, Price.datum.in_(list(kurse))))
            session.add_all(Price(symbol=symbol, datum=tag, kurs=kurs) for tag, kurs in kurse.items())


VERLAUF_AB_KURSEN = 30  # ab so vielen Tageskursen gilt ein Verlauf als vorhanden
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}\d")


def wertpapiere_ohne_verlauf(session: Session, ausser_verbindung: int | None = None) -> list[str]:
    """ISINs aus Depots anderer Verbindungen, zu denen es (fast) keine Tageskurse gibt – ING und Consorsbank liefern
    nur den heutigen Kurs; den Verlauf holt der Abruf bei Trade Republic nach."""
    isins = set()
    for acc in session.scalars(select(Account).where(Account.typ == "depot", Account.aktiv, Account.waehrung == EURO)):
        if ausser_verbindung is not None and acc.connection_id == ausser_verbindung:
            continue
        stand = session.scalar(select(func.max(Holding.datum)).where(Holding.account_id == acc.id))
        if stand:
            isins.update(h.symbol for h in session.scalars(
                select(Holding).where(Holding.account_id == acc.id, Holding.datum == stand)) if h.menge > 0)
    return sorted(i for i in isins if _ISIN.fullmatch(i or "") and session.scalar(
        select(func.count()).select_from(Price).where(Price.symbol == i)) < VERLAUF_AB_KURSEN)


def kurse_ergaenzen(session: Session, symbol: str, punkte) -> None:
    """Fehlende Tageskurse nachtragen; vorhandene (vom Depot selbst gemeldete) bleiben stehen."""
    vorhanden = set(session.scalars(select(Price.datum).where(Price.symbol == symbol)))
    session.add_all(Price(symbol=symbol, datum=tag, kurs=kurs) for tag, kurs in dict(punkte).items()
                    if tag not in vorhanden)


AUSGLEICH_TAGE_VOR, AUSGLEICH_TAGE_NACH = 5, 1  # Überweisung geht bis zu 5 Tage vor der Gutschrift auf der Karte ab


_NAMENSTEILE = re.compile(r"[^\W\d_]+")


def eigene_namen(session: Session) -> list[list[str]]:
    """Die in den Einstellungen hinterlegten eigenen Namen, je Name als Liste kleingeschriebener Wörter.
    Ein Name passt, wenn alle seine Wörter in der Gegenpartei vorkommen („Mustermann, Max“ wie „Max Mustermann“)."""
    roh = kv_get(session, "eigene_namen") or ""
    return [w for w in (_NAMENSTEILE.findall(teil.lower()) for teil in re.split(r"[,;\n]", roh)) if w]


def eigene_namen_zuruecknehmen(session: Session) -> int:
    """Vor einer Änderung der Namen: was allein wegen des Namens als Umbuchung galt, zählt wieder normal.
    Von Hand festgelegte und als Paar verbundene Buchungen bleiben."""
    rows = list(session.scalars(select(TransactionRow).where(
        TransactionRow.intern_name.is_(True), TransactionRow.intern_fix.is_(False))))
    for t in rows:
        t.intern = t.intern_name = False
    return len(rows)


def markiere_interne_umbuchungen(session: Session) -> None:
    """Überweisungen zwischen eigenen Konten sind keine Ausgaben/Einnahmen."""
    beitraege = zuordnung().teilung.beitrag_ibans
    if beitraege:  # Geld an eine gemeinsame Kasse (oder von dort) ist ein Beitrag. Selbst Festgelegtes bleibt.
        session.execute(update(TransactionRow)
                        .where(TransactionRow.iban_gegenpartei.in_(beitraege), TransactionRow.intern.is_(False),
                               TransactionRow.intern_fix.is_(False), TransactionRow.kategorie.is_(None))
                        .values(kategorie=BEITRAG))
    eigene = {i for i in session.scalars(select(Account.iban)) if i} - beitraege
    if eigene:
        session.execute(update(TransactionRow)
                        .where(TransactionRow.iban_gegenpartei.in_(eigene), TransactionRow.intern.is_(False),
                               TransactionRow.intern_fix.is_(False))
                        .values(intern=True))
    # Kreditkarten haben keine IBAN: Die Gegenseite eines Kartenausgleichs ist die Abbuchung in gleicher Höhe
    # auf einem anderen eigenen Konto kurz davor.
    karten = set(session.scalars(select(Account.id).where(Account.typ == "kreditkarte")))
    for gutschrift in session.scalars(select(TransactionRow).where(
            TransactionRow.account_id.in_(karten), TransactionRow.intern.is_(True), TransactionRow.betrag > 0)):
        gegenseiten = list(session.scalars(select(TransactionRow).where(
            TransactionRow.account_id.not_in(karten), TransactionRow.betrag == -gutschrift.betrag,
            TransactionRow.waehrung == gutschrift.waehrung,
            TransactionRow.buchungsdatum >= gutschrift.buchungsdatum - timedelta(days=AUSGLEICH_TAGE_VOR),
            TransactionRow.buchungsdatum <= gutschrift.buchungsdatum + timedelta(days=AUSGLEICH_TAGE_NACH),
        ).order_by(TransactionRow.buchungsdatum.desc(), TransactionRow.id)))
        frei = [t for t in gegenseiten if not t.intern_fix]
        if frei and not any(t.intern for t in gegenseiten):
            frei[0].intern = True
    # Eigener Name als Gegenseite: Geld von oder zu einem eigenen Konto, auch wenn es nicht angebunden ist
    for woerter in eigene_namen(session):
        for t in session.scalars(select(TransactionRow).where(
                TransactionRow.intern.is_(False), TransactionRow.intern_fix.is_(False),
                TransactionRow.iban_gegenpartei.not_in(beitraege),
                func.lower(TransactionRow.gegenpartei).like(f"%{woerter[0]}%"))):
            if set(woerter) <= set(_NAMENSTEILE.findall((t.gegenpartei or "").lower())):
                t.intern = t.intern_name = True
    from .umbuchungen import automatisch_paaren
    automatisch_paaren(session)  # sichere Paare Abgang/Zugang verbinden


def import_transactions(session: Session, account: Account, txs: list[Transaction],
                        today: date | None = None, eindeutig: bool = False, uebernehmen: Collection[str] = ()) -> dict:
    """CSV-Import oder manuelle Buchung: speichern, Saldo übernehmen, Verträge neu erkennen, committen.
    „unsicher“ nennt Zeilen, die schon da sein könnten – erst mit ihrer Kennung in „uebernehmen“ werden sie gespeichert."""
    unsicher: list[dict] = []
    arten = {t.waehrung for t in txs}
    if (len(arten) == 1 and "" not in arten and account.connection_id is None and account.quelle != "manuell"
            and not session.scalar(select(func.count()).select_from(TransactionRow).where(TransactionRow.account_id == account.id))):
        account.waehrung = arten.pop()  # neues CSV-Konto: Die Datei weiß, in welcher Währung es geführt wird
    neu = speichere_transaktionen(session, account, txs, eindeutig, "" if eindeutig else "datei", uebernehmen, unsicher)

    # Saldo-Snapshot aus der jüngsten Buchung (ING-CSV liefert den Saldo pro Zeile mit).
    with_saldo = [t for t in txs if t.saldo is not None and _waehrung(account, t) == (account.waehrung or EURO)]
    if with_saldo:
        latest_date = max(t.buchungsdatum for t in with_saldo)
        # Bei mehreren Buchungen am selben Tag steht die jüngste im Export oben.
        latest = next(t for t in with_saldo if t.buchungsdatum == latest_date)
        saldo_setzen(session, account, latest_date, latest.saldo)
    account.zuletzt_aktualisiert = datetime.now()
    markiere_interne_umbuchungen(session)
    session.flush()
    vertraege = sync_contracts(session, today)
    session.commit()
    return {"importiert": neu, "duplikate": len(txs) - neu - len(unsicher), "unsicher": unsicher,
            "vertraege": vertraege.als_dict()}


def loesch_folgen(session: Session, account: Account) -> dict:
    """Was am Löschen eines Kontos hängt: seine Buchungen – und die Verträge, die nur aus ihnen bestehen."""
    buchungen = session.scalar(select(func.count()).select_from(TransactionRow)
                               .where(TransactionRow.account_id == account.id))
    ids = set(session.scalars(select(TransactionRow.contract_id).where(
        TransactionRow.account_id == account.id, TransactionRow.contract_id.is_not(None))))
    woanders = set(session.scalars(select(TransactionRow.contract_id).where(
        TransactionRow.account_id != account.id, TransactionRow.contract_id.in_(ids)))) if ids else set()
    vertraege = [c.name.strip() for c in session.scalars(select(ContractRow).where(ContractRow.id.in_(ids - woanders)))
                 if c.gilt and not c.entfernt] if ids - woanders else []
    return {"buchungen": buchungen, "vertraege": len(vertraege), "beispiele": sorted(vertraege)[:4]}


def _nummern(text: str | None) -> list[int]:
    return [int(x) for x in (text or "").split(",") if x]


def fragen_stellen(t: TransactionRow, moeglich: Iterable[int]) -> None:
    """„Ist das dieselbe Buchung?“ mit der ersten dieser vorhandenen; bei „nein“ kommt die nächste."""
    erste, *weitere = [*moeglich] or [None]
    t.doppelt_id, t.doppelt_weitere = erste, ",".join(map(str, weitere))


def naechste_frage(session: Session, t: TransactionRow) -> None:
    """Die bisherige ist es nicht: mit der nächsten weitermachen, die es noch gibt."""
    da = {r.id for r in session.scalars(select(TransactionRow).where(TransactionRow.id.in_(_nummern(t.doppelt_weitere))))
          if (r.account_id, r.buchungsdatum, r.betrag, r.waehrung) == (t.account_id, t.buchungsdatum, t.betrag, t.waehrung)}
    fragen_stellen(t, [nr for nr in _nummern(t.doppelt_weitere) if nr in da])


def _fragen_erledigen(session: Session, r: TransactionRow) -> None:
    """r ist mit einer Buchung verbunden. Andere, die noch nach r fragen, können es nicht mehr sein."""
    for t in session.scalars(select(TransactionRow).where(
            TransactionRow.account_id == r.account_id, TransactionRow.buchungsdatum == r.buchungsdatum,
            TransactionRow.doppelt_id.is_not(None), TransactionRow.id != r.id)):
        if r.id in (alle := [t.doppelt_id, *_nummern(t.doppelt_weitere)]):
            fragen_stellen(t, [nr for nr in alle if nr != r.id])


def doppelte_fragen(session: Session) -> list[tuple[TransactionRow, TransactionRow]]:
    """Offene Fragen „Ist das dieselbe Buchung?“ als (abgerufen, vorhanden). Gibt es eine der beiden nicht mehr, entfällt die
    Frage. Nummern gelöschter Zeilen vergibt SQLite neu, darum müssen Konto, Tag, Betrag und Währung passen."""
    datei = aliased(TransactionRow)
    return [(t, v) for t, v in session.execute(
        select(TransactionRow, datei).join(datei, TransactionRow.doppelt_id == datei.id)
        .where(datei.account_id == TransactionRow.account_id, datei.buchungsdatum == TransactionRow.buchungsdatum,
               datei.betrag == TransactionRow.betrag, datei.waehrung == TransactionRow.waehrung, datei.id != TransactionRow.id)
        .order_by(TransactionRow.buchungsdatum.desc(), TransactionRow.id))]


def _verbinden(r: TransactionRow, kennung: str, rohdaten: str, *weitere: str) -> None:
    """r ist auch die Buchung mit dieser Kennung. Die der Bank steht vorn, die bisherige gilt weiter: So erkennen der
    nächste Abruf und ein erneuter Import derselben Datei die Buchung wieder."""
    bisher, r.hash = r.hash, kennung
    _kennungen_ergaenzen(r, bisher, *weitere)
    if rohdaten and (aus_datei(r) or not r.rohdaten):
        r.rohdaten = rohdaten


def buchung_vereinen(session: Session, r: TransactionRow, paar: TransactionRow) -> None:
    """Zweimal dieselbe Buchung: r bleibt mit Kategorie, Vertrag und Notiz, paar fällt weg. r bekommt dessen Kennungen."""
    kennung, *weitere = kennungen_von(paar)
    roh, paar_id = paar.rohdaten, paar.id
    if paar.ausgeschlossen and not r.ausgeschlossen:
        r.ausgeschlossen, r.ausschluss_id = True, paar.ausschluss_id
    for feld in _UEBERNEHMEN:
        if not getattr(r, feld) and getattr(paar, feld):
            setattr(r, feld, getattr(paar, feld))
    _fragen_erledigen(session, paar)
    session.delete(paar)
    session.flush()
    session.execute(update(TransactionRow).where(TransactionRow.gegenbuchung_id == paar_id)
                    .values(gegenbuchung_id=r.id))
    _verbinden(r, kennung, roh, *weitere)
    _fragen_erledigen(session, r)


def konten_zusammenfuehren(session: Session, quelle: Account, ziel: Account, today: date | None = None) -> dict:
    """Alle Buchungen von `quelle` nach `ziel` übernehmen und `quelle` auflösen – etwa ein früheres CSV-Konto in
    das inzwischen angebundene Bankkonto.

    Buchungen, die es sicher in beiden gibt, bleiben einmal stehen: die aus der Quelle mit ihrer Kategorie,
    Vertragszuordnung und Notiz. Sie bekommt die Kennung der Ziel-Buchung, damit der nächste Abruf sie wiedererkennt.
    Bei gleichem Datum und Betrag, aber unklarer Gegenpartei bleiben beide stehen und „Unklare Buchungen“ fragt nach."""
    if quelle.id == ziel.id:
        raise ValueError("Ein Konto lässt sich nicht mit sich selbst zusammenführen.")
    if (quelle.waehrung or EURO) != (ziel.waehrung or EURO):
        raise ValueError(f"Die Konten haben verschiedene Währungen ({quelle.waehrung or EURO} und {ziel.waehrung or EURO}).")
    dort = {r.id: r for r in session.scalars(select(TransactionRow).where(TransactionRow.account_id == ziel.id)
                                             .order_by(TransactionRow.id))}
    rows = {r.id: r for r in session.scalars(select(TransactionRow).where(TransactionRow.account_id == quelle.id)
                                             .order_by(TransactionRow.id))}
    # Kennungen enthalten die Kontonummer. Umgerechnet erkennt das Ziel auch Dateien wieder, die in der Quelle waren.
    nach_kennung = {k: nr for nr, r in dort.items() for k in kennungen_von(r)}
    neu = {nr: [umzug_hash(ziel.id, k) for k in kennungen_von(r)] for nr, r in rows.items()}
    umzug_merken(quelle, ziel)
    paare: dict[int, int] = {}
    for nr, kennungen in neu.items():  # dieselbe Datei wurde früher schon einmal übernommen
        if (da := next((nach_kennung[k] for k in kennungen if k in nach_kennung), None)) and da not in paare.values():
            paare[nr] = da
    fragen: dict[int, list[int]] = {}
    eigene = eigene_ibans((*dort.values(), *rows.values()), quelle.iban, ziel.iban)
    vergeben = set(paare.values())
    for am_ziel, hier in tagesgruppen([(nr, r) for nr, r in dort.items() if nr not in vergeben],
                                      [(nr, r) for nr, r in rows.items() if nr not in paare]):
        erg = zuordnen(am_ziel, hier, eigene)
        paare |= {b: a for a, b in erg.paare.items()}
        fragen |= erg.fragen
    for nr, r in rows.items():
        # Zweimal dieselbe Kennung ginge nicht; dann bleibt die bisherige stehen
        frei = [k for k in neu[nr] if k not in nach_kennung or nach_kennung[k] == paare.get(nr)]
        bisher = kennungen_von(r)
        if nr in paare:
            buchung_vereinen(session, r, dort[paare[nr]])
            r.kennungen = "\n".join(k for k in _zeilen(r.kennungen) if k not in bisher)
            _kennungen_ergaenzen(r, *frei)
        elif frei:
            r.hash, r.kennungen = frei[0], "\n".join(frei[1:])
        r.account_id = ziel.id
    for nr, moeglich in fragen.items():
        fragen_stellen(dort[nr], moeglich)
    session.flush()
    hat_stand = session.scalar(select(func.count()).select_from(Balance).where(Balance.account_id == ziel.id))
    if hat_stand:
        session.execute(delete(Balance).where(Balance.account_id == quelle.id))
    else:
        session.execute(update(Balance).where(Balance.account_id == quelle.id).values(account_id=ziel.id))
    session.execute(delete(Holding).where(Holding.account_id == quelle.id))
    session.delete(quelle)
    session.flush()
    markiere_interne_umbuchungen(session)
    session.flush()
    sync_contracts(session, today)
    return {"uebernommen": len(rows), "doppelt": len(paare), "fragen": len(fragen)}


def _to_dataclass(r: TransactionRow) -> Transaction:
    return Transaction(r.buchungsdatum, r.betrag, r.gegenpartei, r.verwendungszweck,
                       r.iban_gegenpartei, r.glaeubiger_id, r.mandatsreferenz, kategorie=r.kategorie or "",
                       buchungstext=r.buchungstext)


# Nur auf diesen Konten gibt es Verträge – nicht bei Splitwise, Krypto, Depots oder Bargeld
VERTRAGS_KONTOTYPEN = ("giro", "kreditkarte", "spar")


@dataclass
class SyncErgebnis:
    neu: list[ContractRow] = field(default_factory=list)
    erhoeht: list[ContractRow] = field(default_factory=list)
    rhythmus: list[ContractRow] = field(default_factory=list)  # neuer Rhythmus vorgeschlagen
    nachfolger: list[tuple[ContractRow, dict]] = field(default_factory=list)  # „derselbe Vertrag?“
    aktualisiert: int = 0

    def als_dict(self) -> dict:
        return {"neu": [c.name for c in self.neu], "aktualisiert": self.aktualisiert}


def _vertraege_zu_paypal(session: Session) -> None:
    """Ist die PayPal-Abbuchung auf dem Bankkonto mit ihrer Gutschrift im PayPal-Konto verbunden, zählt nur noch der
    Einkauf dort. Er übernimmt den Vertrag der Abbuchung – sonst gälte ein bestätigter Vertrag als eingestellt und
    daneben entstünde ein neuer."""
    from .umbuchungen import paypal_einkauf
    session.flush()
    gegen = aliased(TransactionRow)
    paare = session.execute(select(TransactionRow, gegen).join(gegen, TransactionRow.gegenbuchung_id == gegen.id)
                            .join(Account, Account.id == gegen.account_id)
                            .where(Account.quelle == "paypal", TransactionRow.betrag < 0, TransactionRow.intern.is_(True),
                                   TransactionRow.contract_id.is_not(None))
                            .order_by(TransactionRow.buchungsdatum, TransactionRow.id)).all()
    for abbuchung, gutschrift in paare:
        einkauf = paypal_einkauf(session, abbuchung, gutschrift)
        if einkauf is None:
            continue
        if einkauf.contract_id:  # inzwischen selbst vorgeschlagen: der Vorschlag geht im bestätigten Vertrag auf
            vorschlag = einkauf.contract_id
            session.execute(update(TransactionRow).where(TransactionRow.contract_id == vorschlag,
                                                         TransactionRow.vertrag_fix.is_(False))
                            .values(contract_id=abbuchung.contract_id))
            session.delete(session.get(ContractRow, vorschlag))
        einkauf.contract_id, einkauf.vertrag_fix = abbuchung.contract_id, abbuchung.vertrag_fix
        einkauf.kategorie = einkauf.kategorie or abbuchung.kategorie
        abbuchung.contract_id, abbuchung.vertrag_fix = None, False
        c = session.get(ContractRow, einkauf.contract_id)
        if c is not None and c.quelle == "manuell":  # selbst angelegt: künftige Zahlungen am Einkauf erkennen
            c.muster = muster(_to_dataclass(einkauf)) or c.muster
        session.flush()


def sync_contracts(session: Session, today: date | None = None) -> SyncErgebnis:
    """Erkennung über alle Buchungen laufen lassen und mit der DB abgleichen.
    Nutzeränderungen (Name/Kategorie, Entfernen) bleiben erhalten."""
    today = today or date.today()
    if kasse_aktiv():  # die Kategorien der Verträge sollen neue Korrekturen schon kennen
        lernen.laden(session)
    _vertraege_zu_paypal(session)
    rueckzahlungen.anwenden(session)
    rows = list(session.scalars(
        select(TransactionRow).join(Account).where(  # Verträge rechnen in Euro
            TransactionRow.waehrung == EURO, TransactionRow.intern.is_(False), Account.typ.in_(VERTRAGS_KONTOTYPEN), Account.quelle != "manuell")))
    by_obj = {}
    txs = []
    for r in rows:
        t = _to_dataclass(r)
        by_obj[id(t)] = r
        txs.append(t)

    existing = {c.schluessel: c for c in session.scalars(select(ContractRow).where(ContractRow.quelle == "auto"))}
    eigene = list(session.scalars(select(ContractRow).where(ContractRow.quelle == "manuell")))
    manuelle = {c.id for c in eigene}
    eigene_muster = _eigene_vertraege_fuellen(session, eigene, by_obj, txs)
    ergebnis, found = SyncErgebnis(), set()
    # was zu einem selbst angelegten Vertrag gehört, braucht keine Erkennung mehr
    # und eine Rückzahlung mindert ihren Vertrag, statt als regelmäßige Einnahme ein eigener zu sein
    erkannt = detect_contracts([t for t in txs if not by_obj[id(t)].rueckzahlung and not (
                                eigene_muster and (muster(t) in eigene_muster or by_obj[id(t)].contract_id in manuelle))], today,
                               bestaetigt={k for k, c in existing.items() if c.gilt and not c.entfernt},
                               entfernt={k for k, c in existing.items() if c.entfernt})
    schluessel_erkannt = {d.schluessel for d in erkannt}
    nach_id = {c.id: c for c in existing.values()}
    letzte_bisher = {c.id: c.letzte_zahlung for c in existing.values()}
    for d in erkannt:
        row = existing.get(d.schluessel)
        if row is None:
            # Die Kennung einer Gruppe kann wandern (neuer Betrag, andere Schreibweise). Gehören die Buchungen
            # schon überwiegend zu einem Vertrag, ist es derselbe – kein zweiter Vorschlag daneben.
            bisher = _bisheriger_vertrag(d, by_obj, nach_id)
            if bisher is not None and d.abgespalten and any(
                    o is not d and o.abgespalten and o.transaktionen[0].mandatsreferenz == d.transaktionen[0].mandatsreferenz
                    and o.transaktionen[0].glaeubiger_id == d.transaktionen[0].glaeubiger_id
                    and abs(o.erwarteter_betrag - bisher.erwarteter_betrag) < abs(d.erwarteter_betrag - bisher.erwarteter_betrag)
                    for o in erkannt):
                bisher = None  # zwei Verträge über ein Mandat: den bisherigen führt der mit dem näheren Betrag fort
            if bisher is not None and bisher.schluessel not in schluessel_erkannt:
                existing.pop(bisher.schluessel, None)
                bisher.schluessel = d.schluessel
                existing[d.schluessel] = row = bisher
            elif bisher is not None and bisher.gilt:
                continue  # die Zahlungen laufen als Nachzügler beim bestätigten Vertrag weiter
        found.add(d.schluessel)
        letzte = d.transaktionen[-1].buchungsdatum
        neu_angelegt = row is None
        if row is None:
            row = ContractRow(schluessel=d.schluessel, quelle="auto", name=d.name, kategorie=d.kategorie)
            session.add(row)
            ergebnis.neu.append(row)
        else:
            ergebnis.aktualisiert += 1
            if row.entfernt:
                continue
        if not row.bearbeitet:
            row.name, row.kategorie = d.name, d.kategorie
        if neu_angelegt or not row.gilt:
            row.turnus = d.turnus
            row.turnus_vorschlag = ""
        else:
            _rhythmus_vorschlag(row, d)
        row.typ, row.methode = d.typ, d.methode
        row.vorkommen, row.sicherheit = d.vorkommen, d.sicherheit
        if not row.betrag_fix:  # einen vom Nutzer festgelegten Betrag überschreibt die Erkennung nicht
            row.erwarteter_betrag = d.erwarteter_betrag
            row.betrag_gestiegen, row.vorheriger_betrag = d.betrag_gestiegen, d.vorheriger_betrag
        row.letzte_zahlung = letzte
        row.naechste_faelligkeit = naechster_termin(letzte, row.turnus)  # im Rhythmus, der gerade gilt
        row.nicht_mehr_erkannt = False
        session.flush()
        for t in d.transaktionen:
            tr = by_obj[id(t)]
            if tr.vertrag_fix or (tr.contract_id and tr.contract_id != row.id and tr.contract_id in manuelle):
                continue  # vom Nutzer zugeordnet oder gelöst
            tr.contract_id = row.id
            if row.kategorie not in FALLBACK.values():  # „Sonstiges“ nicht festschreiben – bessere Regeln sollen greifen
                tr.kategorie = tr.kategorie or row.kategorie

    for key, row in existing.items():
        if key not in found:
            row.nicht_mehr_erkannt = True
    session.flush()
    aktive = [c for c in existing.values() if not c.entfernt]
    _zahlungen_nachfuehren(aktive, rows, by_obj, txs)
    for c in aktive:
        netto_nachfuehren(session, c)
    rueckzahlungen.nachfuehren(session, today)
    # teurer geworden mit einer Zahlung, die seit dem letzten Abgleich dazugekommen ist
    ergebnis.erhoeht = [c for c in aktive if c.betrag_gestiegen and c.vorheriger_betrag is not None
                        and c.id in letzte_bisher and letzte_bisher[c.id] != c.letzte_zahlung]
    # offene Rückfragen jedes Mal melden – den Hinweis gibt es dank seines Schlüssels trotzdem nur einmal
    ergebnis.rhythmus = [c for c in aktive if c.gilt and c.turnus_vorschlag]
    for c in aktive:
        if (f := finde_nachfolger(session, c, today, rows)):
            ergebnis.nachfolger.append((c, f))
    session.flush()
    return ergebnis


def _rhythmus_vorschlag(row: ContractRow, d) -> None:
    """Ein bestätigter Vertrag behält seinen Rhythmus, bis man zustimmt. Hat der Nutzer ihn selbst festgelegt, genügt
    dafür nicht die allgemeine Erkennung: Erst wenn die jüngsten Zahlungen sauber im anderen Takt kommen, wird gefragt.
    """
    daten = [t.buchungsdatum for t in d.transaktionen]
    neu = juengster_rhythmus(daten, 3 if d.methode == "sparplan" else 4) if row.turnus_fix else d.turnus
    if not neu or neu == row.turnus or neu == row.turnus_abgelehnt:
        row.turnus_vorschlag = ""
    else:
        row.turnus_vorschlag = neu


def rhythmus_uebernehmen(c: ContractRow, turnus: str, fest: bool) -> None:
    """Rhythmus eines Vertrags setzen – `fest`: vom Nutzer gewählt, die Erkennung überschreibt ihn nicht mehr."""
    c.turnus, c.turnus_fix, c.turnus_vorschlag, c.turnus_abgelehnt = turnus, fest, "", ""
    if c.letzte_zahlung:
        c.naechste_faelligkeit = naechster_termin(c.letzte_zahlung, turnus)


FOLGE_BETRAG = Decimal("0.25")  # eine Folgezahlung darf so viel teurer oder billiger sein (Preiserhöhung)
FOLGE_NAME = 0.8  # so ähnlich muss der Name sein, wenn weder IBAN noch Gläubiger-ID übereinstimmen


def finde_nachfolger(session: Session, c: ContractRow, heute: date, rows: list[TransactionRow] | None = None) -> dict | None:
    """„Ist das derselbe Vertrag?“ – ein bestätigter Vertrag ist überfällig, aber seit der letzten Zahlung ist eine
    Buchung eingegangen, die fast genauso aussieht (anderer Bindestrich, neue Mandatsreferenz, leicht anderer Betrag).
    Gefunden wird sie ohne KI: gleiche IBAN oder Gläubiger-ID, sonst ein ähnlicher Name – und der Betrag passt."""
    if c.quelle != "auto" or not c.gilt or c.entfernt or not c.letzte_zahlung:
        return None
    status, _ = contract_status(c, heute)
    if status == "aktiv" or (heute - c.letzte_zahlung).days > 400:
        return None
    if rows is None:
        rows = list(session.scalars(select(TransactionRow).join(Account).where(
            TransactionRow.waehrung == EURO, TransactionRow.intern.is_(False), Account.typ.in_(VERTRAGS_KONTOTYPEN), Account.quelle != "manuell")))
    ungeprueft = {r.id for r in session.scalars(select(ContractRow).where(
        ContractRow.quelle == "auto", ContractRow.bestaetigt.is_(False), ContractRow.id != c.id))}
    eigene = [r for r in rows if r.contract_id == c.id]
    erwartet = abs(c.erwarteter_betrag)
    if not erwartet:
        return None
    namen = {c.name} | {n for r in eigene for n in (r.gegenpartei, paypal_merchant(_to_dataclass(r))) if n}
    ibans = {r.iban_gegenpartei.strip().upper() for r in eigene if r.iban_gegenpartei.strip().lower() not in KEINE_IBAN}
    glaeubiger = {r.glaeubiger_id for r in eigene if r.glaeubiger_id}
    abgelehnt = set(filter(None, (c.folge_abgelehnt or "").split("\n")))
    gruppen: dict[str, list[tuple[float, TransactionRow]]] = {}
    for r in rows:
        if (r.buchungsdatum <= c.letzte_zahlung or r.buchungsdatum > heute or r.vertrag_fix or r.rueckzahlung
                or r.betrag * c.erwarteter_betrag <= 0 or (r.contract_id is not None and r.contract_id not in ungeprueft)):
            continue
        if abs(abs(r.betrag) - erwartet) > erwartet * FOLGE_BETRAG:
            continue
        m = muster(_to_dataclass(r))
        if not m or m in abgelehnt or _passt(c.schluessel, m):
            continue  # gleiche Gruppe: die kommt ohnehin als Nachzügler dazu
        if (r.iban_gegenpartei.strip().upper() in ibans and r.iban_gegenpartei.strip().lower() not in KEINE_IBAN) \
                or (r.glaeubiger_id and r.glaeubiger_id in glaeubiger):
            punkte = 1.0
        else:
            punkte = max((aehnlichkeit(n, g) for n in namen for g in (r.gegenpartei, paypal_merchant(_to_dataclass(r))) if g),
                         default=0.0)
        if punkte >= FOLGE_NAME:
            gruppen.setdefault(m, []).append((punkte, r))
    if not gruppen:
        return None
    m, treffer = max(gruppen.items(), key=lambda g: (max(p for p, _ in g[1]), max(r.buchungsdatum for _, r in g[1])))
    zeilen = sorted((r for _, r in treffer), key=lambda r: r.buchungsdatum)
    return {"muster": m, "buchungen": [{"id": r.id, "datum": r.buchungsdatum, "betrag": r.betrag,
                                        "gegenpartei": r.gegenpartei, "verwendungszweck": r.verwendungszweck}
                                       for r in zeilen]}


def nachfolger_uebernehmen(session: Session, c: ContractRow, muster_: str, heute: date) -> int:
    """Ja, derselbe Vertrag: Die Buchungen der neuen Schreibweise gehören dazu – jetzt und künftig."""
    f = finde_nachfolger(session, c, heute)
    if not f or f["muster"] != muster_:
        return 0
    ids = [b["id"] for b in f["buchungen"]]
    betroffen = {r.contract_id for r in session.scalars(select(TransactionRow).where(TransactionRow.id.in_(ids)))
                 if r.contract_id}
    session.execute(update(TransactionRow).where(TransactionRow.id.in_(ids))
                    .values(contract_id=c.id, vertrag_fix=True))
    session.flush()
    for cid in betroffen:  # der Vorschlag, den die Erkennung daraus gebaut hatte, ist damit erledigt
        o = session.get(ContractRow, cid)
        if o and not o.gilt and not session.scalar(select(func.count()).select_from(TransactionRow)
                                                   .where(TransactionRow.contract_id == cid)):
            o.entfernt = True
    sync_contracts(session, heute)
    return len(ids)


def _passt(schluessel: str | None, m: str) -> bool:
    """Gehört die Kennung eines Vertrags zum Muster (gleiche Gruppe, mit oder ohne Betrags-Anhang)?"""
    return bool(schluessel) and (schluessel == m or schluessel.startswith(m + "|"))


def _bisheriger_vertrag(d, by_obj: dict, nach_id: dict[int, ContractRow]) -> ContractRow | None:
    """Der erkannte Vertrag, dem diese Buchungen schon gehören: ein bestätigter, sobald er einen spürbaren Teil
    davon hält (er soll nie verwaisen, nur weil die Erkennung die Gruppe jetzt anders schneidet) – sonst der,
    dem die Mehrheit zugeordnet ist."""
    ids = Counter(by_obj[id(t)].contract_id for t in d.transaktionen)
    ids.pop(None, None)
    bestaetigte = [(n, cid) for cid, n in ids.items() if cid in nach_id and nach_id[cid].gilt and not nach_id[cid].entfernt
                   and n * 4 >= len(d.transaktionen)]
    if bestaetigte:
        return nach_id[max(bestaetigte)[1]]
    if not ids:
        return None
    cid, anzahl = ids.most_common(1)[0]
    return nach_id.get(cid) if anzahl * 2 > len(d.transaktionen) else None


def ist_rueckzahlung(c: ContractRow, r: TransactionRow) -> bool:
    """Geld, das von einem Ausgaben-Vertrag zurückkam (Erstattung, auf der Vertragsseite „Rückzahlung eintragen“):
    gehört zum Vertrag, ist aber keine Zahlung – es ändert weder Termin noch erwarteten Betrag."""
    return bool(r.rueckzahlung) and r.betrag > 0 and c.typ == "ausgabe"


def zahlung_anrechnen(c: ContractRow, r: TransactionRow) -> None:
    """Eine spätere Zahlung zählt für den Vertrag: letzte Zahlung, nächster Termin und – wenn der Betrag in etwa
    passt – der neue erwartete Betrag. Eine einmalig ganz andere Summe (Gutschrift, Nachzahlung) ändert ihn nicht."""
    if ist_rueckzahlung(c, r):
        return
    if c.letzte_zahlung and r.buchungsdatum <= c.letzte_zahlung:
        return
    c.letzte_zahlung = r.buchungsdatum
    c.naechste_faelligkeit = naechster_termin(r.buchungsdatum, c.turnus)
    c.vorkommen = (c.vorkommen or 0) + 1
    if c.betrag_fix:  # der Betrag steht fest – nur Termine laufen weiter
        return
    alt, neu = abs(c.erwarteter_betrag), abs(r.betrag)
    vorher, c.betrag_gestiegen, c.vorheriger_betrag = c.erwarteter_betrag, False, None
    if (c.kategorie in SCHWANKENDE_ERTRAEGE or c.kategorie == "Lohn / Gehalt"
            or r.betrag * c.erwarteter_betrag <= 0 or abs(neu - alt) > alt * SCHWANKUNG_MAX):
        return
    c.erwarteter_betrag = r.betrag
    if abs(neu - alt) > alt * PRICE_CHANGE_THRESHOLD:
        c.betrag_gestiegen, c.vorheriger_betrag = neu > alt, vorher


def netto_nachfuehren(session: Session, c: ContractRow, zuruecksetzen: bool = False) -> None:
    """Rückzahlungen gehören zu der Zahlung, auf die sie folgen: Kam nach der letzten Zahlung Geld zurück, ist der
    Betrag des Vertrags, was unterm Strich gezahlt wurde (72 € minus 42,10 € Erstattung = 29,90 €). Die nächste
    Zahlung ohne Rückzahlung setzt ihn wieder auf ihren eigenen Betrag. Ein vom Nutzer festgelegter Betrag bleibt.
    Regelmäßige Rückzahlungen (rueckzahlungen.py) ändern ihn nicht, sie mindern den eigenen Anteil."""
    if c.betrag_fix or c.typ != "ausgabe" or c.entfernt:
        return
    zeilen = list(session.scalars(select(TransactionRow).where(TransactionRow.contract_id == c.id)
                                  .order_by(TransactionRow.buchungsdatum, TransactionRow.id)))
    zahlungen = [r for r in zeilen if r.betrag < 0 and not ist_rueckzahlung(c, r)]
    if not zahlungen:
        return
    netto = {r.id: r.betrag for r in zahlungen}
    for rz in (r for r in zeilen if ist_rueckzahlung(c, r) and r.rueckzahlung_id is None):
        davor = [z for z in zahlungen if z.buchungsdatum <= rz.buchungsdatum]
        if davor:
            netto[davor[-1].id] += rz.betrag
    letzte = zahlungen[-1]
    if netto[letzte.id] == letzte.betrag:  # nach der letzten Zahlung kam nichts zurück
        if zuruecksetzen and c.quelle == "manuell":  # die Erkennung stellt den Betrag bei erkannten Verträgen selbst zurück
            c.erwarteter_betrag = letzte.betrag
        return
    if netto[letzte.id] >= 0:  # mehr zurück als gezahlt: der Betrag wird nicht zum Guthaben
        return
    vorher = netto[zahlungen[-2].id] if len(zahlungen) > 1 else None
    c.erwarteter_betrag = netto[letzte.id]
    if vorher and abs(netto[letzte.id] - vorher) > abs(vorher) * PRICE_CHANGE_THRESHOLD:
        c.betrag_gestiegen, c.vorheriger_betrag = abs(netto[letzte.id]) > abs(vorher), vorher
    else:
        c.betrag_gestiegen, c.vorheriger_betrag = False, None


def _zahlungen_nachfuehren(vertraege: list[ContractRow], rows: list[TransactionRow], by_obj: dict,
                           txs: list) -> None:
    """Die Erkennung sieht nur die gleichmäßige Reihe. Zahlungen danach mit anderem Betrag oder von einer anderen
    Karte gehören trotzdem zum Vertrag – sonst gilt er als überfällig, obwohl gezahlt wurde.
    Es zählen: von Hand zugeordnete Buchungen und, bei bestätigten Verträgen, Buchungen derselben Gruppe
    (gleicher Empfänger, gleiches Mandat …) rund um den erwarteten Termin."""
    muster_von = {id(by_obj[id(t)]): muster(t) for t in txs}
    zugeordnet: dict[int, list[TransactionRow]] = {}
    frei: dict[str, list[TransactionRow]] = {}
    for r in rows:
        if r.contract_id is not None:
            zugeordnet.setdefault(r.contract_id, []).append(r)
        elif not r.vertrag_fix and muster_von[id(r)]:
            frei.setdefault(muster_von[id(r)], []).append(r)

    kandidaten: dict[int, list[TransactionRow]] = {}
    gueltig = [c for c in vertraege if c.gilt and c.letzte_zahlung and not c.nicht_mehr_erkannt]
    for c in vertraege:
        if not c.letzte_zahlung:
            continue
        meine = sorted((r for r in zugeordnet.get(c.id, []) if not ist_rueckzahlung(c, r)),
                       key=lambda r: r.buchungsdatum)
        for r in meine:
            zahlung_anrechnen(c, r)
        if c in gueltig:
            # woran Zahlungen dieses Vertrags zu erkennen sind: seine Gruppe, die der letzten Zahlung und die der von Hand zugeordneten
            erkennbar = {m for m in frei if _passt(c.schluessel, m)} | {
                muster_von[id(r)] for r in meine if (r.vertrag_fix or r is meine[-1]) and muster_von[id(r)] in frei}
            kandidaten[c.id] = [r for m in erkennbar for r in frei[m]]
    for c in gueltig:
        mitbewerber = [o for o in gueltig if o is not c]
        while True:
            faellig = naechster_termin(c.letzte_zahlung, c.turnus)
            toleranz = timedelta(days=TURNI[c.turnus][2])
            ab, bis = faellig - toleranz, naechster_termin(faellig, c.turnus) - toleranz
            passend = [r for r in kandidaten[c.id]
                       if r.contract_id is None and c.letzte_zahlung < r.buchungsdatum and ab <= r.buchungsdatum < bis
                       and r.betrag * c.erwarteter_betrag > 0
                       # laufen zwei bestätigte Verträge über denselben Empfänger, zählt der mit dem näheren Betrag
                       and not any(r in kandidaten[o.id] and abs(o.erwarteter_betrag - r.betrag)
                                   < abs(c.erwarteter_betrag - r.betrag) for o in mitbewerber)]
            if not passend:
                break
            r = min(passend, key=lambda r: (abs((r.buchungsdatum - faellig).days), r.buchungsdatum))
            r.contract_id = c.id
            if c.kategorie not in FALLBACK.values():
                r.kategorie = r.kategorie or c.kategorie
            zahlung_anrechnen(c, r)


def _eigene_vertraege_fuellen(session: Session, eigene: list[ContractRow], by_obj: dict, txs: list) -> set[str]:
    """Selbst angelegte Verträge sammeln alle Buchungen ein, die zu ihrem Muster passen – auch ältere und künftige.
    Fehlt das Muster noch, ergibt es sich aus der zuletzt von Hand zugeordneten Buchung."""
    session.flush()
    gruppen: dict[str, list] = {}
    for t in txs:
        m = muster(t)
        if m:
            gruppen.setdefault(m, []).append(by_obj[id(t)])
    for c in eigene:
        if c.muster or c.entfernt:
            continue
        zugeordnet = [(t, r) for t, r in ((t, by_obj[id(t)]) for t in txs)
                      if r.contract_id == c.id and not ist_rueckzahlung(c, r)]
        if zugeordnet:
            c.muster = muster(max(zugeordnet, key=lambda p: p[1].buchungsdatum)[0])
    for c in eigene:
        if not c.muster or c.entfernt:
            continue
        passend = [r for r in gruppen.get(c.muster, []) if r.rueckzahlung_id is None]
        for r in passend:
            if not r.vertrag_fix and (r.contract_id is None or r.contract_id not in {e.id for e in eigene}):
                r.contract_id = c.id
                if c.kategorie not in FALLBACK.values():
                    r.kategorie = r.kategorie or c.kategorie
        meine = sorted((r for r in passend if r.contract_id == c.id and not ist_rueckzahlung(c, r)),
                       key=lambda r: r.buchungsdatum)
        if meine:
            c.vorkommen = len({r.buchungsdatum for r in meine})
            if not c.letzte_zahlung or meine[-1].buchungsdatum >= c.letzte_zahlung:
                c.letzte_zahlung = meine[-1].buchungsdatum
                c.naechste_faelligkeit = max(c.naechste_faelligkeit, naechster_termin(c.letzte_zahlung, c.turnus))
    return {c.muster for c in eigene if c.muster and not c.entfernt}


def contract_status(c: ContractRow, today: date | None = None) -> tuple[str, int]:
    """Status zur Laufzeit, damit „X Tage überfällig“ auch ohne neuen Import stimmt."""
    today = today or date.today()
    if c.nicht_mehr_erkannt:
        return "inaktiv", 0
    if c.quelle == "manuell" or c.letzte_zahlung is None:
        return "aktiv", 0
    _, status, tage = compute_status(c.turnus, c.letzte_zahlung, today)
    return status, tage


def melde_vertragsereignisse(notifier, session: Session, erg: SyncErgebnis, heute: date, push: bool = True) -> None:
    for c in erg.rhythmus:
        notifier.hinweis(session, "rhythmus", f"{c.name}: neuer Rhythmus?",
                         f"Die letzten Zahlungen kamen {TURNUS_TEXT[c.turnus_vorschlag]} (bisher {TURNUS_TEXT[c.turnus]}).",
                         link=f"#/vertrag/{c.id}", schluessel=f"rhythmus|{c.id}|{c.turnus_vorschlag}", push=push)
    for c, f in erg.nachfolger:
        notifier.hinweis(session, "gleicher_vertrag", f"Ist das derselbe Vertrag wie {c.name}?",
                         f"{euro(abs(f['buchungen'][-1]['betrag']))} am {f['buchungen'][-1]['datum']:%d.%m.%Y} sieht fast "
                         "genauso aus – bitte bestätigen oder ablehnen.",
                         link=f"#/vertrag/{c.id}", schluessel=f"gleich|{c.id}|{f['muster']}", push=push)
    for c in erg.neu:
        # Nur wirklich neue Verträge melden – nicht alles, was beim ersten Import der Historie auftaucht.
        if c.letzte_zahlung and (heute - c.letzte_zahlung).days <= 40:
            notifier.hinweis(session, "neuer_vertrag", f"Ist {c.name} ein Vertrag?",
                             f"{euro(abs(c.erwarteter_betrag))} {TURNUS_TEXT[c.turnus]} – bitte bestätigen oder ablehnen.",
                             link="#/vertraege", schluessel=f"neu|{c.id}", push=push)
    for c in erg.erhoeht:
        notifier.hinweis(session, "betrag_gestiegen", f"{c.name} ist teurer geworden",
                         f"{euro(abs(c.vorheriger_betrag))} → {euro(abs(c.erwarteter_betrag))}",
                         link=f"#/vertrag/{c.id}", schluessel=f"erhoehung|{c.id}|{c.letzte_zahlung}", push=push)


def pruefe_ueberfaellig(notifier, session: Session, heute: date, push: bool = True) -> None:
    for c in session.scalars(select(ContractRow).where(ContractRow.entfernt.is_(False),
                                                       ContractRow.quelle == "auto")):
        status, tage = contract_status(c, heute)
        if status != "ueberfaellig" or not c.gilt:
            continue
        titel = f"{c.name}: Zahlung überfällig" if c.typ == "ausgabe" else f"{c.name}: Eingang überfällig"
        notifier.hinweis(session, "ueberfaellig", titel,
                         f"Erwartet am {c.naechste_faelligkeit:%d.%m.%Y} – seit {tage} Tagen offen.",
                         link=f"#/vertrag/{c.id}", schluessel=f"ueberfaellig|{c.id}|{c.naechste_faelligkeit}",
                         push=push)
    rueckzahlungen.nachfuehren(session, heute)  # lange ausgebliebene zählen nicht mehr
    vertraege = {c.id: c for c in session.scalars(select(ContractRow).where(ContractRow.entfernt.is_(False)))}
    for r in rueckzahlungen.regeln(session):
        naechste, stand, tage = rueckzahlungen.status(r, heute)
        c = vertraege.get(r.contract_id)
        if (stand != "ueberfaellig" or c is None or contract_status(c, heute)[0] == "inaktiv"
                or (c.gekuendigt_zum and naechste > c.gekuendigt_zum)):
            continue
        notifier.hinweis(session, "ueberfaellig", f"{c.name}: Rückzahlung fehlt",
                         f"{euro(r.betrag)} von {r.name}, erwartet am {naechste:%d.%m.%Y}.", link=f"#/vertrag/{c.id}",
                         schluessel=f"rueckzahlung|{r.id}|{naechste}", push=push)


FRIST_TEXT = {"tage": ("Tag", "Tage"), "wochen": ("Woche", "Wochen"), "monate": ("Monat", "Monate")}


def kuendigung(c: ContractRow, heute: date) -> dict | None:
    """Bis wann muss gekündigt sein – und zu wann endet der Vertrag dann?
    Mit Laufzeitende: Ende minus Frist; ist der Termin verpasst und der Vertrag verlängert sich, gilt die nächste
    Runde. Ohne Laufzeitende: jederzeit kündbar, der Vertrag endet nach Ablauf der Frist."""
    if not c.frist_wert and not c.laufzeit_bis:
        return None

    def vor(ende: date) -> date:
        if not c.frist_wert:
            return ende
        if c.frist_einheit == "monate":
            return add_months(ende, -c.frist_wert)
        return ende - timedelta(days=c.frist_wert * (7 if c.frist_einheit == "wochen" else 1))

    frist = (f"{c.frist_wert} {FRIST_TEXT.get(c.frist_einheit, FRIST_TEXT['tage'])[c.frist_wert != 1]}"
             if c.frist_wert else None)
    if not c.laufzeit_bis:
        nach = (add_months(heute, c.frist_wert) if c.frist_einheit == "monate"
                else heute + timedelta(days=c.frist_wert * (7 if c.frist_einheit == "wochen" else 1)))
        return {"frist": frist, "kuendigen_bis": None, "ende": nach, "tage": None, "jederzeit": True, "verpasst": False}
    ende, n = c.laufzeit_bis, 0
    while vor(ende) < heute and c.verlaengerung_monate and n < 600:
        ende, n = add_months(c.laufzeit_bis, (n + 1) * c.verlaengerung_monate), n + 1
    bis = vor(ende)
    return {"frist": frist, "kuendigen_bis": bis, "ende": ende, "tage": (bis - heute).days, "jederzeit": False,
            "verpasst": bis < heute}


def pruefe_kuendigungen(notifier, session: Session, heute: date, push: bool = True) -> None:
    """Wer einen Vertrag kündigen will, wird 30, 7 und 1 Tag vor dem letzten Termin erinnert (je einmal)."""
    for c in session.scalars(select(ContractRow).where(ContractRow.entfernt.is_(False), ContractRow.kuendigen.is_(True))):
        if c.gekuendigt_zum:
            continue  # erledigt
        k = kuendigung(c, heute)
        if k is None or k["jederzeit"]:
            # jederzeit kündbar (oder nichts eingetragen): eine Woche vor der nächsten Abbuchung erinnern –
            # bei eingetragener Frist entsprechend früher, damit die Kündigung noch vor dieser Abbuchung greift
            bis = c.naechste_faelligkeit - ((k["ende"] - heute) if k else timedelta(0))
            if c.naechste_faelligkeit < heute or (bis - heute).days > 7:
                continue
            notifier.hinweis(session, "kuendigen", f"{c.name} kündigen",
                             f"Die nächste Abbuchung kommt am {c.naechste_faelligkeit:%d.%m.%Y}"
                             + (f" – Kündigungsfrist {k['frist']}." if k else "."),
                             link=f"#/vertrag/{c.id}", schluessel=f"kuendigen|{c.id}|{c.naechste_faelligkeit}", push=push)
            continue
        tage = k["tage"]
        if k["verpasst"] or tage > 30:
            continue
        stufe = 1 if tage <= 1 else 7 if tage <= 7 else 30
        wann = "heute" if tage == 0 else "morgen" if tage == 1 else f"in {tage} Tagen"
        notifier.hinweis(session, "kuendigen", f"{c.name}: Kündigung bis {k['kuendigen_bis']:%d.%m.%Y}",
                         f"Letzter Termin {wann} – sonst läuft der Vertrag bis {k['ende']:%d.%m.%Y}"
                         + (" weiter." if c.verlaengerung_monate else "."),
                         link=f"#/vertrag/{c.id}", schluessel=f"kuendigen|{c.id}|{k['kuendigen_bis']}|{stufe}", push=push)


def account_saldo(session: Session, account: Account) -> Decimal | None:
    if account.quelle == "manuell":  # manuelle Konten: Saldo = Summe der Buchungen
        betraege = session.scalars(select(TransactionRow.betrag).where(
            TransactionRow.account_id == account.id, TransactionRow.waehrung == (kuerzel(account.waehrung) or EURO)))
        return sum(betraege, Decimal(0))
    snap = session.scalar(select(Balance).where(Balance.account_id == account.id)
                          .order_by(Balance.datum.desc()).limit(1))
    return snap.saldo if snap else None
