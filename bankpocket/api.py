"""Web-App: REST-API und Auslieferung der Oberfläche. Start siehe bankpocket/main.py."""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager, nullcontext
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import ENCODERS_BY_TYPE
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select, update

from .auth import COOKIE, COOKIE_OFFEN, LoginBremse, ist_offen, person_im_token, pruefe_token
from .config import Settings
from .context import AppContext
from .db import Connection, make_sessionmaker
from .fetchers.binance import BinanceSource
from .fetchers.enablebanking import EnableBankingSource
from .fetchers.fints_source import FinTSSource
from .fetchers.splitwise import SplitwiseSource
from .fetchers.trade_republic import TradeRepublicSource
from .kassen import ERSTE, Kassen, KasseUnklar
from .notify import Notifier
from .personen import Person, Zentrale, abos_der_kasse
from . import backup, ki, lernen
from .routes import analysen, budgets, kategorien, konten, system, verbindungen, vertraege
from .routes import bereiche as bereiche_routen
from .routes import ki as ki_routen
from .routes import logos as logo_routen
from .routes import personen as personen_routen
from .routes import teilen as teilen_routen
from .scheduler import Scheduler
from .sync import SyncManager
from .teilen import Teilen
from .vault import Vault

log = logging.getLogger(__name__)
BEENDEN_WARTEN = 90  # Sekunden, die ein laufender Abruf beim Beenden noch bekommt

# Die Rückkehr von der Bank kommt als Weiterleitung von einer fremden Seite – das Session-Cookie (SameSite=Strict)
# wird dabei nicht mitgeschickt. Geschützt ist sie durch den zufälligen „state“ der laufenden Freigabe.
OEFFENTLICH = {"/api/health", "/api/auth", "/api/login", "/api/logout", "/api/enablebanking/callback",
               "/api/einladung/pruefen", "/api/einladung/annehmen",  # geschützt durch den zufälligen Einladungslink
               "/api/einrichten", "/api/passwort-vergessen"}  # geschützt durch einen zufälligen Code
# Geht auch bei gesperrter Oberfläche: entsperren und vor dem Abmelden die Push-Nachrichten abbestellen
TROTZ_SPERRE = {("POST", "/api/entsperren"), ("POST", "/api/sperren"), ("DELETE", "/api/push/abo")}
OHNE_KASSE = {"/api/entsperren", "/api/sperren", "/api/aktiv"}
KASSE_KOPF = "x-kasse"  # Nummer der Kasse, für die eine Anfrage gilt
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
       "frame-ancestors 'none'")

# Zeitpunkte werden als lokale Serverzeit gespeichert; mit Zeitzonen-Offset ausliefern,
# damit der Browser sie richtig umrechnet – egal, in welcher Zeitzone der Server läuft.
ENCODERS_BY_TYPE[datetime] = lambda d: (d if d.tzinfo else d.astimezone()).isoformat()


STANDARD_QUELLEN = {"trade_republic": TradeRepublicSource, "binance": BinanceSource, "splitwise": SplitwiseSource,
                    "enablebanking": EnableBankingSource}


def fremde_seite(request: Request) -> bool:
    """Kommt die Anfrage von einer anderen Webseite? SameSite=Strict lässt Seiten auf demselben Rechner mit anderem
    Port durch (z. B. andere Dienste auf dem Heimserver) – die sollen in BankPocket nichts auslösen können."""
    herkunft = request.headers.get("sec-fetch-site")
    if herkunft:  # schicken Browser über HTTPS und localhost mit
        return herkunft not in ("same-origin", "none")
    origin = request.headers.get("origin")
    if not origin:  # kein Browser
        return False
    eigene = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
    return origin.partition("://")[2] not in eigene


def create_app(settings: Settings | None = None, today: Callable[[], date] = date.today,
               now: Callable[[], datetime] = datetime.now, source_factory=FinTSSource,
               notifier: Notifier | None = None, quellen: dict | None = None, ki_client=None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    vault = Vault.from_file(settings.key_file)
    # Die Hauptdatenbank zuerst: Passt der Schlüssel nicht, bricht der Start hier ab, bevor eine zentrale Datei mit
    # dem falschen Schlüssel entsteht
    haupt = make_sessionmaker(settings.db_url, settings.db_schluessel())
    zentrale = Zentrale(settings)
    zentrale.uebernehmen(haupt)
    teilen = Teilen(zentrale)
    if settings.auth and (code := zentrale.einrichtung_vorbereiten()):
        log.warning("BankPocket ist noch nicht eingerichtet. Einrichtungscode für den Browser: %s", code)

    def kasse_oeffnen(nr: int, eigene: Settings) -> AppContext:
        session_factory = haupt if nr == ERSTE else make_sessionmaker(eigene.db_url, eigene.db_schluessel())
        # Der Push-Schlüssel gehört zur Installation (ein Gerät kennt nur einen), die Geräte zu den Personen
        melder = notifier if notifier and nr == ERSTE else Notifier(
            session_factory, settings.data_dir, settings.push_kontakt, geraete=(zentrale.session_factory, abos_der_kasse(nr)), kasse=nr)
        ctx = AppContext(settings=eigene, session_factory=session_factory, vault=vault, notifier=melder,
                         today=today, now=now, source_factory=source_factory,
                         quellen={**STANDARD_QUELLEN, **(quellen or {})}, ki_client=ki_client, nr=nr, teilen=teilen)
        ctx.manager = SyncManager(ctx)
        with ctx.aktiv(), session_factory() as s:
            kategorien.regeln_laden(s)
            ki.laden(s)
            lernen.laden(s)
            # nach einem Neustart hängengebliebene Abrufe freigeben
            s.execute(update(Connection).where(Connection.status == "laeuft")
                      .values(status="fehler", meldung="Abruf wurde durch einen Neustart unterbrochen."))
            s.commit()
        return ctx

    kassen = Kassen(settings, kasse_oeffnen, zentrale.belegte_kassen())
    erste, teilen.kassen = kassen.erste, kassen
    teilen.auffrischen(einordnen=False)
    for ctx in kassen.alle():  # die Buchungen sind vom letzten Lauf noch danach eingeordnet
        ctx.zuordnung.eingeordnet_mit = ctx.zuordnung.teilung.beitrag_ibans

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.scheduler:
            def lauf() -> None:
                try:
                    # gemeinsame Kassen zuletzt: Ihre Umsätze kommen aus den Abrufen der anderen
                    for ctx in sorted(kassen.alle(), key=lambda c: (c.zuordnung.teilung.name is not None, c.nr)):
                        try:
                            ctx.manager.automatisch_abrufen()
                        except Exception:  # noqa: BLE001 – eine Kasse hält die anderen nicht auf
                            log.exception("Automatischer Abruf der Kasse %s fehlgeschlagen", ctx.nr)
                finally:
                    backup.taeglich(erste)  # einmal am Tag, nach dem ersten Abruf

            def verpasst(geplant) -> bool:
                """Seit der letzten geplanten Zeit hat keine Verbindung einen Abruf versucht."""
                hat_verbindungen, versuche = False, []
                for ctx in kassen.alle():
                    with ctx.session_factory() as s:
                        versuche.append(s.scalar(select(func.max(Connection.letzter_versuch))))
                        hat_verbindungen |= bool(s.scalar(select(func.count()).select_from(Connection)))
                letzter = max((v for v in versuche if v), default=None)
                return hat_verbindungen and (letzter is None or letzter < geplant.replace(tzinfo=None))

            app.state.scheduler = Scheduler(settings.abrufzeiten, settings.zeitzone, lauf, verpasst=verpasst)
            app.state.scheduler.start()
        yield
        if app.state.scheduler:
            app.state.scheduler.stop()
        # Laufende Abrufe (eine Anmeldung, auf deren Freigabe gewartet wird) nicht mitten im Schritt abreißen
        ende = time.monotonic() + BEENDEN_WARTEN  # für alle Kassen zusammen
        for ctx in kassen.alle():
            if ctx.manager.laufende():
                log.info("Beenden: warte auf laufende Abrufe %s der Kasse %s (höchstens %s s)",
                         ctx.manager.laufende(), ctx.nr, BEENDEN_WARTEN)
                await asyncio.to_thread(ctx.manager.warte_auf_ende, max(0, ende - time.monotonic()))

    app = FastAPI(title="BankPocket", lifespan=lifespan, openapi_url="/api/openapi.json",
                  docs_url=None, redoc_url=None)  # die fertigen Doku-Seiten laden Skripte von einem fremden Server
    app.state.kassen, app.state.zentrale, app.state.teilen = kassen, zentrale, teilen
    app.state.ctx = erste  # für Skripte und Tests; Anfragen nehmen routes/deps.py
    app.state.login_bremse = LoginBremse()
    app.state.scheduler = None

    def wer_fragt(request: Request) -> tuple[Person | None, list[int]]:
        """Die angemeldete Person und die Kassen, die sie sehen darf. Ohne Anmeldung (BANKPOCKET_AUTH=aus) ist es
        immer der Betreiber."""
        with zentrale.session_factory() as z:
            if settings.auth:
                token = request.cookies.get(COOKIE)
                nr = person_im_token(token)
                person = z.get(Person, nr) if nr else None
                if person is None or not pruefe_token(person.geheimnis.encode(), token):
                    return None, []
            else:
                person = zentrale.betreiber(z)
            return person, zentrale.kassen(z, person.id)

    def gesperrt(request: Request, person: Person | None) -> bool:
        """Hat die Person eine automatische Sperre und dieses Gerät zu lange nicht benutzt?"""
        if not (settings.auth and person and person.sperre_minuten):
            return False
        return not ist_offen(person.geheimnis.encode(), request.cookies.get(COOKIE_OFFEN), request.cookies[COOKIE],
                             person.sperre_minuten)

    @app.middleware("http")
    async def sicherheit(request: Request, call_next):
        # Derselbe Pfad, nach dem auch die Route gewählt wird. request.url wird aus dem Host-Header gebaut, und den
        # bestimmt der Aufrufer – ältere Starlette-Versionen ließen sich damit über den Pfad täuschen.
        pfad = request.scope["path"]
        person, erlaubt = wer_fragt(request) if pfad.startswith("/api/") else (None, [])
        if person is None and pfad.startswith("/api/") and pfad not in OEFFENTLICH:
            return JSONResponse({"detail": "Nicht angemeldet"}, status_code=401)
        request.state.gesperrt = gesperrt(request, person)
        if request.state.gesperrt and pfad not in OEFFENTLICH and (request.method, pfad) not in TROTZ_SPERRE:
            return JSONResponse({"detail": "BankPocket ist gesperrt."}, status_code=423)
        if pfad.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS") and fremde_seite(request):
            return JSONResponse({"detail": "Anfrage von einer fremden Seite abgelehnt."}, status_code=403)
        if not pfad.startswith("/api/") or pfad in OEFFENTLICH or pfad in OHNE_KASSE or pfad.startswith("/api/logo/"):
            kasse = None  # Anmeldung, Oberfläche und Logos hängen an keiner Kasse
        else:
            try:
                kasse = kassen.waehlen(request.headers.get(KASSE_KOPF), erlaubt)
            except KasseUnklar:
                return JSONResponse({"detail": "Bitte angeben, für welche Kasse die Anfrage gilt."}, status_code=400)
            if kasse is None:
                return JSONResponse({"detail": "Diese Kasse gibt es nicht."}, status_code=404)
        request.state.person, request.state.kasse = person, kasse
        with kasse.aktiv() if kasse else nullcontext():
            response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", CSP)
        if pfad.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    for modul in (personen_routen, teilen_routen, system, konten, vertraege, verbindungen, analysen, budgets, kategorien, ki_routen, bereiche_routen,
                  logo_routen):
        app.include_router(modul.router)

    dist = Path(settings.frontend_dir) if settings.frontend_dir else None
    if dist and (dist / "index.html").is_file():
        basis = dist.resolve()

        @app.get("/{pfad:path}", include_in_schema=False)
        def frontend(pfad: str):
            if pfad.startswith("api/"):
                raise HTTPException(404, "Nicht gefunden")
            datei = (basis / pfad).resolve()
            if pfad and datei.is_file() and basis in datei.parents:
                # gehashte Assets dürfen lange gecacht werden, alles andere immer frisch laden
                cache = "public, max-age=31536000, immutable" if pfad.startswith("assets/") else "no-cache"
                return FileResponse(datei, headers={"Cache-Control": cache})
            return FileResponse(basis / "index.html", headers={"Cache-Control": "no-cache"})

    return app
