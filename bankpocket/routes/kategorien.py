"""Kategorien (eingebaut + eigene) und Regeln zur Kategorisierung."""
from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import ausschluss, ki, lernen
from ..alltagsworte import ALLTAGSWORTE, alltagskategorie
from ..contracts import AUSGABEN_REGELN, BEITRAG, EINNAHMEN_REGELN, FALLBACK, categorize, paypal_merchant, regeln_setzen, zuordnung
from ..db import (Account, AusschlussRow, Budget, ContractRow, KategorieRow, KiKategorieRow, RegelRow, TransactionRow, kv_get, kv_set,
                  oberkategorien)
from ..service import _to_dataclass, doppelte_fragen, herkunft, sync_contracts
from .deps import get_ctx, get_db

router = APIRouter(prefix="/api")
Typ = Literal["ausgabe", "einnahme"]


class KategorieIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    emoji: str = Field(default="🏷️", max_length=16)
    typ: Typ = "ausgabe"
    ober: str = ""  # als Unterkategorie von … anlegen


class KategoriePatch(BaseModel):
    """Symbol geht bei jeder Kategorie; umbenennen und unterordnen nur bei eigenen."""
    emoji: str | None = Field(None, min_length=1, max_length=16)
    name: str | None = Field(None, min_length=1, max_length=40)
    ober: str | None = None


EMOJI_SCHLUESSEL = "kategorie_emoji"  # eigene Symbole für eingebaute Kategorien, als JSON


def _emoji_eingebaut(s: Session) -> dict[str, str]:
    try:
        return json.loads(kv_get(s, EMOJI_SCHLUESSEL) or "{}")
    except ValueError:
        return {}


class RegelIn(BaseModel):
    stichwort: str = Field(min_length=2, max_length=80)
    kategorie: str
    typ: Typ = "ausgabe"
    anwenden: bool = True  # auch auf vorhandene Buchungen


def regeln_laden(s: Session) -> None:
    regeln_setzen([(r.stichwort, r.kategorie, r.typ) for r in s.scalars(select(RegelRow))])


def alle_kategorien(s: Session) -> dict[str, list[str]]:
    # Eigene Kategorien gelten in beide Richtungen: Wer „Anna“ für Geld von Anna anlegt, braucht sie auch für Geld an
    # Anna. Zuerst die der passenden Richtung, dann die übrigen.
    # Unterkategorien stehen direkt hinter ihrer Oberkategorie.
    eigene = list(s.scalars(select(KategorieRow).order_by(KategorieRow.name)))
    namen = {k.name for k in eigene} | set(AUSGABEN_REGELN) | set(EINNAHMEN_REGELN) | set(FALLBACK.values())
    kinder: dict[str, list[str]] = {}
    for k in eigene:
        if k.ober in namen and k.ober != k.name:
            kinder.setdefault(k.ober, []).append(k.name)
    unter = {n for liste in kinder.values() for n in liste}
    je = lambda typ: [k.name for k in eigene if k.typ == typ and k.name not in unter]  # noqa: E731
    mit_kindern = lambda liste: [n for k in liste for n in (k, *kinder.get(k, []))]  # noqa: E731
    beitrag = [BEITRAG] if zuordnung().teilung.name is not None or zuordnung().teilung.beitrag_ibans else []
    # dict.fromkeys: Eine eigene Kategorie kann so heißen wie eine später eingebaute („Kinder“) – sie steht nur einmal da
    einmalig = lambda liste: list(dict.fromkeys(mit_kindern(liste)))  # noqa: E731
    return {
        "ausgabe": einmalig([*AUSGABEN_REGELN, *je("ausgabe"), *je("einnahme"), *beitrag, FALLBACK["ausgabe"]]),
        "einnahme": einmalig([*EINNAHMEN_REGELN, *je("einnahme"), *je("ausgabe"), *beitrag, FALLBACK["einnahme"]]),
    }


@router.get("/kategorien")
def kategorien(s: Session = Depends(get_db)):
    eigene = list(s.scalars(select(KategorieRow)))
    regeln = list(s.scalars(select(RegelRow).order_by(RegelRow.stichwort)))
    return {
        **alle_kategorien(s),
        "eigene": [{"name": k.name, "emoji": k.emoji, "typ": k.typ, "ober": k.ober or ""} for k in eigene],
        "emoji": {**_emoji_eingebaut(s), **{k.name: k.emoji for k in eigene}},
        "ober": oberkategorien(s),
        "regeln": [{"id": r.id, "stichwort": r.stichwort, "kategorie": r.kategorie, "typ": r.typ} for r in regeln],
        "ausschluesse": [{"id": a.id, "name": a.name, "typ": a.typ, "betrag": a.betrag} for a in ausschluss.regeln(s)],
        "eingebaut": {k: v for k, v in {**AUSGABEN_REGELN, **EINNAHMEN_REGELN}.items()},
        "alltagsworte": {**ALLTAGSWORTE["ausgabe"], **ALLTAGSWORTE["einnahme"]},
    }


def getippt(text: str, typ: str) -> str | None:
    """Kategorie für einen von Hand eingegebenen Text: erst Regeln und KI wie bei Bankbuchungen, dann Alltagswörter,
    zuletzt was aus Korrekturen gelernt ist."""
    kategorie = categorize(text, "", typ, gelernt=False)
    if kategorie in FALLBACK.values():
        kategorie = alltagskategorie(text, typ) or categorize(text, "", typ)
    return None if kategorie in FALLBACK.values() else kategorie


@router.get("/kategorien/vorschlag")
def kategorie_vorschlag(text: str = Query(max_length=200), typ: Typ = "ausgabe"):
    """Welche Kategorie bekäme eine Buchung mit diesem Text? Für die Eingabe von Hand – null, wenn nichts passt."""
    return {"kategorie": getippt(text, typ)}


@router.post("/kategorien", status_code=201)
def kategorie_anlegen(body: KategorieIn, s: Session = Depends(get_db)):
    name = body.name.strip()
    vorhanden = alle_kategorien(s)
    if name.lower() in {k.lower() for k in (*vorhanden["ausgabe"], *vorhanden["einnahme"])}:
        raise HTTPException(409, "Diese Kategorie gibt es schon.")
    s.add(KategorieRow(name=name, emoji=body.emoji.strip() or "🏷️", typ=body.typ, ober=_ober_pruefen(s, name, body.ober)))
    s.commit()
    return {"name": name}


def _ober_pruefen(s: Session, name: str, ober: str) -> str:
    """Eine Ebene reicht: Oberkategorien sind selbst keine Unterkategorien, und wer Unterkategorien hat, bleibt oben."""
    ober = ober.strip()
    if not ober:
        return ""
    vorhanden = alle_kategorien(s)
    eltern = oberkategorien(s)
    if ober == name or ober not in (*vorhanden["ausgabe"], *vorhanden["einnahme"]):
        raise HTTPException(422, "Unbekannte Oberkategorie.")
    if ober in eltern:
        raise HTTPException(422, f"„{ober}“ ist selbst eine Unterkategorie.")
    if name in eltern.values():
        raise HTTPException(422, f"„{name}“ hat selbst Unterkategorien.")
    return ober


@router.patch("/kategorien/{name}")
def kategorie_aendern(name: str, body: KategoriePatch, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    k = s.get(KategorieRow, name)
    vorhanden = alle_kategorien(s)
    if not k and name not in (*vorhanden["ausgabe"], *vorhanden["einnahme"]):
        raise HTTPException(404, "Kategorie nicht gefunden")
    if body.emoji is not None:
        if k:
            k.emoji = body.emoji.strip()
        else:  # eingebaute Kategorie: eigenes Symbol merken
            kv_set(s, EMOJI_SCHLUESSEL, json.dumps({**_emoji_eingebaut(s), name: body.emoji.strip()}, ensure_ascii=False))
    if body.ober is not None or (body.name and body.name.strip() != name):
        if not k:
            raise HTTPException(422, "Eingebaute Kategorien lassen sich nicht umbenennen oder unterordnen.")
    if body.ober is not None:
        k.ober = _ober_pruefen(s, name, body.ober)
    neu = (body.name or "").strip()
    if k and neu and neu != name:
        if neu.lower() in {x.lower() for x in (*vorhanden["ausgabe"], *vorhanden["einnahme"])} - {name.lower()}:
            raise HTTPException(409, "Diese Kategorie gibt es schon.")
        # der Name ist der Schlüssel: neue Zeile anlegen und alles umhängen, was auf den alten Namen zeigt
        s.add(KategorieRow(name=neu, emoji=k.emoji, typ=k.typ, ober=k.ober))
        for modell in (TransactionRow, RegelRow, ContractRow, Budget, KiKategorieRow):
            s.execute(update(modell).where(modell.kategorie == name).values(kategorie=neu))
        s.execute(update(KategorieRow).where(KategorieRow.ober == name).values(ober=neu))
        s.delete(k)
        name = neu
    s.flush()
    regeln_laden(s)
    ki.laden(s)
    lernen.laden(s)
    s.commit()
    return {"name": name}


@router.delete("/kategorien/{name}", status_code=204)
def kategorie_loeschen(name: str, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    k = s.get(KategorieRow, name)
    if not k:
        raise HTTPException(404, "Nur eigene Kategorien können gelöscht werden.")
    for r in s.scalars(select(RegelRow).where(RegelRow.kategorie == name)):
        s.delete(r)
    for t in s.scalars(select(TransactionRow).where(TransactionRow.kategorie == name)):
        t.kategorie = k.ober or None  # Unterkategorie: zurück zur Oberkategorie – sonst automatische Einordnung
    s.execute(update(KategorieRow).where(KategorieRow.ober == name).values(ober=""))
    s.delete(k)
    s.flush()
    regeln_laden(s)
    sync_contracts(s, ctx.today())
    s.commit()


@router.post("/regeln", status_code=201)
def regel_anlegen(body: RegelIn, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    stichwort = body.stichwort.strip().lower()
    if body.kategorie not in alle_kategorien(s)[body.typ]:
        raise HTTPException(422, "Unbekannte Kategorie.")
    regel = s.scalar(select(RegelRow).where(RegelRow.stichwort == stichwort, RegelRow.typ == body.typ))
    if regel:
        regel.kategorie = body.kategorie
    else:
        regel = RegelRow(stichwort=stichwort, kategorie=body.kategorie, typ=body.typ)
        s.add(regel)
    geaendert = 0
    if body.anwenden:
        for t in s.scalars(select(TransactionRow).where(TransactionRow.intern.is_(False))):
            if (t.betrag > 0) == (body.typ == "einnahme") and stichwort in f"{t.gegenpartei} {t.verwendungszweck}".lower():
                t.kategorie = body.kategorie
                geaendert += 1
                lernen.wieder_lernen(s, [t])
    s.flush()
    regeln_laden(s)
    sync_contracts(s, ctx.today())  # Verträge übernehmen die neue Kategorie
    s.commit()
    return {"id": regel.id, "geaendert": geaendert}


@router.delete("/regeln/{regel_id}", status_code=204)
def regel_loeschen(regel_id: int, s: Session = Depends(get_db)):
    r = s.get(RegelRow, regel_id)
    if not r:
        raise HTTPException(404, "Regel nicht gefunden")
    s.delete(r)
    lernen.regel_vergessen(s, r.typ, r.stichwort)
    s.flush()
    regeln_laden(s)
    lernen.laden(s)
    s.commit()


class AusschlussIn(BaseModel):
    buchung_id: int
    nur_betrag: bool = False  # nur Buchungen in genau dieser Höhe


@router.post("/ausschluesse", status_code=201)
def ausschluss_anlegen(body: AusschlussIn, s: Session = Depends(get_db)):
    """Buchungen wie diese nicht berücksichtigen: die vorhandenen und alle künftigen."""
    t = s.get(TransactionRow, body.buchung_id)
    if not t:
        raise HTTPException(404, "Buchung nicht gefunden")
    typ, schluessel = ausschluss.schluessel(t)
    if not schluessel:
        raise HTTPException(422, "Diese Buchung nennt keinen Namen, an dem sich weitere erkennen lassen.")
    betrag = abs(t.betrag) if body.nur_betrag else None
    regel = next((a for a in ausschluss.regeln(s) if (a.typ, a.schluessel, a.betrag) == (typ, schluessel, betrag)), None)
    if regel is None:
        regel = AusschlussRow(typ=typ, schluessel=schluessel, name=_haendler(t)[:200], betrag=betrag)
        s.add(regel)
        s.flush()
    t.ausgeschlossen = True
    geaendert = ausschluss.anwenden(s.scalars(select(TransactionRow)), [regel])
    s.commit()
    return {"id": regel.id, "geaendert": sum(not x.intern for x in geaendert)}


@router.delete("/ausschluesse/{ausschluss_id}")
def ausschluss_loeschen(ausschluss_id: int, s: Session = Depends(get_db)):
    regel = s.get(AusschlussRow, ausschluss_id)
    if not regel:
        raise HTTPException(404, "Regel nicht gefunden")
    zaehlt_wieder = ausschluss.loeschen(s, regel)
    s.commit()
    return {"zaehlt_wieder": zaehlt_wieder}


# ---------- Unklare Buchungen: was weder Regel noch KI einordnen konnte ----------
class UnklarIn(BaseModel):
    ids: list[int] = Field(min_length=1)
    kategorie: str | None = None
    umbuchung: bool = False  # stattdessen als Umbuchung zwischen eigenen Konten markieren
    merken: bool = False  # künftige Buchungen dieses Händlers genauso einordnen
    haendler: str = ""


class AusblendenIn(BaseModel):
    haendler: str = Field(min_length=1, max_length=300)
    ausgeblendet: bool = True


AUSGEBLENDET_SCHLUESSEL = "unklar_ausgeblendet"


def _ausgeblendet(s: Session) -> dict[str, str]:
    """Empfänger, nach denen nicht mehr gefragt wird: kleingeschrieben → Schreibweise für die Anzeige."""
    return json.loads(kv_get(s, AUSGEBLENDET_SCHLUESSEL) or "{}")


def _haendler(t: TransactionRow) -> str:
    return (paypal_merchant(_to_dataclass(t)) or t.gegenpartei or "").strip()


def _unklare(s: Session) -> list[TransactionRow]:
    depots = set(s.scalars(select(Account.id).where(Account.typ == "depot")))
    manuell = set(s.scalars(select(Account.id).where(Account.quelle == "manuell")))
    return [t for t in s.scalars(select(TransactionRow).where(
                TransactionRow.intern.is_(False), TransactionRow.kategorie.is_(None), TransactionRow.betrag != 0)
                .order_by(TransactionRow.buchungsdatum.desc(), TransactionRow.id.desc()))
            if t.account_id not in depots
            and not (t.betrag > 0 and t.account_id in manuell)  # Einzahlungen/Bestände dort sind kein Einkommen
            and categorize(t.gegenpartei, t.verwendungszweck, "einnahme" if t.betrag > 0 else "ausgabe",
                           buchungstext=t.buchungstext) in FALLBACK.values()]


@router.get("/unklar")
def unklar(s: Session = Depends(get_db)):
    """Buchungen ohne Kategorie, nach Händler zusammengefasst – die häufigsten zuerst."""
    namen = dict(s.execute(select(Account.id, Account.name)).all())
    gruppen: dict[tuple, dict] = {}
    ausgeblendet = {k: {"haendler": name, "anzahl": 0} for k, name in _ausgeblendet(s).items()}
    offen, gelernt = 0, zuordnung().gelernt
    for t in _unklare(s):
        typ = "einnahme" if t.betrag > 0 else "ausgabe"
        haendler = _haendler(t)
        if haendler.lower() in ausgeblendet:
            ausgeblendet[haendler.lower()]["anzahl"] += 1
            continue
        offen += 1
        g = gruppen.setdefault((typ, haendler.lower() or f"#{t.id}", t.waehrung), {
            "haendler": haendler, "typ": typ, "waehrung": t.waehrung, "anzahl": 0, "summe": 0, "ids": [], "buchungen": [], "art": t.buchungstext,
            "vorschlaege": gelernt.vorschlaege(t.gegenpartei, t.verwendungszweck, typ) if gelernt else [],
            "zweck": t.verwendungszweck[:120], "letzte": t.buchungsdatum, "konto": namen.get(t.account_id)})
        g["anzahl"] += 1
        g["summe"] += t.betrag
        g["ids"].append(t.id)
        g["buchungen"].append({"id": t.id, "datum": t.buchungsdatum, "betrag": t.betrag, "konto_name": namen.get(t.account_id),
                               "text": t.verwendungszweck[:120] or t.buchungstext})
    # die meistgenutzten Kategorien als schnelle Auswahl – gezählt über alle Buchungen, wie sie angezeigt werden
    nutzung: dict[tuple[str, str], int] = {}
    for t in s.scalars(select(TransactionRow).where(TransactionRow.intern.is_(False))):
        typ = "einnahme" if t.betrag > 0 else "ausgabe"
        kategorie = t.kategorie or categorize(t.gegenpartei, t.verwendungszweck, typ, buchungstext=t.buchungstext)
        nutzung[(typ, kategorie)] = nutzung.get((typ, kategorie), 0) + 1
    alle = alle_kategorien(s)
    haeufig = {typ: [k for k in sorted(alle[typ], key=lambda k: -nutzung.get((typ, k), 0))
                     if k not in FALLBACK.values() and k != "Sparen"][:8] for typ in alle}
    from .. import umbuchungen
    from .konten import _kurz
    paare = [{"sicherheit": p, "abgang": _kurz(s, a), "zugang": _kurz(s, b)}
             for p, a, b in umbuchungen.offene_fragen(s)]
    doppelte = [{"abgerufen": {**_kurz(s, t), "herkunft": herkunft(t)}, "datei": {**_kurz(s, v), "herkunft": herkunft(v)}}
                for t, v in doppelte_fragen(s)]
    return {"anzahl": offen + len(paare) + len(doppelte), "umbuchungen": paare, "doppelte": doppelte, "gruppen": sorted(gruppen.values(), key=lambda g: (-g["anzahl"], g["summe"])),
            "haeufig": haeufig, "ausgeblendet": sorted(ausgeblendet.values(), key=lambda a: a["haendler"].lower())}


@router.post("/unklar/ausblenden")
def unklar_ausblenden(body: AusblendenIn, s: Session = Depends(get_db)):
    """Nach diesem Empfänger nicht mehr fragen (oder wieder) – an den Buchungen selbst ändert sich nichts."""
    name = body.haendler.strip()
    if not name:
        raise HTTPException(422, "Empfänger fehlt.")
    namen = _ausgeblendet(s)
    if body.ausgeblendet:
        namen[name.lower()] = name
    else:
        namen.pop(name.lower(), None)
    kv_set(s, AUSGEBLENDET_SCHLUESSEL, json.dumps(namen, ensure_ascii=False))
    s.commit()
    return {"ausgeblendet": len(namen)}


@router.post("/unklar")
def unklar_zuordnen(body: UnklarIn, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    rows = list(s.scalars(select(TransactionRow).where(TransactionRow.id.in_(body.ids))))
    if not rows:
        raise HTTPException(404, "Buchungen nicht gefunden")
    typ = "einnahme" if rows[0].betrag > 0 else "ausgabe"
    if body.umbuchung:
        for t in rows:
            t.intern, t.intern_fix = True, True
    else:
        if body.kategorie not in alle_kategorien(s)[typ]:
            raise HTTPException(422, "Unbekannte Kategorie.")
        for t in rows:
            t.kategorie = body.kategorie  # auch „Sonstiges“: bewusst gewählt gilt als erledigt
        lernen.wieder_lernen(s, rows)
        stichwort = body.haendler.strip().lower()
        if body.merken and len(stichwort) >= 3 and body.kategorie not in FALLBACK.values():
            regel = s.scalar(select(RegelRow).where(RegelRow.stichwort == stichwort, RegelRow.typ == typ))
            if regel:
                regel.kategorie = body.kategorie
            else:
                s.add(RegelRow(stichwort=stichwort, kategorie=body.kategorie, typ=typ))
            s.flush()
            regeln_laden(s)
    sync_contracts(s, ctx.today())
    s.commit()
    ausgeblendet = _ausgeblendet(s)
    return {"zugeordnet": len(rows), "offen": sum(_haendler(t).lower() not in ausgeblendet for t in _unklare(s))}
