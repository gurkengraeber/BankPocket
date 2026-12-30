"""Umbuchungen zwischen eigenen Konten paaren: Abgang hier, Zugang dort.

Sichere Paare verbindet BankPocket selbst, unsichere legt es zur Bestätigung vor. Ein Paar besteht immer aus
zwei Buchungen auf verschiedenen eigenen Konten mit entgegengesetztem, gleich hohem Betrag in zeitlicher Nähe.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .contracts import BEITRAG, FALLBACK, aehnlichkeit, categorize, paypal_merchant
from .db import Account, ContractRow, TransactionRow
from .waehrung import EURO

FENSTER_TAGE = 5  # so lange kann eine Überweisung zwischen zwei Banken unterwegs sein
PAYPAL_EINZUG_TAGE = 10  # so spät nach dem Einkauf bucht PayPal ihn vom Bankkonto ab (Wochenenden, Feiertage)
SICHER, FRAGEN = 80, 55  # ab hier automatisch paaren bzw. nachfragen
# Kategorien, die einer Umbuchung nicht widersprechen (Sparplan-Einzahlung, Geld abheben)
NEUTRAL = {*FALLBACK.values(), "Sparen", "Bargeld", "Umbuchung"}
_HINWEISE = ("umbuchung", "übertrag", "uebertrag", "eigene", "einzahlung", "auszahlung", "transfer", "payment")
_QUELLE_NAME = {"trade_republic": "trade republic", "norwegian": "norwegian", "consorsbank": "consors", "ing": "ing",
                "paypal": "paypal", "binance": "binance", "n26": "n26", "revolut": "revolut", "commerzbank": "commerzbank",
                "santander": "santander", "bunq": "bunq", "wise": "wise"}

# Aus diesen Wörtern besteht im PayPal-Konto die Gegenseite einer Abbuchung oder Auszahlung (kein Händler, keine Person)
_PAYPAL_AUSGLEICH = {"paypal", "bank", "bankkonto", "konto", "account", "pp", "lastschrift", "bankgutschrift", "gutschrift",
                     "guthaben", "aufladung", "abbuchung", "allgemeine", "withdrawal", "deposit", "auf", "vom", "von",
                     "aufs", "to", "from", "your", *_HINWEISE}
_WORT = re.compile(r"[^\W\d_]+")


def _nur_ausgleich(text: str) -> bool:
    """Nennt der Text nur den Zahlungsweg? Ganze Wörter zählen: „Bankole“ ist eine Person, keine Bank."""
    return set(_WORT.findall(text)) <= _PAYPAL_AUSGLEICH


def _ist_ausgleich(t: TransactionRow) -> bool:
    """Ohne Namen darf auch der Verwendungszweck nicht nach einer Person oder einem Händler klingen."""
    partei = (t.gegenpartei or "").strip().lower()
    return partei.startswith("paypal europe") or _nur_ausgleich(partei or (t.verwendungszweck or "").lower())


def _gleicher_name(a: str | None, b: str | None) -> bool:
    return bool(a and b) and aehnlichkeit(a, b) >= 0.8


def _paypal_ausgleich(a: TransactionRow, b: TransactionRow, konten: dict[int, Account], abstand: int) -> int:
    """PayPal zieht einen Einkauf vom Bankkonto ein: Dort steht „PayPal … Ihr Einkauf bei X“, im PayPal-Konto der
    Einkauf selbst und eine Gutschrift in gleicher Höhe. Abbuchung und Gutschrift gehören zusammen, sonst zählt der
    Einkauf doppelt – auch wenn die Abbuchung einen Händler nennt. Ebenso Auszahlungen aufs Bankkonto."""
    if konten[a.account_id].quelle == "paypal":
        a, b = b, a
    if (konten[b.account_id].quelle != "paypal" or konten[a.account_id].quelle == "paypal"
            or "paypal" not in (a.gegenpartei or "").lower()):
        return 0
    if _ist_ausgleich(b):
        return SICHER + 2 * (FENSTER_TAGE - abstand)
    return FRAGEN  # Geld von einer Person oder Erstattung eines Händlers in gleicher Höhe? Lieber nachfragen


def paypal_einkauf(s: Session, abbuchung: TransactionRow, gutschrift: TransactionRow) -> TransactionRow | None:
    """Der Einkauf im PayPal-Konto, den die Abbuchung vom Bankkonto bezahlt hat. Gehört er schon zu einem anderen
    Vertrag, zählt er nur, wenn der bloß ein Vorschlag ist und die Abbuchung zu einem bestätigten gehört."""
    vertrag = s.get(ContractRow, abbuchung.contract_id)
    direkt = gutschrift.betrag < 0  # ohne Gutschrift zeigt die Abbuchung schon auf den Einkauf
    haendler = paypal_merchant(abbuchung) or ""
    passend = []
    for r in s.scalars(select(TransactionRow).where(
            TransactionRow.id == gutschrift.id if direkt else TransactionRow.betrag == -gutschrift.betrag,
            TransactionRow.account_id == gutschrift.account_id,
            TransactionRow.intern.is_(False), TransactionRow.vertrag_fix.is_(False),
            TransactionRow.buchungsdatum >= gutschrift.buchungsdatum - timedelta(days=FENSTER_TAGE),
            TransactionRow.buchungsdatum <= gutschrift.buchungsdatum + timedelta(days=FENSTER_TAGE))):
        bisher = s.get(ContractRow, r.contract_id) if r.contract_id else None
        if bisher is None or (vertrag is not None and vertrag.gilt and not bisher.gilt and not bisher.entfernt):
            passend.append(r)
    return max(passend, default=None, key=lambda r: (
        aehnlichkeit(haendler, r.gegenpartei or ""), -abs((r.buchungsdatum - gutschrift.buchungsdatum).days), -r.id))


def paypal_zuordnen(s: Session) -> int:
    """Abbuchungen von PayPal auf dem Bankkonto mit dem Einkauf im PayPal-Konto verbinden, damit er nur einmal zählt.

    PayPal bucht oft erst Tage später ab und liefert die Gutschrift dazu nicht immer mit. Maßgeblich ist darum der
    gleich hohe Einkauf kurz davor. Steht eine Gutschrift daneben, bildet sie mit der Abbuchung das Paar; sonst zeigt
    die Abbuchung direkt auf den Einkauf, der selbst weiter als Ausgabe zählt. Ist die Abbuchung kleiner als der Einkauf,
    kam der Rest aus dem PayPal-Guthaben; dann muss der Händler derselbe sein."""
    paypal = set(s.scalars(select(Account.id).where(Account.quelle == "paypal")))
    if not paypal:
        return 0
    s.flush()
    abbuchungen = [t for t in s.scalars(select(TransactionRow).where(
        TransactionRow.account_id.not_in(paypal), TransactionRow.betrag < 0, TransactionRow.waehrung == EURO,
        func.lower(TransactionRow.gegenpartei).contains("paypal")))
        if t.gegenbuchung_id or not t.intern_fix]  # von Hand als Umbuchung (oder nicht) festgelegt: so lassen
    vergeben = {t.gegenbuchung_id for t in abbuchungen if t.gegenbuchung_id}
    einkaeufe: dict = {}
    gutschriften: dict = {}
    for r in s.scalars(select(TransactionRow).where(TransactionRow.account_id.in_(paypal), TransactionRow.waehrung == EURO)):
        if r.betrag > 0:
            gutschriften.setdefault((r.account_id, r.betrag), []).append(r)
        elif not r.intern and not (r.gegenpartei and _nur_ausgleich(r.gegenpartei.lower())):
            einkaeufe.setdefault(r.betrag, []).append(r)

    # Jeder Einkauf gehört zu höchstens einer Abbuchung: erst gleicher Händler, dann der kürzeste Abstand
    moeglich = []
    direkt = {r.id for liste in einkaeufe.values() for r in liste} & vergeben
    for t in abbuchungen:
        if t.gegenbuchung_id in direkt:
            continue
        haendler = paypal_merchant(t) or ""
        for r in einkaeufe.get(t.betrag, []):
            tage = (t.buchungsdatum - r.buchungsdatum).days
            if (-1 <= tage <= PAYPAL_EINZUG_TAGE and r.id not in vergeben and r.id not in _abgelehnt(t)
                    and t.id not in _abgelehnt(r)):
                moeglich.append((not _gleicher_name(haendler, r.gegenpartei), abs(tage), t.id, r.id, t, r))
    paare = []
    for *_, t, r in sorted(moeglich, key=lambda m: m[:4]):
        if t.id not in vergeben and r.id not in vergeben:
            vergeben.update((t.id, r.id))
            paare.append((t, r))

    # Teilbeträge: Was vom Einkauf noch nicht abgebucht ist, begrenzt weitere Abbuchungen beim selben Händler
    rest = {r.id: -r.betrag for liste in einkaeufe.values() for r in liste}
    for _, r in paare:
        rest[r.id] = 0
    for t in abbuchungen:
        if t.gegenbuchung_id in direkt:
            rest[t.gegenbuchung_id] += t.betrag
    zugeordnet = {t.id for t, _ in paare}
    teile = []
    for t in abbuchungen:
        haendler = paypal_merchant(t)
        if t.id in zugeordnet or t.gegenbuchung_id in direkt or not haendler:
            continue
        for liste in einkaeufe.values():
            for r in liste:
                tage = (t.buchungsdatum - r.buchungsdatum).days
                if (-1 <= tage <= PAYPAL_EINZUG_TAGE and r.betrag < t.betrag and rest[r.id] >= -t.betrag
                        and r.id not in _abgelehnt(t) and t.id not in _abgelehnt(r)
                        and _gleicher_name(haendler, r.gegenpartei)):
                    teile.append((abs(tage), t.id, r.id, t, r))
    for *_, t, r in sorted(teile, key=lambda m: m[:3]):
        if t.id not in zugeordnet and rest[r.id] >= -t.betrag:
            zugeordnet.add(t.id)
            rest[r.id] += t.betrag
            paare.append((t, r))

    def daneben(t: TransactionRow, r: TransactionRow) -> list[TransactionRow]:
        return [g for g in gutschriften.get((r.account_id, -t.betrag), [])
                if abs((g.buchungsdatum - r.buchungsdatum).days) <= 1]

    # Steht derselbe Name immer wieder an der Gutschrift neben einem Einkauf, ist es der eigene
    namen = Counter(n for t, r in paare for n in {(g.gegenpartei or "").strip().lower() for g in daneben(t, r)})
    konten = {a.id: a for a in s.scalars(select(Account))}
    neu = 0
    for t, r in paare:
        if t.gegenbuchung_id:
            continue
        frei = [g for g in daneben(t, r) if g.gegenbuchung_id is None and g.id not in _abgelehnt(t) and t.id not in _abgelehnt(g)]
        sicher = [g for g in frei if g.intern or (not g.intern_fix and (
            _ist_ausgleich(g) or _gleicher_name(g.gegenpartei, r.gegenpartei)
            or namen[(g.gegenpartei or "").strip().lower()] >= 3))]
        gutschrift = min(sicher, default=None, key=lambda g: (abs((g.buchungsdatum - r.buchungsdatum).days), g.id))
        if gutschrift is not None:
            paaren(t, gutschrift)
            if t.betrag != r.betrag:  # Teilbetrag: der Einkauf ist nur über die Abbuchung zu finden
                t.gegenbuchung_id = r.id
        elif any(bewerten(t, g, konten) >= FRAGEN for g in frei):
            continue  # Gutschrift mit fremdem Namen: nachfragen
        else:
            t.gegenbuchung_id, t.intern, t.intern_fix = r.id, True, True
        neu += 1
    return neu


def _abgelehnt(t: TransactionRow) -> set[int]:
    return {int(x) for x in (t.paar_nein or "").split(",") if x}


def bewerten(a: TransactionRow, b: TransactionRow, konten: dict[int, Account]) -> int:
    """Wie sicher gehören a und b zusammen? 0, wenn sie gar nicht zusammenpassen können."""
    if a.account_id == b.account_id or a.betrag == 0 or a.betrag != -b.betrag or a.waehrung != b.waehrung or BEITRAG in (a.kategorie, b.kategorie):
        return 0
    abstand = abs((a.buchungsdatum - b.buchungsdatum).days)
    if abstand > FENSTER_TAGE or b.id in _abgelehnt(a) or a.id in _abgelehnt(b):
        return 0
    punkte = 40 + (10 if abstand <= 1 else -4 * (abstand - 1))
    if a.intern or b.intern:
        punkte += 25  # eine Seite gilt schon als Umbuchung (z. B. Einzahlung beim Broker, Kartenausgleich)
    ka, kb = konten[a.account_id], konten[b.account_id]
    if (kb.iban and a.iban_gegenpartei == kb.iban) or (ka.iban and b.iban_gegenpartei == ka.iban):
        punkte += 30
    for t, gegenkonto in ((a, kb), (b, ka)):
        text = f"{t.gegenpartei} {t.verwendungszweck} {t.buchungstext}".lower()
        name = _QUELLE_NAME.get(gegenkonto.quelle, "") or gegenkonto.name.lower()
        if (len(name) >= 3 and name in text) or any(h in text for h in _HINWEISE):
            punkte += 10
        if not t.intern:
            typ = "einnahme" if t.betrag > 0 else "ausgabe"
            kategorie = t.kategorie or categorize(t.gegenpartei, t.verwendungszweck, typ, buchungstext=t.buchungstext)
            if kategorie not in NEUTRAL:
                punkte -= 30  # erkannter Händler oder Vertrag – eher ein Zufall gleicher Beträge
    return max(punkte, _paypal_ausgleich(a, b, konten, abstand), 0)


def kandidaten(s: Session, t: TransactionRow, konten: dict[int, Account] | None = None) -> list[tuple[int, TransactionRow]]:
    """Mögliche Gegenbuchungen zu t, die wahrscheinlichste zuerst."""
    konten = konten or {a.id: a for a in s.scalars(select(Account))}
    rows = s.scalars(select(TransactionRow).where(
        TransactionRow.betrag == -t.betrag, TransactionRow.account_id != t.account_id,
        TransactionRow.gegenbuchung_id.is_(None),
        TransactionRow.buchungsdatum >= t.buchungsdatum - timedelta(days=FENSTER_TAGE),
        TransactionRow.buchungsdatum <= t.buchungsdatum + timedelta(days=FENSTER_TAGE)))
    bewertet = [(bewerten(t, r, konten), r) for r in rows]
    return sorted(((p, r) for p, r in bewertet if p > 0), key=lambda x: (-x[0], abs((x[1].buchungsdatum - t.buchungsdatum).days)))


def paaren(a: TransactionRow, b: TransactionRow) -> None:
    for t, gegen in ((a, b), (b, a)):
        t.gegenbuchung_id, t.intern, t.intern_fix = gegen.id, True, True


def loesen(s: Session, t: TransactionRow) -> None:
    gegen = s.get(TransactionRow, t.gegenbuchung_id) if t.gegenbuchung_id else None
    for x in (t, gegen):
        if x is not None:
            x.gegenbuchung_id = None


def vorschlaege(s: Session) -> list[tuple[int, TransactionRow, TransactionRow]]:
    """Alle denkbaren Paare (Abgang, Zugang) ohne Gegenbuchung – eindeutig zugeordnet, sicherste zuerst."""
    konten = {a.id: a for a in s.scalars(select(Account))}
    offen = list(s.scalars(select(TransactionRow).where(TransactionRow.betrag != 0,
                                                        TransactionRow.gegenbuchung_id.is_(None))))
    # Zugänge nach Betrag ablegen – so braucht es keine Datenbankabfrage je Abgang
    zugaenge: dict = {}
    for t in offen:
        if t.betrag > 0:
            zugaenge.setdefault(t.betrag, []).append(t)
    paare = []
    for a in (t for t in offen if t.betrag < 0):
        moeglich = sorted(((bewerten(a, b, konten), b) for b in zugaenge.get(-a.betrag, [])),
                          key=lambda x: (-x[0], abs((x[1].buchungsdatum - a.buchungsdatum).days)))
        moeglich = [m for m in moeglich if m[0] > 0]
        if not moeglich:
            continue
        punkte, b = moeglich[0]
        # Gibt es eine zweite, fast gleich gute Möglichkeit, ist nichts davon sicher
        if len(moeglich) > 1 and moeglich[1][0] >= punkte - 5:
            punkte = min(punkte, SICHER - 1)
        # Eine PayPal-Gutschrift ohne Namen kann auch Geld von jemandem sein – sicher nur mit passendem Einkauf daneben
        if (punkte >= SICHER and konten[b.account_id].quelle == "paypal" and not (b.gegenpartei or "").strip()
                and not any(t.account_id == b.account_id and t.betrag == a.betrag
                            and abs((t.buchungsdatum - b.buchungsdatum).days) <= FENSTER_TAGE for t in offen)):
            punkte = SICHER - 1
        paare.append((punkte, a, b))
    paare.sort(key=lambda p: -p[0])
    vergeben: set[int] = set()
    out = []
    for punkte, a, b in paare:  # jede Buchung nur in ihrem besten Paar
        if a.id in vergeben or b.id in vergeben:
            continue
        vergeben.update((a.id, b.id))
        out.append((punkte, a, b))
    return out


def automatisch_paaren(s: Session) -> int:
    """Sichere Paare verbinden. Gibt die Zahl der neuen Paare zurück; unsichere bleiben für die Rückfrage."""
    neu = paypal_zuordnen(s)
    s.flush()
    for punkte, a, b in vorschlaege(s):
        if punkte >= SICHER:
            paaren(a, b)
            neu += 1
    return neu


def offene_fragen(s: Session) -> list[tuple[int, TransactionRow, TransactionRow]]:
    return [(p, a, b) for p, a, b in vorschlaege(s) if FRAGEN <= p < SICHER]
