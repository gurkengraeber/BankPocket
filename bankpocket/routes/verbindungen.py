"""Bankverbindungen (FinTS) einrichten, abrufen, Freigaben bestätigen."""
from __future__ import annotations

import json
import re
from urllib.parse import urlencode
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import bankliste
from ..db import Account, Connection
from ..fetchers.base import FetchError
from ..fetchers.enablebanking import BANKEN as EB_BANKEN
from ..fetchers.enablebanking import verbindung_aus_state
from ..fetchers.fints_source import BANKEN
from .deps import get_ctx, get_db

router = APIRouter(prefix="/api")

FREIGABE_GUELTIG_TAGE = 90
# Weitere Quellen neben FinTS-Banken (Art → Anzeigename)
QUELLEN = {"trade_republic": "Trade Republic", "binance": "Binance", "splitwise": "Splitwise",
           "enablebanking": "Bank Norwegian"}
# Quellen, die unter anderem Namen in der Oberfläche erscheinen (Kachelfarbe, Kontoquelle)
BANK_FUER_QUELLE = {"enablebanking": "norwegian"}


class VerbindungIn(BaseModel):
    art: str = "fints"  # fints | trade_republic | binance | splitwise | enablebanking
    # bei fints: ing | consorsbank | andere (dann über BLZ aus der Bankliste); bei enablebanking: norwegian | consorsbank | n26 | revolut | commerzbank | santander | bunq | wise | paypal
    bank: str | None = None
    login: str = ""
    pin: str = ""  # bei enablebanking leer, wenn die Zugangsdaten einer bestehenden Verbindung mitgenutzt werden
    blz: str | None = None
    url: str | None = None
    name: str | None = None


def _handynummer(login: str) -> str:
    """Trade Republic erwartet die Handynummer mit Ländervorwahl (+49 …); 0170 … wird als deutsche Nummer gelesen."""
    login = re.sub(r"[\s/()-]", "", login)
    if login.startswith("00"):
        login = "+" + login[2:]
    elif login.startswith("0"):
        login = "+49" + login[1:]
    if not re.fullmatch(r"\+\d{8,15}", login):
        raise HTTPException(422, "Bitte die Handynummer deines Trade-Republic-Kontos mit Ländervorwahl angeben, "
                                 "z. B. +49 170 1234567.")
    return login


def _pruefen(body: VerbindungIn) -> tuple[str, str]:
    """Eingaben je Quelle prüfen und normalisieren → (login, pin)."""
    login, pin = body.login.strip(), body.pin.strip()
    if not pin:
        raise HTTPException(422, "Bitte die Zugangsdaten vollständig angeben.")
    if body.art == "trade_republic":
        login = _handynummer(login)
        if not re.fullmatch(r"\d{4}", pin):
            raise HTTPException(422, "Die Trade-Republic-PIN hat 4 Ziffern.")
    elif body.art == "binance":
        if len(login) < 20 or len(pin) < 20:
            raise HTTPException(422, "Bitte API-Key und Secret Key von Binance vollständig einfügen.")
    elif body.art == "enablebanking":
        if not re.fullmatch(r"[0-9a-fA-F-]{30,40}", login):
            raise HTTPException(422, "Bitte die Application-ID von Enable Banking einfügen (sieht aus wie 1a2b3c4d-…).")
        if "PRIVATE KEY" not in pin:
            raise HTTPException(422, "Bitte den privaten Schlüssel einfügen: den gesamten Inhalt der .pem-Datei "
                                     "von „BEGIN“ bis „END PRIVATE KEY“.")
    elif body.art == "splitwise":
        if len(pin) < 20:
            raise HTTPException(422, "Bitte den API-Schlüssel von Splitwise vollständig einfügen.")
    elif not login:
        raise HTTPException(422, "Bitte Login bzw. Zugangsnummer angeben.")
    return login, pin


class VerbindungPatch(BaseModel):
    login: str | None = None
    pin: str | None = None
    name: str | None = None


class EingabeIn(BaseModel):
    tan: str | None = None
    tan_verfahren: str | None = None
    tan_medium: str | None = None
    bestaetigt: bool | None = None
    code: str | None = None  # Enable Banking: eingefügte Rückkehr-Adresse oder Code


def _freigabe_faellig(c: Connection, ctx):
    if not c.letzte_freigabe or c.art not in ("fints", "enablebanking"):
        return None
    if c.art == "enablebanking" and c.client_data_enc:  # die Sitzung nennt ihr Ablaufdatum selbst
        try:
            bis = json.loads(ctx.vault.decrypt(c.client_data_enc)).get("valid_until")
            return datetime.fromisoformat(bis.replace("Z", "+00:00")).astimezone().date()
        except Exception:
            pass
    return (c.letzte_freigabe + timedelta(days=FREIGABE_GUELTIG_TAGE)).date()


def _redirect_urls(c: Connection, ctx) -> list[str] | None:
    """Bei Enable Banking eingetragene Rückkehr-Adressen, Stand letzter Abruf. None: noch nicht bekannt."""
    if c.art != "enablebanking" or not c.client_data_enc:
        return None
    try:
        return json.loads(ctx.vault.decrypt(c.client_data_enc)).get("redirect_urls")
    except Exception:
        return None


def verbindung_out(s: Session, c: Connection, ctx) -> dict:
    live = ctx.manager.live(c.id)
    if c.status == "laeuft" and live and not live["laeuft"]:
        # Der Abruf ist fertig, seit wir gelesen haben: Lese-Snapshot beenden und Endstatus nachladen
        s.commit()
        s.refresh(c)
    konten = [{"id": a.id, "name": a.name, "gruppe": ctx.zuordnung.teilung.abgegeben.get(a.id) or a.gruppe}
              for a in s.scalars(select(Account).where(Account.connection_id == c.id).order_by(Account.id))]
    return {
        "id": c.id, "kasse": ctx.nr, "art": c.art, "bank": c.bank, "name": c.name, "status": c.status, "meldung": c.meldung,
        "letzter_erfolg": c.letzter_erfolg, "letzter_versuch": c.letzter_versuch,
        "letzte_freigabe": c.letzte_freigabe,
        "freigabe_faellig_am": _freigabe_faellig(c, ctx),
        "tan_verfahren": c.tan_verfahren_name, "konten": konten, "live": live,
        "redirect_urls": _redirect_urls(c, ctx),
    }


def get_conn(s: Session, conn_id: int) -> Connection:
    c = s.get(Connection, conn_id)
    if not c:
        raise HTTPException(404, "Verbindung nicht gefunden")
    return c


def _rueckkehr_adresse(request: Request) -> str:
    """Enable Banking leitet nach der Freigabe auf diese Adresse zurück (muss dort eingetragen sein) und nimmt
    nur https. Ohne HTTPS dient https://localhost als Ziel: Die Seite lädt nicht, die Adresse wird eingefügt.
    Ist bei Enable Banking die Weiterleitungsseite eingetragen, nimmt der Abruf stattdessen sie."""
    basis = str(request.base_url) if request.url.scheme == "https" else "https://localhost/"
    return basis + "api/enablebanking/callback"


@router.get("/banken")
def banken():
    return [{"id": k, **v} for k, v in BANKEN.items()]


@router.get("/banken/suche")
def banken_suche(q: str = ""):
    return bankliste.suche(q)


@router.get("/verbindungen")
def verbindungen(s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return [verbindung_out(s, c, ctx) for c in s.scalars(select(Connection).order_by(Connection.id))]


@router.post("/verbindungen", status_code=201)
def verbindung_anlegen(body: VerbindungIn, request: Request, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    if ctx.zuordnung.teilung.name is not None:  # die anderen sähen sonst alle Konten dieses Zugangs
        raise HTTPException(409, "Verbinde die Bank in deiner eigenen Kasse und füge das Konto dann hier hinzu.")
    vorhanden = None
    if body.art == "enablebanking" and not body.login.strip() and not body.pin.strip():
        # weitere Bank über dieselbe Enable-Banking-Anwendung: Application-ID und Schlüssel mitnutzen
        vorhanden = s.scalar(select(Connection).where(Connection.art == "enablebanking").order_by(Connection.id))
    if vorhanden:
        login, pin = ctx.vault.decrypt_str(vorhanden.login_enc), ctx.vault.decrypt_str(vorhanden.pin_enc)
    else:
        login, pin = _pruefen(body)
    if body.art == "enablebanking":
        art, blz = body.art, ""
        bank = body.bank if body.bank in EB_BANKEN else BANK_FUER_QUELLE[body.art]
        name, url = body.name or EB_BANKEN[bank], _rueckkehr_adresse(request)
    elif body.art in QUELLEN:
        art, name, blz, url = body.art, body.name or QUELLEN[body.art], "", ""
        bank = BANK_FUER_QUELLE.get(body.art, body.art)
    elif body.art != "fints":
        raise HTTPException(422, "Unbekannte Datenquelle.")
    elif body.bank in BANKEN:
        vorlage = BANKEN[body.bank]
        art, bank, blz, url, name = "fints", body.bank, vorlage["blz"], vorlage["url"], body.name or vorlage["name"]
    else:
        blz = re.sub(r"\s", "", body.blz or "")
        eintrag = bankliste.nach_blz(blz)
        url = (body.url or "").strip() or (eintrag["url"] if eintrag else "")
        if not re.fullmatch(r"\d{8}", blz) or not url.startswith("https://"):
            raise HTTPException(422, "Bank nicht gefunden – bitte BLZ und FinTS-Adresse (https://…) angeben.")
        name = body.name or (eintrag["name"] if eintrag else f"Bank {blz}")
        art, bank = "fints", bankliste.familie(name, url)
    c = Connection(art=art, bank=bank, name=name, blz=blz, server_url=url,
                   login_enc=ctx.vault.encrypt(login), pin_enc=ctx.vault.encrypt(pin))
    s.add(c)
    s.commit()
    ctx.manager.starten(c.id, interaktiv=True, erstverbindung=True, adresse=str(request.base_url))
    return {"id": c.id}


@router.get("/verbindungen/{conn_id}")
def verbindung(conn_id: int, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return verbindung_out(s, get_conn(s, conn_id), ctx)


@router.post("/verbindungen/{conn_id}/abrufen")
def verbindung_abrufen(conn_id: int, request: Request, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    c = get_conn(s, conn_id)
    if c.status in ("pin_falsch", "gesperrt"):
        raise HTTPException(409, "Bitte zuerst die Zugangsdaten prüfen.")
    return {"gestartet": ctx.manager.starten(conn_id, interaktiv=True, erstverbindung=c.letzter_erfolg is None,
                                              adresse=str(request.base_url))}


@router.post("/verbindungen/{conn_id}/rueckkehr-pruefen")
def rueckkehr_pruefen(conn_id: int, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    """Welche Redirect-URLs stehen bei Enable Banking? Fragt nur dort nach, nicht bei der Bank."""
    c = get_conn(s, conn_id)
    if c.art != "enablebanking":
        raise HTTPException(422, "Das gibt es nur bei Verbindungen über Enable Banking.")
    login = ctx.vault.decrypt_str(c.login_enc)
    quelle = ctx.quelle(c.art)(login=login, pin=ctx.vault.decrypt_str(c.pin_enc), interaktion=None, bank=c.bank)
    try:
        urls = quelle.eingetragene_adressen()
    except FetchError as e:
        raise HTTPException(502, e.meldung) from e
    # Alle Banken über dieselbe Anwendung wissen es damit. Läuft gerade ein Abruf, speichert er es selbst.
    for x in s.scalars(select(Connection).where(Connection.art == "enablebanking")):
        live = ctx.manager.live(x.id)
        if x.client_data_enc and not (live and live["laeuft"]) and ctx.vault.decrypt_str(x.login_enc) == login:
            daten = json.loads(ctx.vault.decrypt(x.client_data_enc))
            x.client_data_enc = ctx.vault.encrypt(json.dumps({**daten, "redirect_urls": urls}).encode())
    s.commit()
    return {"redirect_urls": urls}


@router.post("/verbindungen/{conn_id}/eingabe")
def verbindung_eingabe(conn_id: int, body: EingabeIn, ctx=Depends(get_ctx)):
    if not ctx.manager.eingabe(conn_id, body.model_dump(exclude_none=True)):
        raise HTTPException(409, "Für diese Verbindung läuft gerade kein Abruf.")
    return {"ok": True}


@router.post("/verbindungen/{conn_id}/abbrechen")
def verbindung_abbrechen(conn_id: int, ctx=Depends(get_ctx)):
    return {"abgebrochen": ctx.manager.abbrechen(conn_id)}


@router.patch("/verbindungen/{conn_id}")
def verbindung_aendern(conn_id: int, body: VerbindungPatch, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    c = get_conn(s, conn_id)
    if body.name:
        c.name = body.name
    if body.login:
        login = _handynummer(body.login.strip()) if c.art == "trade_republic" else body.login.strip()
        c.login_enc = ctx.vault.encrypt(login)
        if not c.letzter_erfolg:
            c.client_data_enc = None  # Sitzungsdaten aus Fehlversuchen mit dem alten Login nicht weiterverwenden
    if body.pin:
        c.pin_enc = ctx.vault.encrypt(body.pin)
    if (body.login or body.pin) and c.status in ("pin_falsch", "gesperrt"):
        c.status, c.meldung = "neu", "Zugangsdaten geändert – bitte Abruf starten."
    s.commit()
    return verbindung_out(s, c, ctx)


@router.delete("/verbindungen/{conn_id}", status_code=204)
def verbindung_loeschen(conn_id: int, s: Session = Depends(get_db), ctx=Depends(get_ctx)):
    c = get_conn(s, conn_id)
    ctx.manager.abbrechen(conn_id)
    konten = list(s.scalars(select(Account).where(Account.connection_id == conn_id)))
    for a in konten:
        a.connection_id = None  # Konten und Historie bleiben erhalten
    s.delete(c)
    s.commit()
    ctx.teilen.konten_loesen(ctx.nr, [a.id for a in konten])


@router.get("/enablebanking/callback")
def enablebanking_rueckkehr(request: Request, state: str = "", code: str = "", error: str = "", error_description: str = ""):
    """Die Bank leitet hierher zurück; der Code geht an den wartenden Abruf, dann zurück in die App."""
    kasse, nr = verbindung_aus_state(state) or (0, 0)
    ctx = request.app.state.kassen.finden(kasse)  # steht im state, denn die Weiterleitung nennt keine Kasse
    # Diese Adresse ist ohne Anmeldung erreichbar: nur an Enable-Banking-Abrufe weitergeben, nie an andere
    offen = False
    if ctx:
        with ctx.session_factory() as s:
            c = s.get(Connection, nr)
            offen = c is not None and c.art == "enablebanking"
    if offen and code:
        # samt state weiterreichen: Der Abruf nimmt den Code nur an, wenn der state zu seiner Freigabe gehört
        ctx.manager.eingabe(nr, {"code": urlencode({"state": state, "code": code})})
    elif offen and error:
        ctx.manager.eingabe(nr, {"code": urlencode({"state": state, "error": error,
                                                    "error_description": error_description})})
    ziel = f"/?kasse={kasse}#/verbindung/{nr}" if ctx else "/"
    return RedirectResponse(ziel, status_code=303)


@router.post("/aktualisieren")
def aktualisieren(request: Request, ctx=Depends(get_ctx)):
    """kasse: wo die Abrufe laufen. Eine gemeinsame Kasse hat keine Verbindungen, dort sind es die eigenen dafür."""
    if ctx.zuordnung.teilung.name is None:
        return {"kasse": ctx.nr, "gestartet": ctx.manager.alle_starten(str(request.base_url))}
    privat, ids = ctx.teilen.lieferant(ctx.nr, request.state.person.id)
    return {"kasse": privat.nr if privat else None,
            "gestartet": privat.manager.alle_starten(str(request.base_url), ids) if privat else []}
