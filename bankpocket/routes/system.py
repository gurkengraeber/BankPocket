"""Hinweise, Push und Einstellungen."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .. import backup, datenschutz, lernen, version
from ..db import Account, KeyValue, Notice, TransactionRow, kv_get
from ..personen import GeraeteAbo
from ..service import eigene_namen, eigene_namen_zuruecknehmen, markiere_interne_umbuchungen, sync_contracts
from .deps import betreiber_noetig, get_ctx, get_db

router = APIRouter(prefix="/api")


class GelesenIn(BaseModel):
    ids: list[int] | None = None


class PushKeys(BaseModel):
    p256dh: str
    auth: str


class PushAboIn(BaseModel):
    endpoint: str
    keys: PushKeys


class PushAboDel(BaseModel):
    endpoint: str


@router.get("/health")
def health():
    # version: Stand der Dateien auf dem Server, gestartet: Stand des laufenden Codes (weicht ab: Neustart steht aus)
    return {"ok": True, "version": version.gelesen(), "gestartet": version.GESTARTET}


@router.get("/hinweise")
def hinweise(s: Session = Depends(get_db)):
    rows = s.scalars(select(Notice).order_by(Notice.erstellt_am.desc(), Notice.id.desc()).limit(50))
    return [{"id": n.id, "art": n.art, "titel": n.titel, "text": n.text, "link": n.link,
             "erstellt_am": n.erstellt_am, "gelesen": n.gelesen} for n in rows]


@router.post("/hinweise/gelesen")
def hinweise_gelesen(body: GelesenIn, s: Session = Depends(get_db)):
    q = update(Notice).values(gelesen=True)
    if body.ids:
        q = q.where(Notice.id.in_(body.ids))
    s.execute(q)
    s.commit()
    return {"ok": True}


@router.get("/push")
def push_info(request: Request, ctx=Depends(get_ctx)):
    with request.app.state.zentrale.session_factory() as z:
        abos = len(list(z.scalars(_meine_geraete(request))))
    return {"schluessel": ctx.notifier.public_key(), "abos": abos}


def _meine_geraete(request: Request):
    return select(GeraeteAbo).where(GeraeteAbo.person_id == request.state.person.id)


@router.post("/push/abo", status_code=201)
def push_abo(body: PushAboIn, request: Request):
    """Der Browser gehört ab jetzt der angemeldeten Person, auch wenn ihn vorher jemand anderes benutzt hat."""
    with request.app.state.zentrale.session_factory() as z:
        abo = z.scalar(select(GeraeteAbo).where(GeraeteAbo.endpoint == body.endpoint))
        if abo is None:
            abo = GeraeteAbo(endpoint=body.endpoint)
            z.add(abo)
        abo.person_id, abo.p256dh, abo.auth = request.state.person.id, body.keys.p256dh, body.keys.auth
        z.commit()
    return {"ok": True}


@router.delete("/push/abo")
def push_abo_loeschen(body: PushAboDel, request: Request):
    with request.app.state.zentrale.session_factory() as z:
        z.execute(delete(GeraeteAbo).where(GeraeteAbo.endpoint == body.endpoint,
                                           GeraeteAbo.person_id == request.state.person.id))
        z.commit()
    return {"ok": True}


@router.post("/push/test")
def push_test(request: Request, ctx=Depends(get_ctx)):
    gesendet = ctx.notifier._push_alle({"titel": "BankPocket", "text": "Push-Benachrichtigungen funktionieren.",
                                        "link": "#/einstellungen", "tag": "test"}, _meine_geraete(request))
    return {"gesendet": gesendet}


@router.get("/einstellungen")
def einstellungen(request: Request, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    sched = getattr(request.app.state, "scheduler", None)
    return {"abrufzeiten": [z.strftime("%H:%M") for z in ctx.settings.abrufzeiten],
            "naechster_abruf": sched.naechster if sched else None,
            "automatisch": ctx.settings.scheduler,
            "produkt_id_gesetzt": bool(ctx.settings.fints_product_id),
            "eigene_namen": kv_get(s, "eigene_namen") or "",
            "lernen": lernen.an(s),
            # None: nicht deine Einstellung
            **{was: datenschutz.erlaubt(request.app.state.kassen.erste, was) if request.state.person.betreiber else None
               for was in datenschutz.AUS},
            "sicherung": _sicherung(request.app.state.kassen.erste) if request.state.person.betreiber else None}


class SchalterIn(BaseModel):
    an: bool


@router.put("/einstellungen/logos", dependencies=[Depends(betreiber_noetig)])
def logos_setzen(body: SchalterIn, request: Request):
    """Darf der Server Logos aus dem Internet holen? Gilt für alle Kassen, gespeicherte Logos bleiben sichtbar."""
    datenschutz.setzen(request.app.state.kassen.erste, logos=body.an)
    return {"logos": body.an}


@router.put("/einstellungen/kurse", dependencies=[Depends(betreiber_noetig)])
def kurse_setzen(body: SchalterIn, request: Request):
    """Darf der Abruf bei Trade Republic nach Kursverläufen für Depots anderer Banken fragen? Gilt für alle Kassen."""
    datenschutz.setzen(request.app.state.kassen.erste, kurse=body.an)
    return {"kurse": body.an}


@router.put("/einstellungen/lernen")
def lernen_setzen(body: SchalterIn, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    """Darf diese Kasse aus Korrekturen lernen? Selbst gewählte Kategorien und Regeln bleiben in jedem Fall."""
    lernen.umschalten(s, body.an)
    sync_contracts(s, ctx.today())
    s.commit()
    return {"lernen": body.an}


class EigeneNamen(BaseModel):
    namen: str = ""


@router.put("/einstellungen/eigene-namen")
def eigene_namen_setzen(body: EigeneNamen, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    """Eigener Name (mehrere mit Komma): Buchungen mit diesem Namen als Gegenseite gelten als Umbuchung."""
    namen = ", ".join(n.strip() for n in body.namen.replace("\n", ",").split(",") if n.strip())[:300]
    # Markierungen aus der Zeit vor dem Merker nachtragen: Umbuchung ohne Gegenbuchung, ohne eigene IBAN als
    # Gegenseite und mit dem bisherigen Namen – die kam über den Namen zustande.
    eigene_ibans = {i for i in s.scalars(select(Account.iban)) if i}
    for woerter in eigene_namen(s):
        for t in s.scalars(select(TransactionRow).where(
                TransactionRow.intern.is_(True), TransactionRow.intern_fix.is_(False),
                TransactionRow.intern_name.is_(False), TransactionRow.gegenbuchung_id.is_(None),
                func.lower(TransactionRow.gegenpartei).like(f"%{woerter[0]}%"))):
            if t.iban_gegenpartei not in eigene_ibans and set(woerter) <= set(
                    re.findall(r"[^\W\d_]+", (t.gegenpartei or "").lower())):
                t.intern_name = True
    s.flush()
    vorher = s.scalar(select(func.count()).select_from(TransactionRow).where(TransactionRow.intern.is_(True)))
    zurueck = eigene_namen_zuruecknehmen(s)
    kv = s.get(KeyValue, "eigene_namen")
    if kv:
        kv.value = namen
    else:
        s.add(KeyValue(key="eigene_namen", value=namen))
    s.flush()
    markiere_interne_umbuchungen(s)
    s.flush()
    sync_contracts(s, ctx.today())
    nachher = s.scalar(select(func.count()).select_from(TransactionRow).where(TransactionRow.intern.is_(True)))
    s.commit()
    return {"eigene_namen": namen, "neu_markiert": max(nachher - vorher, 0),
            "zurueckgenommen": max(vorher - nachher, 0) if zurueck else 0}


def _sicherung(ctx) -> dict:
    """ctx: die erste Kasse. Die Sicherung umfasst immer alle, ihr Stand steht nur dort."""
    with ctx.session_factory() as s:
        stand = backup.stand(s)
    return {**stand, "passwort_gesetzt": bool(ctx.settings.backup_passwort),
            "ohne_db_schluessel": bool(ctx.settings.db_schluessel()) and not ctx.settings.backup_passwort,
            "ziel": ctx.settings.backup_ziel.split(":")[0] if ctx.settings.backup_ziel else None}


@router.post("/sicherung", dependencies=[Depends(betreiber_noetig)])
def sicherung_jetzt(request: Request):
    erste = request.app.state.kassen.erste
    backup.taeglich(erste, erzwingen=True)
    return _sicherung(erste)
