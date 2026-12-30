"""Anmeldung, Einladungen und die Verwaltung der Personen."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import datenschutz
from ..auth import COOKIE, COOKIE_OFFEN, SESSION_TAGE, erzeuge_offen, erzeuge_token, hash_passwort, pruefe_passwort
from ..personen import MAX_BILD, Person, PersonenFehler, neue_wiederherstellung, passwort_setzen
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
    name: str | None = Field(default=None, max_length=60)
    passwort: str = Field(max_length=1000)


class PasswortIn(BaseModel):
    alt: str = Field(max_length=1000)
    neu: str = Field(max_length=1000)


class EinrichtenIn(BaseModel):
    code: str = Field(default="", max_length=100)
    name: str = Field(max_length=60)
    passwort: str = Field(max_length=1000)
    hoher_datenschutz: bool = False


class VergessenIn(BaseModel):
    code: str = Field(max_length=100)
    passwort: str = Field(max_length=1000)


class CodeIn(BaseModel):
    passwort: str = Field(max_length=1000)


class SperreIn(BaseModel):
    minuten: Literal[0, 1, 5, 15, 60]  # 0: nie


class PinIn(BaseModel):
    passwort: str = Field(max_length=1000)
    pin: str | None = Field(pattern=r"^[0-9]{4,8}$")  # None: PIN entfernen


class EntsperrenIn(BaseModel):
    pin: str | None = Field(default=None, max_length=20)
    passwort: str = Field(default="", max_length=1000)


class ProfilIn(BaseModel):
    name: str = Field(max_length=60)


class PersonIn(BaseModel):
    name: str = Field(max_length=60)
    eigener_name: str | None = Field(default=None, max_length=60)


def _cookie(request: Request, response: Response, name: str, wert: str) -> None:
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(name, wert, max_age=SESSION_TAGE * 86400, httponly=True, samesite="strict", secure=https, path="/")


def _offen_halten(request: Request, response: Response, p: Person, sitzung: str | None = None) -> None:
    """Die automatische Sperre zählt für dieses Gerät ab jetzt von vorn."""
    _cookie(request, response, COOKIE_OFFEN, erzeuge_offen(p.geheimnis.encode(), sitzung or request.cookies[COOKIE]))


def _anmelden(request: Request, response: Response, p: Person) -> None:
    sitzung = erzeuge_token(p.id, p.geheimnis.encode())
    _cookie(request, response, COOKIE, sitzung)
    _offen_halten(request, response, p, sitzung)


def _nur_mit_anmeldung(request: Request) -> None:
    if not request.app.state.ctx.settings.auth:
        raise HTTPException(409, "Die Anmeldung ist auf diesem Server ausgeschaltet.")


@router.get("/auth")
def auth_status(request: Request):
    zentrale, aktiv = request.app.state.zentrale, request.app.state.ctx.settings.auth
    ich, gesperrt = request.state.person, request.state.gesperrt
    sperre = {"minuten": ich.sperre_minuten or 0 if ich and aktiv else 0, "pin": bool(ich and ich.pin_gilt), "gesperrt": gesperrt}
    angemeldet = ich is not None
    if gesperrt:
        ich = None  # Namen und Kassen erst nach dem Entsperren
    with zentrale.session_factory() as z:
        return {"aktiv": aktiv, "passwort_gesetzt": bool(zentrale.betreiber(z).passwort_hash),
                "einrichtungscode_noetig": zentrale.code_noetig, "angemeldet": angemeldet,
                "name_noetig": len(zentrale.mit_passwort(z)) > 1, "sperre": sperre,
                "person": {"id": ich.id, "name": ich.name, "betreiber": ich.betreiber, "bild": ich.bild_stand,
                           "wiederherstellung": bool(ich.wiederherstellung_hash)} if ich else None,
                "kassen": request.app.state.teilen.kassen_von(ich.id) if ich else []}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    zentrale, bremse = request.app.state.zentrale, request.app.state.login_bremse
    with zentrale.session_factory() as z:
        personen = zentrale.mit_passwort(z)
        if not personen:
            raise HTTPException(409, "BankPocket ist noch nicht eingerichtet. Bitte lade die Seite neu.")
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
        p.pin_fehler = 0
        z.commit()
        _anmelden(request, response, p)
        return {"ok": True, "name": p.name}


@router.post("/einrichten")
def einrichten(body: EinrichtenIn, request: Request, response: Response):
    """Ersteinrichtung im Browser, nur solange es kein Passwort gibt und nur mit dem Code vom Server
    (abschaltbar mit BANKPOCKET_EINRICHTUNGSCODE=aus)."""
    _nur_mit_anmeldung(request)
    zentrale = request.app.state.zentrale
    try:
        nr, code = zentrale.einrichten(body.code, body.name, body.passwort)
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e
    if body.hoher_datenschutz:
        datenschutz.setzen(request.app.state.kassen.erste, logos=False, kurse=False)
    with zentrale.session_factory() as z:
        _anmelden(request, response, z.get(Person, nr))
    return {"wiederherstellungscode": code}


@router.post("/passwort-vergessen")
def passwort_vergessen(body: VergessenIn, request: Request, response: Response):
    """Neues Passwort mit dem Wiederherstellungscode. Alle bisherigen Geräte der Person werden abgemeldet."""
    _nur_mit_anmeldung(request)
    zentrale = request.app.state.zentrale
    try:
        nr, code = zentrale.wiederherstellen(body.code, body.passwort)
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e
    with zentrale.session_factory() as z:
        p = z.get(Person, nr)
        _anmelden(request, response, p)
        return {"wiederherstellungscode": code, "name": p.name}


@router.post("/wiederherstellungscode")
def wiederherstellungscode(body: CodeIn, request: Request):
    """Neuen Code erstellen. Fragt nach dem Passwort: Eine offen gelassene Sitzung soll nicht dafür genügen."""
    _nur_mit_anmeldung(request)
    with request.app.state.zentrale.session_factory() as z:
        p = _mit_passwort(request, z, body.passwort, "Das Passwort stimmt nicht.")
        code = neue_wiederherstellung(p)
        z.commit()
    return {"wiederherstellungscode": code}


@router.put("/profil")
def profil(body: ProfilIn, request: Request):
    try:
        return {"name": request.app.state.zentrale.umbenennen(request.state.person.id, body.name)}
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e


@router.put("/profil/bild")
def bild_setzen(datei: UploadFile, request: Request):
    try:
        return {"bild": request.app.state.zentrale.bild_setzen(request.state.person.id, datei.file.read(MAX_BILD + 1))}
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e


@router.delete("/profil/bild", status_code=204)
def bild_loeschen(request: Request):
    request.app.state.zentrale.bild_setzen(request.state.person.id, None)


@router.get("/personen/{person_id}/bild")
def bild(person_id: int, request: Request):
    ich, zentrale = request.state.person, request.app.state.zentrale
    with zentrale.session_factory() as z:
        jpeg = zentrale.bild(z, person_id) if (
            ich.betreiber or ich.id == person_id or request.app.state.teilen.teilen_sich_eine(ich.id, person_id)) else None
    if jpeg is None:
        raise HTTPException(404, "Kein Bild")
    return Response(jpeg, media_type="image/jpeg")


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(COOKIE_OFFEN, path="/")
    return {"ok": True}


@router.post("/einladung/pruefen")
def einladung_pruefen(body: TokenIn, request: Request):
    zentrale = request.app.state.zentrale
    with zentrale.session_factory() as z:
        p = zentrale.eingeladen(z, body.token, request.app.state.ctx.now())
        return {"gueltig": p is not None, "name": p.name if p else None, "neu": bool(p and not p.passwort_hash)}


@router.post("/einladung/annehmen")
def einladung_annehmen(body: AnnehmenIn, request: Request, response: Response):
    _nur_mit_anmeldung(request)
    zentrale = request.app.state.zentrale
    try:
        nr, code = zentrale.annehmen(body.token, body.passwort, request.app.state.ctx.now(),
                                     lambda: request.app.state.kassen.anlegen().nr, body.name)
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e
    with zentrale.session_factory() as z:
        _anmelden(request, response, z.get(Person, nr))
    return {"wiederherstellungscode": code}


def _mit_passwort(request: Request, z, passwort: str, meldung: str) -> Person:
    """Die angemeldete Person, wenn sie ihr Passwort noch einmal richtig eingegeben hat."""
    bremse = request.app.state.login_bremse
    schluessel = f"#{request.state.person.id}"  # eigene Zählung: eine offene Sitzung soll kein Passwort durchprobieren
    if not bremse.versuch(schluessel):
        raise HTTPException(429, "Zu viele Fehlversuche – bitte 5 Minuten warten.")
    p = z.get(Person, request.state.person.id)
    if p is None or not pruefe_passwort(passwort, p.passwort_hash):
        raise HTTPException(422, meldung)
    bremse.erfolg(schluessel)
    return p


@router.put("/passwort")
def passwort_aendern(body: PasswortIn, request: Request, response: Response):
    """Eigenes Passwort ändern. Andere Geräte werden dabei abgemeldet, dieses bleibt angemeldet."""
    _nur_mit_anmeldung(request)
    with request.app.state.zentrale.session_factory() as z:
        p = _mit_passwort(request, z, body.alt, "Das bisherige Passwort stimmt nicht.")
        try:
            passwort_setzen(p, body.neu)
        except PersonenFehler as e:
            raise HTTPException(422, str(e)) from e
        z.commit()
        _anmelden(request, response, p)
    return {"ok": True}


@router.put("/sperre")
def sperre_setzen(body: SperreIn, request: Request, response: Response):
    """Nach wie vielen Minuten ohne Nutzung die Geräte dieser Person sperren."""
    _nur_mit_anmeldung(request)
    with request.app.state.zentrale.session_factory() as z:
        p = z.get(Person, request.state.person.id)
        p.sperre_minuten = body.minuten
        z.commit()
        _offen_halten(request, response, p)
    return {"minuten": body.minuten}


@router.put("/pin")
def pin_setzen(body: PinIn, request: Request):
    """PIN zum Entsperren festlegen oder entfernen. Fragt nach dem Passwort wie beim Wiederherstellungscode."""
    _nur_mit_anmeldung(request)
    with request.app.state.zentrale.session_factory() as z:
        p = _mit_passwort(request, z, body.passwort, "Das Passwort stimmt nicht.")
        p.pin_hash, p.pin_fehler = hash_passwort(body.pin) if body.pin else None, 0
        z.commit()
    return {"pin": bool(body.pin)}


@router.post("/aktiv")
def aktiv(request: Request, response: Response):
    """Die Oberfläche wird gerade benutzt. Nur das zählt, nicht jede Anfrage: Manche Seiten laden von selbst nach."""
    _nur_mit_anmeldung(request)
    _offen_halten(request, response, request.state.person)
    return {"ok": True}


@router.post("/sperren")
def sperren(response: Response):
    response.delete_cookie(COOKIE_OFFEN, path="/")
    return {"ok": True}


@router.post("/entsperren")
def entsperren(body: EntsperrenIn, request: Request, response: Response):
    """Mit PIN oder Passwort. Nach fünf falschen PINs geht nur noch das Passwort."""
    _nur_mit_anmeldung(request)
    zentrale, ich = request.app.state.zentrale, request.state.person
    if body.pin is not None:
        try:
            if not zentrale.pin_pruefen(ich.id, body.pin):
                raise HTTPException(422, "Die PIN stimmt nicht.")
        except PersonenFehler as e:
            raise HTTPException(422, str(e)) from e
    else:
        with zentrale.session_factory() as z:
            p = _mit_passwort(request, z, body.passwort, "Das Passwort stimmt nicht.")
            p.pin_fehler = 0
            z.commit()
    _offen_halten(request, response, ich)
    return {"ok": True}


@router.get("/personen", dependencies=[Depends(betreiber_noetig)])
def personen(request: Request):
    zentrale, ctx = request.app.state.zentrale, request.app.state.ctx
    with zentrale.session_factory() as z:
        return {"moeglich": ctx.settings.auth, "personen": [{
            "id": p.id, "name": p.name, "betreiber": p.betreiber, "aktiv": bool(p.passwort_hash), "bild": p.bild_stand,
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
    zentrale = request.app.state.zentrale
    try:
        with zentrale.session_factory() as z:
            p = z.get(Person, person_id)
        if p and not p.betreiber:
            request.app.state.teilen.person_austragen(person_id)
        verwaist = zentrale.entfernen(person_id)
    except PersonenFehler as e:
        raise HTTPException(422, str(e)) from e
    for nr in verwaist:
        request.app.state.kassen.stilllegen(nr)
    request.app.state.teilen.auffrischen()
