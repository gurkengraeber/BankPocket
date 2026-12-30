"""Logos: ausliefern, suchen und für Verträge oder Händler selbst festlegen."""
from __future__ import annotations

import secrets
import threading
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import logos
from ..logo_wahl import BILD, KEINS, benutzte_bilder
from ..contracts import haendler_schluessel
from ..db import LOGOS_AUS, ContractRow, HaendlerLogo, TransactionRow, kv_get
from ..personen import LogoBild
from .deps import get_db

router = APIRouter(prefix="/api")
_lock = threading.Lock()  # sonst räumt eine Anfrage das Bild weg, das eine andere gerade erst anlegt

Art = Literal["vertrag", "buchung"]


class LogoIn(BaseModel):
    """Eines von beiden: logo (bekannte Adresse, „keins“ oder leer für automatisch) oder eine beliebige Internetadresse."""
    logo: str | None = Field(None, max_length=100)
    adresse: str | None = Field(None, max_length=300)


def _holen_erlaubt(request: Request) -> bool:
    with request.app.state.kassen.erste.session_factory() as s:
        return not kv_get(s, LOGOS_AUS)


@router.get("/logo/{domain}")
def logo(domain: str, request: Request):
    """Logo eines bekannten Anbieters – einmal geholt, dann aus `data/logos/` – oder ein eigenes Bild."""
    kopf = {"Cache-Control": "private, max-age=2592000"}
    if domain.startswith(BILD):
        with request.app.state.zentrale.session_factory() as z:
            bild = z.get(LogoBild, domain.removeprefix(BILD))
        if bild is None:
            raise HTTPException(404, "Kein Logo")
        return Response(bild.daten, media_type=logos.bildtyp(bild.daten) or "image/png", headers=kopf)
    datei = logos.logo_datei(request.app.state.kassen.erste.settings.data_dir, domain.lower(), holen=_holen_erlaubt(request))
    if not datei:
        raise HTTPException(404, "Kein Logo")
    return FileResponse(datei, media_type=logos.bildtyp(datei.read_bytes()[:16]) or "image/png", headers=kopf)


@router.get("/logos/suche")
def suche(request: Request, text: str = ""):
    """Bekannte Anbieter zum Text. Ist er selbst eine Internetadresse, lässt sich auch deren Logo holen."""
    treffer, adresse = logos.suchen(text[:100]), logos.adresse_lesen(text)
    return {"treffer": treffer, "adresse": adresse if adresse not in treffer and _holen_erlaubt(request) else None}


def _ziel(s: Session, art: str, nr: int) -> ContractRow | str:
    """Der Vertrag oder der Händler, für den das Logo gelten soll."""
    if art == "vertrag":
        c = s.get(ContractRow, nr)
        if not c or c.entfernt:
            raise HTTPException(404, "Vertrag nicht gefunden")
        return c
    t = s.get(TransactionRow, nr)
    if not t:
        raise HTTPException(404, "Buchung nicht gefunden")
    schluessel = haendler_schluessel(t.gegenpartei, t.verwendungszweck)
    if not schluessel:
        raise HTTPException(422, "Bei dieser Buchung steht kein Name, zu dem sich ein Logo merken lässt.")
    return schluessel


def _festlegen(request: Request, s: Session, ziel: ContractRow | str, wahl: str, bild: bytes | None = None) -> dict:
    zentrale = request.app.state.zentrale
    with _lock:
        if bild is not None:
            kennung = secrets.token_hex(16)
            with zentrale.session_factory() as z:
                z.add(LogoBild(kennung=kennung, daten=bild))
                z.commit()
            wahl = BILD + kennung
        if isinstance(ziel, ContractRow):
            ziel.logo = wahl
        elif wahl:
            s.merge(HaendlerLogo(schluessel=ziel, logo=wahl))
        else:
            s.execute(delete(HaendlerLogo).where(HaendlerLogo.schluessel == ziel))
        s.commit()
        _aufraeumen(request)
    return {"logo_wahl": wahl}


def _aufraeumen(request: Request) -> None:
    """Eigene Bilder löschen, die in keiner Kasse mehr vorkommen."""
    with request.app.state.zentrale.session_factory() as z:
        da = set(z.scalars(select(LogoBild.kennung)))
        for ctx in request.app.state.kassen.alle() if da else ():
            with ctx.session_factory() as s:
                da -= benutzte_bilder(s)
        if da:
            z.execute(delete(LogoBild).where(LogoBild.kennung.in_(da)))
            z.commit()


@router.put("/logos/{art}/{nr}")
def logo_waehlen(art: Art, nr: int, body: LogoIn, request: Request, s: Session = Depends(get_db)):
    ziel = _ziel(s, art, nr)
    if body.adresse is None:
        wahl = body.logo or ""
        if wahl and wahl != KEINS and wahl not in logos.BEKANNT:
            raise HTTPException(422, "Dieses Logo gibt es nicht.")
        return _festlegen(request, s, ziel, wahl)
    adresse = logos.adresse_lesen(body.adresse)
    if adresse is None:
        raise HTTPException(422, "Das ist keine Internetadresse.")
    if adresse in logos.BEKANNT:
        return _festlegen(request, s, ziel, adresse)
    if not _holen_erlaubt(request):
        raise HTTPException(409, "Logos online holen ist in den Einstellungen ausgeschaltet.")
    try:
        bild = logos.abrufen(adresse)
    except httpx.HTTPError as e:
        raise HTTPException(502, "Der Logo-Dienst ist gerade nicht erreichbar.") from e
    if bild is None:
        raise HTTPException(404, f"Zu {adresse} gibt es kein Logo. Lade stattdessen ein Bild hoch.")
    return _festlegen(request, s, ziel, "", bild)


@router.put("/logos/{art}/{nr}/bild")
def logo_hochladen(art: Art, nr: int, datei: UploadFile, request: Request, s: Session = Depends(get_db)):
    ziel, bild = _ziel(s, art, nr), datei.file.read(logos.MAX_LOGO + 1)
    if len(bild) > logos.MAX_LOGO or logos.bildtyp(bild) != "image/png":
        raise HTTPException(422, "Dieses Bild geht nicht. Es muss ein PNG mit höchstens 200 KB sein.")
    return _festlegen(request, s, ziel, "", bild)
