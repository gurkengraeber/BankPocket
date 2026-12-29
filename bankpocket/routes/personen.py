"""Anmeldung, Einladungen und die Verwaltung der Personen."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..auth import COOKIE, SESSION_TAGE, erzeuge_token, pruefe_passwort
from ..personen import Person, PersonenFehler, passwort_setzen
from .deps import betreiber_noetig

router = APIRouter(prefix="/api")

# Gegen Laufzeitvergleiche: Auch ein unbekannter Name rechnet einmal scrypt. Passt zu keinem Passwort.
_LEERER_HASH = "scrypt$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="


class LoginIn(BaseModel):
    name: str = Field(default="", max_length=100)
    passwort: str = Field(max_length=1000)


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)


class AnnehmenIn(TokenIn):
    passwort: str = Field(max_length=1000)


class PasswortIn(BaseModel):
    alt: str = Field(max_length=1000)
    neu: str = Field(max_length=1000)


class PersonIn(BaseModel):
    name: str = Field(max_length=60)
    eigener_name: str | None = Field(default=None, max_length=60)


def _anmelden(request: Request, response: Response, p: Person) -> None:
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, erzeuge_token(p.id, p.geheimnis.encode()), max_age=SESSION_TAGE * 86400, httponly=True,
                        samesite="strict", secure=https, path="/")


@router.get("/auth")
def auth_status(request: Request):
    zentrale, aktiv = request.app.state.zentrale, request.app.state.ctx.settings.auth
    ich = request.state.person
    with zentrale.session_factory() as z:
        return {"aktiv": aktiv, "passwort_gesetzt": bool(zentrale.betreiber(z).passwort_hash),
                "angemeldet": ich is not None, "name_noetig": len(zentrale.mit_passwort(z)) > 1,
                "person": {"name": ich.name, "betreiber": ich.betreiber} if ich else None}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    zentrale, bremse = request.app.state.zentrale, request.app.state.login_bremse
    with zentrale.session_factory() as z:
        personen = zentrale.mit_passwort(z)
        if not personen:
            raise HTTPException(409, "Noch kein Passwort gesetzt (python -m bankpocket.passwort).")
        allein = len(personen) == 1
        p = personen[0] if allein else zentrale.nach_name(z, body.name)
        # Je Name gezählt: Wer sich vertippt, sperrt nicht die anderen aus
        schluessel = "" if allein else " ".join(body.name.split()).casefold()
        if not bremse.versuch(schluessel):
            raise HTTPException(429, "Zu viele Fehlversuche – bitte 5 Minuten warten.")
        gespeichert = p.passwort_hash if p else None
        if not pruefe_passwort(body.passwort, gespeichert or _LEERER_HASH) or not gespeichert:
            raise HTTPException(401, "Passwort falsch." if allein else "Name oder Passwort falsch.")
        bremse.erfolg(schluessel)
        _anmelden(request, response, p)
    return {"ok": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/einladung/pruefen")
def einladung_pruefen(body: TokenIn, request: Request):
    zentrale = request.app.state.zentrale
    with zentrale.session_factory() as z:
        p = zentrale.eingeladen(z, body.token, request.app.state.ctx.now())
        return {"gueltig": p is not None, "name": p.name if p else None}


@router.post("/einladung/annehmen")
def einladung_annehmen(body: AnnehmenIn, request: Request, response: Response):
    if not request.app.state.ctx.settings.auth:
        raise HTTPException(409, "Die Anmeldung ist auf diesem Server ausgeschaltet.")
    zentrale = request.app.state.zentrale
    try:
        nr = zentrale.annehmen(body.token, body.passwort, request.app.state.ctx.now(),
                               lambda: request.app.state.kassen.anlegen().nr)
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e
    with zentrale.session_factory() as z:
        _anmelden(request, response, z.get(Person, nr))
    return {"ok": True}


@router.put("/passwort")
def passwort_aendern(body: PasswortIn, request: Request, response: Response):
    """Eigenes Passwort ändern. Andere Geräte werden dabei abgemeldet, dieses bleibt angemeldet."""
    if not request.app.state.ctx.settings.auth:
        raise HTTPException(409, "Die Anmeldung ist auf diesem Server ausgeschaltet.")
    bremse = request.app.state.login_bremse
    schluessel = f"#{request.state.person.id}"  # eigene Zählung: eine offene Sitzung soll kein Passwort durchprobieren
    if not bremse.versuch(schluessel):
        raise HTTPException(429, "Zu viele Fehlversuche – bitte 5 Minuten warten.")
    with request.app.state.zentrale.session_factory() as z:
        p = z.get(Person, request.state.person.id)
        if p is None or not pruefe_passwort(body.alt, p.passwort_hash):
            raise HTTPException(422, "Das bisherige Passwort stimmt nicht.")
        bremse.erfolg(schluessel)
        try:
            passwort_setzen(p, body.neu)
        except PersonenFehler as e:
            raise HTTPException(422, str(e)) from e
        z.commit()
        _anmelden(request, response, p)
    return {"ok": True}


@router.get("/personen", dependencies=[Depends(betreiber_noetig)])
def personen(request: Request):
    zentrale, ctx = request.app.state.zentrale, request.app.state.ctx
    with zentrale.session_factory() as z:
        return {"moeglich": ctx.settings.auth, "personen": [{
            "id": p.id, "name": p.name, "betreiber": p.betreiber, "aktiv": bool(p.passwort_hash),
            "einladung_bis": p.einladung_bis if p.einladung_bis and p.einladung_bis > ctx.now() else None,
        } for p in z.scalars(select(Person).order_by(Person.id))]}


@router.post("/personen", status_code=201, dependencies=[Depends(betreiber_noetig)])
def person_anlegen(body: PersonIn, request: Request):
    ctx = request.app.state.ctx
    if not ctx.settings.auth:
        raise HTTPException(409, "Weitere Personen brauchen eine Anmeldung, sie ist auf diesem Server ausgeschaltet.")
    try:
        nr, token = request.app.state.zentrale.anlegen(body.name, body.eigener_name, ctx.now())
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e
    return {"id": nr, "token": token}


@router.post("/personen/{person_id}/einladung", dependencies=[Depends(betreiber_noetig)])
def person_neu_einladen(person_id: int, request: Request):
    try:
        return {"token": request.app.state.zentrale.neu_einladen(person_id, request.app.state.ctx.now())}
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e


@router.delete("/personen/{person_id}", status_code=204, dependencies=[Depends(betreiber_noetig)])
def person_entfernen(person_id: int, request: Request):
    """Die Person kann sich nicht mehr anmelden. Ihre Daten bleiben auf dem Server liegen (kassen.stilllegen)."""
    try:
        verwaist = request.app.state.zentrale.entfernen(person_id)
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e
    for nr in verwaist:
        request.app.state.kassen.stilllegen(nr)
