"""KI-Einordnung von Händlern, die keine Regel erkennt – über die API von Mistral (La Plateforme)
oder jeden anderen Dienst mit OpenAI-kompatibler Schnittstelle, auch ein Modell auf dem eigenen Rechner.

Datenschutz: Gesendet werden nur Händlername und ein bereinigter, gekürzter Verwendungszweck – ohne IBANs,
Beträge, Kontostände, Nummern, Anschriften und den eigenen Namen. Überweisungen an Privatpersonen werden gar nicht
gesendet: Nur Buchungen, die nach Händler aussehen (Lastschrift mit Gläubiger-ID, Kartenzahlung, PayPal-Einkauf,
Firmenname), gehen raus. Bei Überweisungen an Firmen bleibt der Verwendungszweck hier, weil ihn Menschen schreiben.
Im Zweifel wird nicht gesendet.
Jeder Händler wird nur einmal gefragt; das Ergebnis bleibt in der Datenbank.
"""
from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

import httpx

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .contracts import (AUSGABEN_REGELN, EINNAHMEN_REGELN, FALLBACK, bekannte_marke, haendler_schluessel,
                        gelernte_kategorie, ki_kategorien_setzen, paypal_merchant, regelkategorie, zuordnung)
from .db import Account, KeyValue, KiKategorieRow, KategorieRow, TransactionRow
from .service import _to_dataclass, eigene_namen

log = logging.getLogger(__name__)

MODELL = "mistral-5-nano"  # Einordnen ist eine einfache Aufgabe – das kleine Modell reicht und ist günstig
DENKAUFWAND = "low"  # Das Modell denkt immer erst nach (low, high, max) – wenig genügt hier und spart Kosten
MISTRAL_ADRESSE = "https://api.mistral.ai/v1"
PRO_ANFRAGE = 50  # Händler je Anfrage
MAX_JE_LAUF = 300  # Obergrenze je Lauf – hält Kosten und Laufzeit klein

_KARTE_ODER_LASTSCHRIFT = ("karte", "lastschrift", "debit", "visa", "mastercard", "girocard", "abbuchung",
                           "einzug", "apple pay", "google pay")
# Steht eines davon im Buchungstext, war es eine Überweisung – auch bei „Dauerauftrag/Lastschrift“
_UEBERWEISUNG = ("überweisung", "ueberweisung", "dauerauftrag", "gutschrift", "transfer")
# Eindeutige Rechtsformen und Internetadressen
_FIRMA = re.compile(r"\b(gmbh|mbh|ohg|gbr|kgaa|ltd|limited|inc|llc|plc|corp|s\.?a\.?r\.?l)\b|\w\.(com|de|net|eu|io)\b", re.I)
# Kurze Rechtsformen können auch Namen oder Initialen sein: nur hinter einem Namen und in üblicher Schreibweise
_FIRMA_KURZ = re.compile(r"\w.*?[\s&](?:(?:AG|KG|UG|Co\.?|e\.\s?V\.?|eV|e\.\s?G\.?|eG)(?!\w)|"
                         r"(?:S\.A\.|B\.V\.|E\.V\.|EV|BV|EG)$)")
_FIRMA_SE = re.compile(r"[a-zäöüß].*\s(?:SE|SA)$")  # nicht, wenn der ganze Name groß geschrieben ist („ERIKA SA“)
_RE_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,4})?\b")
_RE_IBAN_KLEIN = re.compile(r"\b[a-z]{2}\d{2}[a-z0-9]{11,30}\b", re.I)
_RE_SEPA_NAME = re.compile(r"\b(?:ABWA|ABWE)\+.*?(?=\b[A-Z]{3,4}\+|$)", re.I | re.S)  # abweichender Auftraggeber/Empfänger
_RE_SEPA_FELD = re.compile(r"\bSVWZ\+|\b(EREF|MREF|CRED|KREF|IBAN|BIC)\+\S*", re.I)
_WAEHRUNG = r"(?:\b(?:EUR|Euro|USD|CHF|GBP)\b|(?<=\d)(?:EUR|Euro|USD|CHF|GBP)\b|[€$£])"
_RE_BETRAG = re.compile(rf"(?:{_WAEHRUNG}\s*)?\b\d{{1,3}}(?:[.\s]?\d{{3}})*[.,]\d{{2}}(?!\d)(?:\s*{_WAEHRUNG})?"
                        rf"|\b\d+\s*{_WAEHRUNG}|{_WAEHRUNG}\s*\d+\b", re.I)
_RE_ANSCHRIFT = re.compile(r"\b[\w-]*(?:straße|strasse|str\.|weg|platz|allee|gasse|ring|damm|ufer)\s*\d+\s?[a-z]?\b", re.I)
_RE_PERSON = re.compile(r"\b(?i:Herrn?|Frau|Patient(?:in)?|Kund(?:e|in)|Mieter(?:in)?|Versicherte[rn]?|Inhaber(?:in)?|Name)\b[:\s]+"
                        r"(?:[A-ZÄÖÜ][\w.-]*\s*){1,3}")
_RE_MAIL = re.compile(r"\S+@\S+")
_RE_ZAHLEN = re.compile(r"[\d/.:-]*\d{3,}[\d/.:-]*")
_RE_ZAHLEN_IM_NAMEN = re.compile(r"[\d/.:-]*\d{5,}[\d/.:-]*")  # kürzere gehören oft dazu, etwa 1822direkt

SYSTEM = (
    "Du ordnest Buchungen von deutschen Bankkonten Kategorien zu. Je Buchung bekommst du den Namen des Händlers "
    "oder Zahlungsempfängers und einen gekürzten Verwendungszweck. Wähle für jede Nummer genau eine Kategorie "
    "aus der vorgegebenen Liste. Nutze dein Wissen über Firmen und Marken (z. B. Ketten, Online-Shops, "
    "Abodienste). Wenn keine Kategorie wirklich passt oder du den Händler nicht kennst, wähle „{fallback}“ – "
    "lieber das als raten."
)
FORMAT = (
    ' Antworte ausschließlich mit JSON in dieser Form: {"zuordnungen": [{"nr": 1, "kategorie": "…"}, …]} – '
    "mit einem Eintrag je Nummer und der Kategorie genau so geschrieben wie in der Liste."
)


# ---------- Einstellungen ----------
def _wert(s: Session, key: str) -> str | None:
    kv = s.get(KeyValue, key)
    return kv.value if kv else None


def _setzen(s: Session, key: str, value: str | None) -> None:
    kv = s.get(KeyValue, key)
    if value is None:
        if kv:
            s.delete(kv)
    elif kv:
        kv.value = value
    else:
        s.add(KeyValue(key=key, value=value))


def einstellungen(s: Session) -> dict:
    return {"aktiv": _wert(s, "ki_aktiv") == "1", "schluessel_gesetzt": bool(_wert(s, "ki_schluessel")),
            "eingerichtet": eingerichtet(s), "adresse": _wert(s, "ki_adresse"), "modell": modell(s),
            "letzte_meldung": _wert(s, "ki_meldung")}


def eingerichtet(s: Session) -> bool:
    """Mistral braucht einen Schlüssel; ein eigener Dienst (z. B. im Heimnetz) kommt auch ohne aus."""
    return bool(_wert(s, "ki_schluessel") or _wert(s, "ki_adresse"))


def modell(s: Session) -> str:
    return _wert(s, "ki_modell") or MODELL


def adresse_pruefen(adresse: str) -> str:
    """Basisadresse vereinheitlichen („…/v1“); ValueError mit Meldung, wenn sie nicht brauchbar ist."""
    adresse = adresse.strip().rstrip("/").removesuffix("/chat/completions").rstrip("/")
    try:
        url = httpx.URL(adresse)
    except httpx.InvalidURL as e:
        raise ValueError("Das ist keine gültige Adresse.") from e
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError("Die Adresse muss mit http:// oder https:// beginnen.")
    if url.userinfo or url.query or url.fragment:
        raise ValueError("Bitte nur die Basisadresse angeben, zum Beispiel http://192.168.1.10:11434/v1.")
    return adresse


def einstellungen_setzen(s: Session, vault, aktiv: bool | None = None, schluessel: str | None = None,
                         adresse: str | None = None, modell: str | None = None) -> None:
    if adresse is not None:  # leer = zurück zu Mistral
        adresse = adresse_pruefen(adresse) if adresse.strip() else None
        if adresse != _wert(s, "ki_adresse"):  # der alte Schlüssel darf nie an einen anderen Dienst gehen
            _setzen(s, "ki_schluessel", None)
            _setzen(s, "ki_modell", None)
        _setzen(s, "ki_adresse", adresse)
        _setzen(s, "ki_meldung", None)
    if modell is not None:  # leer = Standardmodell von Mistral
        _setzen(s, "ki_modell", modell.strip() or None)
        _setzen(s, "ki_meldung", None)
    if schluessel is not None:
        _setzen(s, "ki_schluessel", vault.encrypt(schluessel.strip()) if schluessel.strip() else None)
        _setzen(s, "ki_meldung", None)
    if aktiv is not None:
        _setzen(s, "ki_aktiv", "1" if aktiv else "0")


def laden(s: Session) -> None:
    ki_kategorien_setzen({(r.typ, r.schluessel): r.kategorie for r in s.scalars(select(KiKategorieRow))})


def vergessen(s: Session) -> None:
    s.execute(delete(KiKategorieRow))
    ki_kategorien_setzen({})


# ---------- Was wird gefragt? ----------
def haendlerartig(t: TransactionRow) -> bool:
    """Sieht die Buchung nach Händler aus? Überweisungen an Privatleute sollen das Haus nicht verlassen."""
    if t.glaeubiger_id or paypal_merchant(_to_dataclass(t)) or ist_firma(t.gegenpartei):
        return True
    if ist_ueberweisung(t):
        return False
    return "*" in t.gegenpartei or any(w in t.buchungstext.lower() for w in _KARTE_ODER_LASTSCHRIFT)


def _haendler_schreibt(t: TransactionRow) -> bool:
    """Stammt der Verwendungszweck vom Händler? Bei Überweisungen steht oft Privates darin („Miete Erika Beispiel“)."""
    return bool(t.glaeubiger_id) or not ist_ueberweisung(t) and any(w in t.buchungstext.lower() for w in _KARTE_ODER_LASTSCHRIFT)


def ist_ueberweisung(t: TransactionRow) -> bool:
    return any(w in t.buchungstext.lower() for w in _UEBERWEISUNG)


def ist_firma(name: str) -> bool:
    name = _RE_MAIL.sub(" ", name).strip()
    return bool(_FIRMA.search(name) or _FIRMA_KURZ.search(name) or _FIRMA_SE.search(name))


def _ohne(text: str, *muster: re.Pattern) -> str:
    for rx in muster:
        text = rx.sub(" ", text)
    return " ".join(text.split())[:80].rstrip()


def bereinigen(zweck: str, eigene: Iterable[str] = ()) -> str:
    """Verwendungszweck ohne IBANs, SEPA-Referenzen, E-Mail-Adressen, Beträge, Anschriften und längere Nummern.
    eigene: Wörter, die ebenfalls wegfallen – der eigene Name."""
    woerter = [re.escape(w) for w in eigene if len(w) > 2]
    eigen = [re.compile(rf"\b(?:{'|'.join(woerter)})\b", re.I)] if woerter else []
    return _ohne(zweck, _RE_SEPA_NAME, _RE_SEPA_FELD, _RE_IBAN, _RE_IBAN_KLEIN, _RE_MAIL, _RE_BETRAG, _RE_ANSCHRIFT,
                 _RE_PERSON, _RE_ZAHLEN, *eigen)


def _haendlername(t: TransactionRow) -> str:
    """Auch im Namensfeld stehen manchmal IBAN, Kundennummer oder E-Mail-Adresse."""
    return _ohne(paypal_merchant(_to_dataclass(t)) or t.gegenpartei, _RE_IBAN, _RE_IBAN_KLEIN, _RE_MAIL, _RE_ZAHLEN_IM_NAMEN)


def _eigene_woerter(s: Session) -> set[str]:
    return {w for name in eigene_namen(s) for w in name}


def offene_haendler(s: Session) -> dict[tuple[str, str], dict]:
    """(typ, händlerschlüssel) → Beispiel für alle Händler ohne Regel, ohne KI-Ergebnis und ohne eigene Wahl."""
    konten = {a.id for a in s.scalars(select(Account).where(Account.typ != "depot", Account.quelle != "splitwise"))}
    eigene = _eigene_woerter(s)
    offen: dict[tuple[str, str], dict] = {}
    anzahl: dict[tuple[str, str], int] = defaultdict(int)
    for t in s.scalars(select(TransactionRow).where(TransactionRow.intern.is_(False),
                                                    TransactionRow.kategorie.is_(None))):
        if t.account_id not in konten or t.betrag == 0:
            continue
        typ = "einnahme" if t.betrag > 0 else "ausgabe"
        schluessel = haendler_schluessel(t.gegenpartei, t.verwendungszweck)
        if not schluessel or (typ, schluessel) in zuordnung().ki:
            continue
        if regelkategorie(t.gegenpartei, t.verwendungszweck, typ, t.buchungstext) or not haendlerartig(t):
            continue
        if gelernte_kategorie(t.gegenpartei, t.verwendungszweck, typ):
            continue  # aus Korrekturen bekannt: braucht keine KI
        if bekannte_marke(t.gegenpartei, t.verwendungszweck, typ, t.buchungstext):
            continue
        name = _haendlername(t)
        if not name:
            continue
        anzahl[(typ, schluessel)] += 1
        offen.setdefault((typ, schluessel), {
            "name": name,
            "zweck": "" if not _haendler_schreibt(t) else bereinigen(t.verwendungszweck, eigene),
        })
    # Häufige Händler zuerst – die bringen am meisten
    return dict(sorted(offen.items(), key=lambda kv: -anzahl[kv[0]]))


def _kategorien(s: Session, typ: str) -> list[str]:
    eingebaut = EINNAHMEN_REGELN if typ == "einnahme" else AUSGABEN_REGELN
    eigene = [k.name for k in s.scalars(select(KategorieRow).where(KategorieRow.typ == typ).order_by(KategorieRow.name))]
    return list(dict.fromkeys([*eingebaut, *eigene, FALLBACK[typ]]))


def _kategorie_liste(s: Session, typ: str) -> str:
    eingebaut = EINNAHMEN_REGELN if typ == "einnahme" else AUSGABEN_REGELN
    zeilen = []
    for k in _kategorien(s, typ):
        beispiele = ", ".join(eingebaut.get(k, [])[:6])
        zeilen.append(f"- {k}" + (f" (z. B. {beispiele})" if beispiele else ""))
    return "\n".join(zeilen)


# ---------- Anfrage ----------
class KiFehler(Exception):
    """Der KI-Dienst hat abgelehnt oder ist nicht erreichbar – mit einer Meldung für die Oberfläche."""


def _antworttext(inhalt: str | list[dict] | None) -> str:
    """Nur die eigentliche Antwort: Denkende Modelle liefern eine Liste aus Denk- und Textblöcken statt Text."""
    if isinstance(inhalt, list):
        return "".join(b["text"] for b in inhalt if b.get("type") == "text")
    return inhalt or ""


def _nur_json(text: str) -> str:
    """Manche Modelle rahmen das JSON mit Gedanken (<think>), Codeblöcken oder Text ein – nur das Objekt behalten."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    anfang, ende = text.find("{"), text.rfind("}")
    return text[anfang:ende + 1] if 0 <= anfang < ende else text


class KiClient:
    """Schmaler Zugang zur Chat-Schnittstelle von Mistral oder eines anderen OpenAI-kompatiblen Dienstes."""

    def __init__(self, schluessel: str | None, http: httpx.Client | None = None, adresse: str | None = None):
        self.schluessel = schluessel
        self.eigene = bool(adresse)
        self.url = f"{adresse or MISTRAL_ADRESSE}/chat/completions"
        self.dienst = "KI-Dienst" if adresse else "Mistral-API"
        # Modelle auf dem eigenen Rechner brauchen je nach Ausstattung deutlich länger
        self.http = http or httpx.Client(timeout=httpx.Timeout(600.0 if adresse else 120.0, connect=10.0))

    def _senden(self, daten: dict) -> httpx.Response:
        kopf = {"Authorization": f"Bearer {self.schluessel}"} if self.schluessel else {}
        try:
            return self.http.post(self.url, headers=kopf, json=daten)
        except httpx.TimeoutException as e:
            raise KiFehler(f"{self.dienst} antwortet nicht rechtzeitig.") from e
        except httpx.HTTPError as e:
            raise KiFehler(f"{self.dienst} nicht erreichbar.") from e

    def chat(self, modell: str, system: str, frage: str) -> str:
        daten: dict[str, Any] = {"model": modell, "response_format": {"type": "json_object"},
                                 "messages": [{"role": "system", "content": system}, {"role": "user", "content": frage}]}
        if not self.eigene:
            daten["reasoning_effort"] = DENKAUFWAND
        r = self._senden(daten)
        if r.status_code in (400, 422):  # nicht jeder Dienst kennt den JSON-Modus, nicht jedes Modell den Denkaufwand
            del daten["response_format" if self.eigene else "reasoning_effort"]
            r = self._senden(daten)
        if r.status_code == 401:
            raise KiFehler("Der API-Schlüssel wurde abgelehnt." if self.schluessel
                           else "Der KI-Dienst verlangt einen API-Schlüssel.")
        if r.status_code in (402, 403):
            raise KiFehler("Der API-Schlüssel hat keine Berechtigung (Abo oder Guthaben prüfen).")
        if self.eigene and r.status_code == 404:
            raise KiFehler("Adresse oder Modell nicht gefunden (endet die Adresse auf /v1?).")
        if not self.eigene and r.status_code in (400, 404, 422) and modell != MODELL:
            raise KiFehler(f"{self.dienst} lehnt das Modell „{modell}“ ab. Stimmt der Name?")
        if r.status_code == 429:
            raise KiFehler("Zu viele Anfragen – später erneut versuchen.")
        if r.status_code >= 300:
            raise KiFehler(f"{self.dienst}-Fehler ({r.status_code}).")
        try:
            text = _antworttext(r.json()["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise KiFehler(f"Unerwartete Antwort: {self.dienst}.") from e
        return _nur_json(text) if self.eigene else text


def _fragen(client: Any, s: Session, typ: str, posten: list[dict]) -> dict[int, str]:
    kategorien = _kategorien(s, typ)
    art = "Einnahmen" if typ == "einnahme" else "Ausgaben"
    zeilen = "\n".join(f"{i}. Name: {p['name']}" + (f" | Zweck: {p['zweck']}" if p["zweck"] else "")
                       for i, p in enumerate(posten, 1))
    text = client.chat(modell(s), SYSTEM.format(fallback=FALLBACK[typ]) + FORMAT,
                       f"Kategorien für {art}:\n{_kategorie_liste(s, typ)}\n\nBuchungen:\n{zeilen}")
    try:
        zuordnungen = json.loads(text)["zuordnungen"]
        # nur Kategorien aus der Liste zählen – erfundene fallen weg
        return {int(z["nr"]): z["kategorie"] for z in zuordnungen if z.get("kategorie") in kategorien}
    except (KeyError, TypeError, ValueError):
        log.warning("KI-Einordnung ohne verwertbares Ergebnis")
        return {}


def _client(ctx, s: Session):
    if not eingerichtet(s):
        return None
    enc = _wert(s, "ki_schluessel")
    schluessel = ctx.vault.decrypt_str(enc) if enc else None
    if ctx.ki_client:
        return ctx.ki_client(schluessel)
    return KiClient(schluessel, adresse=_wert(s, "ki_adresse"))


def einordnen(ctx, s: Session, limit: int = MAX_JE_LAUF) -> dict:
    """Offene Händler von der KI einordnen lassen. Gibt {eingeordnet, offen} zurück."""
    client = _client(ctx, s)
    if client is None:
        raise RuntimeError("Keine KI eingerichtet.")
    offen = list(offene_haendler(s).items())[:limit]
    eingeordnet = 0
    for typ in ("ausgabe", "einnahme"):
        auswahl = [(k, v) for k, v in offen if k[0] == typ]
        for start in range(0, len(auswahl), PRO_ANFRAGE):
            teil = auswahl[start:start + PRO_ANFRAGE]
            ergebnis = _fragen(client, s, typ, [v for _, v in teil])
            for nr, kategorie in ergebnis.items():
                if 1 <= nr <= len(teil):
                    (t, schluessel), _ = teil[nr - 1]
                    s.merge(KiKategorieRow(typ=t, schluessel=schluessel, kategorie=kategorie))
                    eingeordnet += 1
            s.flush()
    laden(s)
    return {"eingeordnet": eingeordnet, "offen": len(offene_haendler(s))}


def einzeln_erkennen(ctx, s: Session, t: TransactionRow) -> str | None:
    """Eine einzelne Buchung auf ausdrücklichen Wunsch einordnen lassen – auch wenn sie nicht nach Händler
    aussieht. Das Ergebnis gilt für alle Buchungen desselben Händlers. None, wenn die KI nichts Passendes findet."""
    client = _client(ctx, s)
    if client is None:
        raise RuntimeError("Keine KI eingerichtet (Einstellungen → Kategorien mit KI).")
    typ = "einnahme" if t.betrag > 0 else "ausgabe"
    ergebnis = _fragen(client, s, typ, [{"name": _haendlername(t) or "unbekannt",
                                         "zweck": bereinigen(t.verwendungszweck, _eigene_woerter(s))}])
    kategorie = ergebnis.get(1)
    if not kategorie or kategorie == FALLBACK[typ]:
        return None
    schluessel = haendler_schluessel(t.gegenpartei, t.verwendungszweck)
    if schluessel:
        s.merge(KiKategorieRow(typ=typ, schluessel=schluessel, kategorie=kategorie))
        s.flush()
        laden(s)
    else:  # kein Händlername: nur diese eine Buchung
        t.kategorie = kategorie
    return kategorie


def nachlauf(ctx, s: Session) -> None:
    """Nach einem Abruf: neue Händler einordnen, falls eingeschaltet. Fehler landen nur in der Meldung."""
    if _wert(s, "ki_aktiv") != "1" or not eingerichtet(s):
        return
    from .service import sync_contracts
    try:
        erg = einordnen(ctx, s)
        if erg["eingeordnet"]:
            sync_contracts(s, ctx.today())  # Verträge übernehmen die neuen Kategorien
        _setzen(s, "ki_meldung", None)
    except Exception as e:  # noqa: BLE001 – die KI darf keinen Abruf verderben
        log.warning("KI-Einordnung fehlgeschlagen: %s", e)
        _setzen(s, "ki_meldung", fehlertext(e))
    s.commit()


def fehlertext(e: Exception) -> str:
    return str(e) or type(e).__name__
