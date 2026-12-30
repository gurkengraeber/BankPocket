"""Lernt aus deinen Korrekturen: ein kleines Modell ohne KI-Dienst, das komplett auf dem eigenen Server läuft.

Es vergleicht Händlernamen über Buchstabenfolgen und arbeitet zweistufig:
- Von selbst einordnen (`kategorie`): nur, wenn der Name einem sehr ähnlich ist, den du schon eingeordnet hast,
  etwa mit Filialnummer, Ort oder abgekürzt. Hast du ähnliche Namen verschieden eingeordnet, bleibt die Buchung offen.
- Vorschlagen (`vorschlaege`): die wahrscheinlichsten Kategorien, auch für ganz neue Händler. Dafür zählen zusätzlich
  die eingebauten Stichworte. Das trifft oft daneben, deshalb wird es nur angeboten und nie übernommen.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .alltagsworte import ALLTAGSWORTE
from .contracts import (AUSGABEN_REGELN, BEITRAG, EINNAHMEN_REGELN, FALLBACK, _paypal_haendler, gelernt_setzen,
                        zuordnung)
from .db import Account, KeyValue, TransactionRow, kv_set

SCHALTER = "lernen_aus"  # in den Einstellungen gespeichert, wenn jemand das Lernen abschaltet
VERGESSEN = "lernen_vergessen"  # Stichworte gelöschter Regeln als JSON: [[typ, stichwort], …]
SICHER = 0.55  # ab dieser Ähnlichkeit wird von selbst eingeordnet
ABSTAND = 0.12  # so viel ähnlicher muss die beste Kategorie sein als die zweitbeste
EINIG = 0.75  # Anteil gleicher Entscheidungen, ab dem ein Händler als eindeutig gilt

VORSCHLAG_AB = 0.2  # weniger Ähnlichkeit ist Zufall („Süd“ und „Süddeutsche“)

_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
# Bezahldienste und Füllwörter, die nichts über den Händler sagen
_FUELLWORT = re.compile(r"\b(?:sumup|zettle|izettle|paypal|sagt danke|gmbh|mbh|ag|kg|ohg|ug|se|co|ek|ev|eg|fil|filiale|"
                        r"kartenzahlung|girocard|lastschrift|de|deu)\b")


def _klar(text: str) -> str:
    text = re.sub(r"[^a-z]+", " ", text.lower().translate(_UMLAUTE))
    return " ".join(_FUELLWORT.sub(" ", text).split())


def _teile(text: str) -> Counter[str]:
    """Buchstabenfolgen aus drei bis fünf Zeichen je Wort, mit Wortgrenzen."""
    teile: Counter[str] = Counter()
    for wort in text.split():
        w = f" {wort} "
        for n in (3, 4, 5):
            teile.update(w[i:i + n] for i in range(len(w) - n + 1))
    return teile


def _derselbe(bekannt: str, neu: str) -> bool:
    """Stecken alle Wörter des bekannten Namens im neuen, oder ist der neue ein abgeschnittener Anfang davon? So bleibt
    „Anna Muster“ jemand anderes als „Anna Beispiel“."""
    return set(bekannt.split()) <= set(neu.split()) or (" " in neu or " " not in bekannt) and bekannt.startswith(neu)


class _Suche:
    """Ähnlichkeit (0 bis 1) eines Texts zu bekannten Texten. Seltene Buchstabenfolgen zählen mehr als häufige."""

    def __init__(self, beispiele: Iterable[tuple[str, str]]):
        self.beispiele = list(dict.fromkeys(b for b in beispiele if b[0]))
        zerlegt = [_teile(text) for text, _ in self.beispiele]
        haeufig = Counter(t for teile in zerlegt for t in teile)
        self.anzahl = len(zerlegt)
        self.gewicht = {t: math.log((1 + self.anzahl) / (1 + n)) + 1 for t, n in haeufig.items()}
        self.register: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for i, teile in enumerate(zerlegt):
            for t, w in self._vektor(teile).items():
                self.register[t].append((i, w))

    def _vektor(self, teile: Counter[str]) -> dict[str, float]:
        selten = math.log(1 + self.anzahl) + 1  # unbekannte Folgen machen den Text unähnlicher
        v = {t: (1 + math.log(n)) * self.gewicht.get(t, selten) for t, n in teile.items()}
        laenge = math.sqrt(sum(w * w for w in v.values())) or 1.0
        return {t: w / laenge for t, w in v.items()}

    def _punkte(self, text: str) -> dict[int, float]:
        punkte: dict[int, float] = defaultdict(float)
        for t, w in self._vektor(_teile(text)).items():
            for i, v in self.register.get(t, ()):
                punkte[i] += w * v
        return punkte

    def rangfolge(self, text: str) -> list[str]:
        """Kategorien nach allen ähnlichen Beispielen zusammen, die beste zuerst. Hoch drei: Wenige sehr ähnliche
        zählen mehr als viele, die nur eine Silbe teilen."""
        summen: dict[str, float] = defaultdict(float)
        for i, p in self._punkte(text).items():
            summen[self.beispiele[i][1]] += p ** 3
        return sorted(summen, key=lambda k: (-summen[k], k))

    def je_kategorie(self, text: str) -> list[tuple[float, str, str]]:
        """Je Kategorie die höchste Ähnlichkeit und der Name, zu dem sie gehört, die beste zuerst."""
        beste: dict[str, tuple[float, str]] = {}
        for i, p in self._punkte(text).items():
            name, k = self.beispiele[i]
            beste[k] = max(beste.get(k, (0.0, "")), (p, name))
        return sorted(((p, k, name) for k, (p, name) in beste.items()), key=lambda x: (-x[0], x[1]))


def _vorwissen(typ: str) -> list[tuple[str, str]]:
    regeln = EINNAHMEN_REGELN if typ == "einnahme" else AUSGABEN_REGELN
    return [(_klar(w), k) for gruppen in (regeln, ALLTAGSWORTE[typ]) for k, worte in gruppen.items() for w in worte]


class Gelernt:
    """Was sich aus den Entscheidungen einer Kasse ablesen lässt. Unveränderlich, bei neuen Korrekturen neu gebaut."""

    def __init__(self, entscheidungen: Iterable[tuple[str, str, str, int]] = ()):
        """entscheidungen: (typ, Händlername, Kategorie, Anzahl Buchungen)"""
        self.grundlage = entscheidungen = list(entscheidungen)
        stimmen: dict[str, dict[str, Counter[str]]] = {"ausgabe": defaultdict(Counter), "einnahme": defaultdict(Counter)}
        for typ, name, kategorie, n in entscheidungen:
            if schluessel := _klar(name):
                stimmen[typ][schluessel][kategorie] += n
        # Uneinige Händler bleiben mit allen Kategorien drin: Der fehlende Abstand verhindert dann das Einordnen
        self.eigene = {typ: [(name, k) for name, z in namen.items()
                             for k in ([z.most_common(1)[0][0]] if z.most_common(1)[0][1] >= EINIG * z.total() else z)]
                       for typ, namen in stimmen.items()}
        self._sicher = {typ: _Suche(b) for typ, b in self.eigene.items()}
        self._alles: dict[str, _Suche] = {}  # erst bei Bedarf, wird nur auf „Unklare Buchungen“ gebraucht
        self._merker: dict[tuple[str, str], str | None] = {}

    def kategorie(self, name: str, zweck: str, typ: str) -> str | None:
        """Kategorie eines Händlers, der einem schon eingeordneten sehr ähnlich ist, sonst None."""
        text = _klar(_paypal_haendler(name, zweck) or name)
        if not text or not self.eigene[typ]:
            return None
        if (typ, text) not in self._merker:
            (p, k, bekannt), (zweite, *_) = (*self._sicher[typ].je_kategorie(text), (0.0, "", ""), (0.0, "", ""))[:2]
            sicher = p >= SICHER and p - zweite >= ABSTAND and _derselbe(bekannt, text)
            self._merker[(typ, text)] = k if sicher else None
        return self._merker[(typ, text)]

    def vorschlaege(self, name: str, zweck: str, typ: str, anzahl: int = 3) -> list[str]:
        """Wahrscheinliche Kategorien, die beste zuerst. Der Verwendungszweck zählt mit."""
        if typ not in self._alles:
            self._alles[typ] = _Suche([*self.eigene[typ], *_vorwissen(typ)])
        text = _klar(f"{_paypal_haendler(name, zweck) or name} {zweck}")
        aehnlich = self._alles[typ].je_kategorie(text)
        grenze = max(VORSCHLAG_AB, aehnlich[0][0] / 2) if aehnlich else 0.0
        passend = {k for p, k, _ in aehnlich if p >= grenze and k not in FALLBACK.values()}
        return [k for k in self._alles[typ].rangfolge(text) if k in passend][:anzahl]


# ---------- Anbindung an die Kasse ----------
def an(s: Session) -> bool:
    kv = s.get(KeyValue, SCHALTER)
    return not (kv and kv.value)


def _vergessen(s: Session) -> list[list[str]]:
    kv = s.get(KeyValue, VERGESSEN)
    return json.loads(kv.value) if kv and kv.value else []


def regel_vergessen(s: Session, typ: str, stichwort: str) -> None:
    """Eine gelöschte Regel soll nicht über die Buchungen weiterleben, die sie eingeordnet hat."""
    kv_set(s, VERGESSEN, json.dumps([*(v for v in _vergessen(s) if v != [typ, stichwort]), [typ, stichwort]], ensure_ascii=False))


def wieder_lernen(s: Session, buchungen: Iterable[TransactionRow]) -> None:
    """Wer danach selbst eine Kategorie wählt, entscheidet neu: Dann zählt der Händler wieder."""
    if alt := _vergessen(s):
        texte = [("einnahme" if t.betrag > 0 else "ausgabe", f"{t.gegenpartei} {t.verwendungszweck}".lower()) for t in buchungen]
        neu = [v for v in alt if not any(typ == v[0] and v[1] in text for typ, text in texte)]
        if neu != alt:
            kv_set(s, VERGESSEN, json.dumps(neu, ensure_ascii=False))


def laden(s: Session) -> None:
    """Modell der aktiven Kasse aus ihren Buchungen neu bauen. Gelernt wird nur aus Bankbuchungen mit gewählter Kategorie:
    Selbst Eingetipptes („Hund“) und Splitwise ordnet BankPocket nach eigenen Regeln ein."""
    if not an(s):
        gelernt_setzen(None)
        return
    typ = case((TransactionRow.betrag > 0, "einnahme"), else_="ausgabe")
    # PayPal nennt den Händler nur im Verwendungszweck
    zweck = case((TransactionRow.gegenpartei.ilike("%paypal%"), TransactionRow.verwendungszweck), else_="")
    zeilen = s.execute(
        select(typ, TransactionRow.gegenpartei, zweck, TransactionRow.kategorie, func.count())
        .join(Account, Account.id == TransactionRow.account_id)
        .where(TransactionRow.kategorie.is_not(None), TransactionRow.kategorie.not_in(["", BEITRAG]),
               TransactionRow.betrag != 0, TransactionRow.intern.is_(False), TransactionRow.rueckzahlung.is_(False),
               Account.typ != "depot", Account.quelle.not_in(["manuell", "splitwise"]))
        .group_by(typ, TransactionRow.gegenpartei, zweck, TransactionRow.kategorie))
    vergessen = _vergessen(s)
    entscheidungen = sorted((t, _paypal_haendler(name, z) or name, k, n) for t, name, z, k, n in zeilen
                            if not any(t == typ_ and wort in f"{name} {z}".lower() for typ_, wort in vergessen))
    bisher = zuordnung().gelernt
    if bisher is None or bisher.grundlage != entscheidungen:
        gelernt_setzen(Gelernt(entscheidungen))


def umschalten(s: Session, an_: bool) -> None:
    kv_set(s, SCHALTER, "" if an_ else "1")
    s.flush()
    laden(s)
