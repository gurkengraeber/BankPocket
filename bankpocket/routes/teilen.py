"""Gemeinsame Kassen verwalten. Jede Anfrage gilt für die angemeldete Person, unabhängig von der gewählten Kasse."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..personen import PersonenFehler

router = APIRouter(prefix="/api/kassen")


class KasseIn(BaseModel):
    name: str = Field(max_length=40)
    mitglieder: list[int] = Field(default=[], max_length=50)


class NameIn(BaseModel):
    name: str = Field(max_length=40)


class MitgliedIn(BaseModel):
    person_id: int


class KontoIn(BaseModel):
    konto_id: int
    verlauf: Literal["mitnehmen", "behalten", "loeschen"] = "behalten"  # was mit den bisherigen Buchungen geschieht


def _tun(aktion, *args):
    try:
        return aktion(*args)
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e


@router.get("")
def kassen(request: Request):
    """Die eigenen gemeinsamen Kassen und alle, die man aufnehmen kann."""
    teilen, zentrale, ich = request.app.state.teilen, request.app.state.zentrale, request.state.person
    with zentrale.session_factory() as z:
        andere = [{"id": p.id, "name": p.name} for p in zentrale.mit_passwort(z) if p.id != ich.id]
    return {"kassen": teilen.details(ich.id), "personen": andere}


@router.post("", status_code=201)
def anlegen(body: KasseIn, request: Request):
    return {"nr": _tun(request.app.state.teilen.anlegen, request.state.person.id, body.name, body.mitglieder)}


# steht vor /{nr}/…, liest aber nur die eigene Kasse
@router.get("/auswahl")
def auswahl(request: Request):
    return _tun(request.app.state.teilen.auswahl, request.state.person.id)


@router.patch("/{nr}")
def umbenennen(nr: int, body: NameIn, request: Request):
    _tun(request.app.state.teilen.umbenennen, nr, request.state.person.id, body.name)
    return {"ok": True}


@router.delete("/{nr}", status_code=204)
def aufloesen(nr: int, request: Request):
    _tun(request.app.state.teilen.aufloesen, nr, request.state.person.id)


@router.post("/{nr}/mitglieder", status_code=201)
def aufnehmen(nr: int, body: MitgliedIn, request: Request):
    _tun(request.app.state.teilen.aufnehmen, nr, request.state.person.id, body.person_id)
    return {"ok": True}


@router.delete("/{nr}/mitglieder/{person_id}", status_code=204)
def herausnehmen(nr: int, person_id: int, request: Request):
    _tun(request.app.state.teilen.herausnehmen, nr, request.state.person.id, person_id)


@router.post("/{nr}/konten", status_code=201)
def konto_zuordnen(nr: int, body: KontoIn, request: Request):
    """Zuordnen und gleich abrufen, damit die Umsätze nicht erst beim nächsten geplanten Lauf kommen."""
    privat, conn_id = _tun(request.app.state.teilen.zuordnen, nr, request.state.person.id, body.konto_id, body.verlauf)
    return {"kasse": privat.nr, "gestartet": privat.manager.alle_starten(str(request.base_url), [conn_id])}


@router.get("/{nr}/konten/{konto_id}/verlauf")
def verlauf(nr: int, konto_id: int, request: Request):
    return {"buchungen": _tun(request.app.state.teilen.verlauf, nr, request.state.person.id, konto_id)}


@router.post("/{nr}/konten/{konto_id}/verlauf")
def verlauf_mitnehmen(nr: int, konto_id: int, request: Request):
    """Buchungen von vor der Zuordnung aus der eigenen in die gemeinsame Kasse umziehen."""
    return {"buchungen": _tun(request.app.state.teilen.verlauf_mitnehmen, nr, request.state.person.id, konto_id)}


@router.delete("/{nr}/konten/{konto_id}", status_code=204)
def konto_zurueckholen(nr: int, konto_id: int, request: Request):
    _tun(request.app.state.teilen.zurueckholen, nr, request.state.person.id, konto_id)
