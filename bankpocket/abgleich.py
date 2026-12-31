"""Ist das dieselbe Buchung? Abruf, CSV-Datei und ein zweites Konto nennen dieselbe Zahlung oft mit anderem Text.

Verglichen werden immer alle Buchungen eines Tages mit gleichem Betrag und gleicher Währung zusammen. So hängt das
Ergebnis nicht davon ab, welche die Bank zuerst nennt. Verbunden wird nur, was sich eindeutig zuordnen lässt. Sonst
bleiben beide stehen und es gibt eine Frage: Eine doppelte Buchung sieht man, eine fehlende nicht.

Eine Buchung ist hier alles mit gegenpartei, verwendungszweck, iban_gegenpartei und mandatsreferenz."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Hashable, Iterable
from dataclasses import dataclass, field
from functools import cached_property

from .contracts import _paypal_haendler, haendler_schluessel

# Sagt nichts darüber, wer bezahlt wurde
_FUELLWOERTER = {"karte", "kartenzahlung", "girocard", "visa", "mastercard", "debit", "sepa", "lastschrift", "ueberweisung",
                 "kartenumsatz", "umsatz", "zahlung", "einkauf", "basislastschrift", "gutschrift", "debitkarte", "kreditkarte",
                 "debitkartenumsatz", "kreditkartenumsatz", "ec", "maestro", "kaufumsatz", "dauerauftrag"}
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_RE_DATUM = re.compile(r"\d{4}-\d{2}-\d{2}(?:[t ]\d{2}[:.]\d{2}(?:[:.]\d{2})?)?|\d{1,2}\.\d{1,2}\.(?:\d{2,4})?|\b\d{2}[:.]\d{2}(?:[:.]\d{2})?\b")
_RE_KARTENNUMMER = re.compile(r"(?:\w*karte\w*|card|visa|mastercard|girocard|maestro)(?:\W*(?:nr|nummer|no))?\W*[\dx*]{4}[\dx* ]*")
SICHER = 100


def _klein(text: str | None) -> str:
    return (text or "").lower().translate(_UMLAUTE)


def _glatt(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", _klein(text))


def _kennzeichen(text: str | None) -> str:
    """IBAN oder Mandat ohne Leer- und Sonderzeichen."""
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


class Merkmale:
    def __init__(self, t, eigene: Collection[str] = ()) -> None:
        self.t = t
        self.iban, self.mandat = _kennzeichen(t.iban_gegenpartei), _kennzeichen(t.mandatsreferenz)
        if self.iban in eigene:
            self.iban = ""

    @cached_property
    def namen(self) -> frozenset[str]:
        schluessel = haendler_schluessel(self.t.gegenpartei or "", self.t.verwendungszweck or "")
        return frozenset(schluessel.translate(_UMLAUTE).split()) - _FUELLWOERTER

    @cached_property
    def name(self) -> str:
        return _glatt(self.t.gegenpartei)

    @cached_property
    def zweck(self) -> str:
        return _glatt(self.t.verwendungszweck)

    @cached_property
    def _zweck_ohne_beiwerk(self) -> list[str]:
        """Wörter im Verwendungszweck ohne Datum, Uhrzeit, Kartennummer und Wörter wie „Kartenzahlung“."""
        text = _RE_KARTENNUMMER.sub(" ", _RE_DATUM.sub(" ", _klein(self.t.verwendungszweck)))
        return [w for w in re.findall(r"[a-z0-9]+", text) if w not in _FUELLWOERTER]

    @cached_property
    def zweckwoerter(self) -> frozenset[str]:
        return frozenset(self._zweck_ohne_beiwerk)

    @cached_property
    def zweck_sagt_etwas(self) -> bool:
        return len("".join(self._zweck_ohne_beiwerk)) >= 12

    @cached_property
    def nummern(self) -> frozenset[str]:
        """Bestell-, Rechnungs- oder Kundennummern: Die gibt es bei zwei Händlern nicht zufällig gleich."""
        return frozenset(w for w in self.zweckwoerter if len(w) >= 6 and sum(z.isdigit() for z in w) >= 4)

    @cached_property
    def paypal(self) -> bool:
        return "paypal" in self.namen or _paypal_haendler(self.t.gegenpartei or "", self.t.verwendungszweck or "") is not None


def _verschieden(a: str, b: str) -> bool:
    return bool(a and b) and a not in b and b not in a  # manche Exporte kürzen oder nennen nur die Kontonummer


def eigene_ibans(buchungen: Iterable, *bekannt: str | None) -> frozenset[str]:
    """Manche Exporte nennen in jeder Zeile die IBAN des eigenen Kontos statt der des Empfängers. Die sagt nichts."""
    zeilen, namen = Counter(), defaultdict(set)
    for t in buchungen:
        if iban := _kennzeichen(t.iban_gegenpartei):
            zeilen[iban] += 1
            namen[iban].add(_glatt(t.gegenpartei))
    return frozenset({_kennzeichen(i) for i in bekannt if i}
                     | {i for i, n in zeilen.items() if len(namen[i]) >= 3 and n > zeilen.total() / 2})


def vertraeglich(a, b, eigene: Collection[str] = ()) -> bool:
    """Bei gleichem Text: Sprechen Mandat und IBAN dagegen, sind es zwei Buchungen."""
    a, b = Merkmale(a, eigene), Merkmale(b, eigene)
    return not (_verschieden(a.mandat, b.mandat) or _verschieden(a.iban, b.iban))


def beleg(a: Merkmale, b: Merkmale) -> int | None:
    """Wie viel dafür spricht, dass a und b dieselbe Zahlung sind. Ab SICHER genügt es, None: ausgeschlossen."""
    if _verschieden(a.mandat, b.mandat):
        return None
    punkte, sicher = 0, False
    gleicher_name = bool(a.namen and b.namen) and (a.namen <= b.namen or b.namen <= a.namen)
    if gleicher_name:  # „Bäckerei“ und „BAECKEREI KARTE“
        punkte, sicher = 40 if a.namen == b.namen else 30, True
    elif not (a.paypal or b.paypal) and min(len(a.name), len(b.name)) >= 10 and (a.name.startswith(b.name) or b.name.startswith(a.name)):
        punkte, sicher = 30, True  # abgeschnitten
    elif any(x.namen and not y.namen and x.namen <= y.zweckwoerter for x, y in ((a, b), (b, a))):
        punkte, sicher = 30, True  # „Kartenzahlung“ als Name, der Händler steht im Verwendungszweck
    if (a.mandat and a.mandat == b.mandat) or (a.iban and a.iban == b.iban):
        punkte += 20
        # Hinter IBAN und Mandat von PayPal stehen viele Händler
        sicher = sicher or not (a.paypal or b.paypal)
    if a.zweck and a.zweck == b.zweck:
        punkte += 15
        # Ohne passenden Namen genügt ein gleicher Text nur, wenn er mehr sagt als „Kartenzahlung“
        sicher = sicher or (a.zweck_sagt_etwas and (not a.namen or not b.namen or bool(a.nummern)))
    if (a.name, a.zweck) == (b.name, b.zweck):
        sicher = True
    punkte += min(10, sum(len(w) >= 4 for w in a.zweckwoerter & b.zweckwoerter))
    if _verschieden(a.iban, b.iban):  # etwa „Sparen“ auf zwei eigene Konten
        sicher = False
    return punkte + (SICHER if sicher else 0)


@dataclass
class Ergebnis:
    paare: dict[Hashable, Hashable] = field(default_factory=dict)  # neue Buchung → dieselbe vorhandene
    fragen: dict[Hashable, list] = field(default_factory=dict)  # neue Buchung → vorhandene, die es sein könnten


def _austauschbar(neue: list[Merkmale], da: list[Merkmale]) -> bool:
    """Mehrere gleich gute Paare: Ist egal, wer zu wem kommt, weil nichts Falsches stehen bliebe? Ja bei drei Einkäufen
    in derselben Bäckerei, nein bei zwei Filialen, die eine Datei nur „Shop“ nennt."""
    if any(len({m.namen for m in seite}) > 1 for seite in (neue, da)):
        return False
    return len(neue) <= len(da) or len({m.zweck for m in neue}) == 1 or not any(m.zweckwoerter for m in da)


def tagesgruppen(neue: Iterable[tuple[Hashable, object]], vorhandene: Iterable[tuple[Hashable, object]],
                 waehrung: Callable = lambda t: t.waehrung) -> list[tuple[list, list]]:
    """(neue, vorhandene) je Datum, Betrag und Währung, soweit es beide gibt."""
    da, neu = defaultdict(list), defaultdict(list)
    for k, r in vorhandene:
        da[r.buchungsdatum, r.betrag, r.waehrung].append((k, r))
    for k, t in neue:
        neu[t.buchungsdatum, t.betrag, waehrung(t)].append((k, t))
    return [(liste, da[k]) for k, liste in neu.items() if k in da]


def zuordnen(neue: Iterable[tuple[Hashable, object]], vorhandene: Iterable[tuple[Hashable, object]],
             eigene: Collection[str] = ()) -> Ergebnis:
    """Buchungen gleichen Datums, Betrags und gleicher Währung einander zuordnen, jede höchstens einmal.
    Das stärkste Paar zuerst; was sich nicht eindeutig zuordnen lässt, wird zur Frage."""
    offen = {k: Merkmale(t, eigene) for k, t in neue}
    frei = {k: Merkmale(t, eigene) for k, t in vorhandene}
    punkte = {(n, v): p for n, a in offen.items() for v, b in frei.items() if (p := beleg(a, b)) is not None}
    erg = Ergebnis()
    unklar: set[Hashable] = set()
    kanten = {k: p for k, p in punkte.items() if p >= SICHER}
    while kanten:
        beste = max(kanten.values())
        n0, v0 = next(k for k, p in kanten.items() if p == beste)
        gruppe_n, gruppe_v = {n0}, {v0}
        while True:  # alles, was über gleich gute Paare zusammenhängt
            mehr = [(n, v) for (n, v), p in kanten.items() if p == beste and (n in gruppe_n) != (v in gruppe_v)]
            if not mehr:
                break
            gruppe_n |= {n for n, _ in mehr}
            gruppe_v |= {v for _, v in mehr}
        ns, vs = [n for n in offen if n in gruppe_n], [v for v in frei if v in gruppe_v]
        if all(kanten.get((n, v)) == beste for n in ns for v in vs) and _austauschbar([offen[n] for n in ns], [frei[v] for v in vs]):
            paare = list(zip(ns, vs))
            erg.paare.update(paare)
            weg_n, weg_v = {n for n, _ in paare}, {v for _, v in paare}
        else:
            unklar |= gruppe_n
            weg_n, weg_v = gruppe_n, gruppe_v
        kanten = {(n, v): p for (n, v), p in kanten.items() if n not in weg_n and v not in weg_v}
    vergeben = set(erg.paare.values())
    gefragt: dict[Hashable, int] = {}
    for n in offen:
        if n in erg.paare:
            continue
        moeglich = [v for v in frei if v not in vergeben and (n, v) in punkte]
        if moeglich:  # erst die wahrscheinlichste; bei Gleichstand eine, nach der noch nicht gefragt wird
            moeglich.sort(key=lambda v: (-punkte[n, v], gefragt.get(v, 0)))
            gefragt[moeglich[0]] = gefragt.get(moeglich[0], 0) + 1
            erg.fragen[n] = moeglich
    return erg
