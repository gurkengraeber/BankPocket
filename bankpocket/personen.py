"""Personen, ihre Anmeldung und welche Kassen sie sehen – in einer eigenen kleinen Datenbank (data/zentrale.db).

Die Bestände selbst liegen je Kasse in einer eigenen Datei (siehe kassen.py). Wer die Installation betreibt, legt
weitere Personen an und schickt ihnen einen Einladungslink. Das Passwort wählt jede Person selbst.
"""
from __future__ import annotations

import hashlib
import secrets
import threading
from datetime import datetime, timedelta
from typing import Callable

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, delete, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .auth import hash_passwort
from .config import Settings
from .db import PushSubscription, kv_get, make_sessionmaker

EINLADUNG_STUNDEN = 24
MIN_PASSWORT = 10
DATEI = "zentrale.db"


class ZentraleBase(DeclarativeBase):
    pass


class Person(ZentraleBase):
    __tablename__ = "personen"
    id: Mapped[int] = mapped_column(primary_key=True)
    # leer, solange es nur eine Person gibt: Dann fragt auch die Anmeldung nicht danach
    name: Mapped[str] = mapped_column(String(60), default="")
    betreiber: Mapped[bool] = mapped_column(Boolean, default=False)  # legt Personen an und sichert
    passwort_hash: Mapped[str | None] = mapped_column(Text)
    geheimnis: Mapped[str] = mapped_column(String(64))  # signiert die Sitzungen; ein neues meldet alle Geräte ab
    einladung_hash: Mapped[str | None] = mapped_column(String(64), unique=True)  # SHA-256, nie der Link selbst
    einladung_bis: Mapped[datetime | None] = mapped_column(DateTime)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Mitgliedschaft(ZentraleBase):
    """Diese Person sieht diese Kasse."""
    __tablename__ = "mitgliedschaften"
    person_id: Mapped[int] = mapped_column(ForeignKey("personen.id", ondelete="CASCADE"), primary_key=True)
    kasse: Mapped[int] = mapped_column(Integer, primary_key=True)


class GeraeteAbo(ZentraleBase):
    """Push-Abo eines Browsers. Er gehört der Person, die ihn zuletzt angemeldet hat."""
    __tablename__ = "geraete_abos"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("personen.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class PersonenFehler(Exception):
    """Verständliche Meldung für die Oberfläche."""


def _einladung_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def passwort_pruefen(passwort: str) -> str:
    if len(passwort) < MIN_PASSWORT:
        raise PersonenFehler(f"Das Passwort braucht mindestens {MIN_PASSWORT} Zeichen.")
    return passwort


def passwort_setzen(p: Person, passwort: str) -> None:
    p.passwort_hash = hash_passwort(passwort_pruefen(passwort))
    p.geheimnis = secrets.token_hex(32)  # meldet alle bisherigen Sitzungen dieser Person ab


def abos_der_kasse(nr: int):
    """Die Geräte aller Personen, die diese Kasse sehen."""
    return select(GeraeteAbo).join(Mitgliedschaft, Mitgliedschaft.person_id == GeraeteAbo.person_id).where(
        Mitgliedschaft.kasse == nr)


class Zentrale:
    def __init__(self, settings: Settings):
        self.session_factory: sessionmaker = make_sessionmaker(
            f"sqlite:///{settings.data_dir / DATEI}", settings.db_schluessel(), basis=ZentraleBase)
        self._lock = threading.Lock()  # Namen und Einladungen prüfen und ändern in einem Zug

    def uebernehmen(self, erste_kasse: sessionmaker) -> None:
        """Beim ersten Start: Wer die Installation bisher allein genutzt hat, wird ihr Betreiber, mit demselben
        Passwort und denselben Push-Geräten. Die Kasse bleibt unverändert, auch eine ältere Version liefe weiter."""
        with self._lock, self.session_factory() as z:
            if z.scalar(select(Person.id).limit(1)):
                return
            with erste_kasse() as s:
                p = Person(betreiber=True, passwort_hash=kv_get(s, "passwort_hash"), geheimnis=secrets.token_hex(32))
                z.add(p)
                z.flush()
                z.add(Mitgliedschaft(person_id=p.id, kasse=1))
                for a in s.scalars(select(PushSubscription)):
                    z.add(GeraeteAbo(person_id=p.id, endpoint=a.endpoint, p256dh=a.p256dh, auth=a.auth))
            z.commit()

    # ---------- Nachsehen ----------
    @staticmethod
    def betreiber(z: Session) -> Person:
        return z.scalars(select(Person).where(Person.betreiber.is_(True)).order_by(Person.id)).first()

    @staticmethod
    def mit_passwort(z: Session) -> list[Person]:
        return list(z.scalars(select(Person).where(Person.passwort_hash.is_not(None)).order_by(Person.id)))

    @staticmethod
    def nach_name(z: Session, name: str) -> Person | None:
        gesucht = name.strip().casefold()
        return next((p for p in z.scalars(select(Person)) if gesucht and p.name.casefold() == gesucht), None)

    @staticmethod
    def kassen(z: Session, person_id: int) -> list[int]:
        return list(z.scalars(select(Mitgliedschaft.kasse).where(Mitgliedschaft.person_id == person_id)
                              .order_by(Mitgliedschaft.kasse)))

    def belegte_kassen(self) -> set[int]:
        with self.session_factory() as z:
            return set(z.scalars(select(Mitgliedschaft.kasse)))

    # ---------- Einladen ----------
    def _name_frei(self, z: Session, name: str, ausser: int | None = None) -> str:
        name = " ".join(name.split())
        if not name:
            raise PersonenFehler("Bitte einen Namen angeben.")
        vorhanden = self.nach_name(z, name)
        if vorhanden and vorhanden.id != ausser:
            raise PersonenFehler(f"„{name}“ gibt es schon.")
        return name

    @staticmethod
    def _einladen(p: Person, jetzt: datetime) -> str:
        token = secrets.token_urlsafe(32)
        p.einladung_hash, p.einladung_bis = _einladung_hash(token), jetzt + timedelta(hours=EINLADUNG_STUNDEN)
        return token

    def anlegen(self, name: str, eigener_name: str | None, jetzt: datetime) -> tuple[int, str]:
        """Neue Person einladen → (id, Einladung). eigener_name: Sobald es zwei gibt, braucht auch der Betreiber
        einen Namen zum Anmelden."""
        with self._lock, self.session_factory() as z:
            ich = self.betreiber(z)
            if not ich.passwort_hash:
                raise PersonenFehler("Lege zuerst für dich selbst ein Passwort fest.")
            if not ich.name:
                if not (eigener_name or "").strip():
                    raise PersonenFehler("Bitte auch deinen eigenen Namen angeben, damit ihr euch getrennt anmelden könnt.")
                ich.name = self._name_frei(z, eigener_name, ausser=ich.id)
                z.flush()
            p = Person(name=self._name_frei(z, name), geheimnis=secrets.token_hex(32))
            token = self._einladen(p, jetzt)
            z.add(p)
            z.commit()
            return p.id, token

    def neu_einladen(self, person_id: int, jetzt: datetime) -> str:
        """Neuer Link, auch bei vergessenem Passwort: Das alte gilt, bis der Link benutzt wurde."""
        with self._lock, self.session_factory() as z:
            p = z.get(Person, person_id)
            if p is None or p.betreiber:
                raise PersonenFehler("Diese Person lässt sich nicht einladen.")
            token = self._einladen(p, jetzt)
            z.commit()
            return token

    @staticmethod
    def eingeladen(z: Session, token: str, jetzt: datetime) -> Person | None:
        p = z.scalar(select(Person).where(Person.einladung_hash == _einladung_hash(token)))
        return p if p and p.einladung_bis and p.einladung_bis > jetzt else None

    def annehmen(self, token: str, passwort: str, jetzt: datetime, neue_kasse: Callable[[], int]) -> int:
        """Einladung einlösen: Passwort setzen und beim ersten Mal eine eigene, leere Kasse anlegen."""
        with self._lock, self.session_factory() as z:
            p = self.eingeladen(z, token, jetzt)
            if p is None:
                raise PersonenFehler("Dieser Link gilt nicht mehr. Lass dir einen neuen schicken.")
            passwort_setzen(p, passwort)
            p.einladung_hash = p.einladung_bis = None
            if not self.kassen(z, p.id):
                z.add(Mitgliedschaft(person_id=p.id, kasse=neue_kasse()))
            z.commit()
            return p.id

    def entfernen(self, person_id: int) -> list[int]:
        """Anmeldung und Geräte der Person löschen. Gibt die Kassen zurück, die danach niemand mehr sieht."""
        with self._lock, self.session_factory() as z:
            p = z.get(Person, person_id)
            if p is None or p.betreiber:
                raise PersonenFehler("Diese Person lässt sich nicht entfernen.")
            meine = self.kassen(z, p.id)
            for tabelle in (Mitgliedschaft, GeraeteAbo):
                z.execute(delete(tabelle).where(tabelle.person_id == p.id))
            z.delete(p)
            z.flush()
            belegt = set(z.scalars(select(Mitgliedschaft.kasse)))
            z.commit()
            return [nr for nr in meine if nr not in belegt]
