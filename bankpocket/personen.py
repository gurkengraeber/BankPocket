"""Personen, ihre Anmeldung und welche Kassen sie sehen – in einer eigenen kleinen Datenbank (data/zentrale.db).

Die Bestände selbst liegen je Kasse in einer eigenen Datei (siehe kassen.py). Wer die Installation betreibt, legt
weitere Personen an und schickt ihnen einen Einladungslink. Das Passwort wählt jede Person selbst.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, Text, delete, select, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, object_session, sessionmaker

from .auth import hash_passwort, pruefe_passwort
from .config import Settings
from .db import PushSubscription, kv_get, make_sessionmaker

EINLADUNG_STUNDEN = 24
MIN_PASSWORT = 10
MAX_PIN_FEHLER = 5  # danach hilft nur noch das Passwort: Eine kurze PIN wäre sonst bald erraten
DATEI = "zentrale.db"
CODE_DATEI = "einrichtungscode.txt"
# ohne 0/O, 1/I/L – die Codes werden auch von Hand abgeschrieben
CODE_ZEICHEN = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
MAX_BILD = 300_000  # Bytes; die Oberfläche verkleinert vorher auf 320 × 320 Pixel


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
    wiederherstellung_hash: Mapped[str | None] = mapped_column(String(64))  # SHA-256, nie der Code selbst
    bild_stand: Mapped[str | None] = mapped_column(String(16))  # wechselt mit jedem Bild; leer: keins
    # Automatische Sperre. Dürfen leer sein, damit auch der vorige Stand noch Personen anlegen kann
    sperre_minuten: Mapped[int | None] = mapped_column(Integer)  # leer oder 0: nie
    pin_hash: Mapped[str | None] = mapped_column(Text)
    pin_fehler: Mapped[int | None] = mapped_column(Integer)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    @property
    def pin_gilt(self) -> bool:
        return bool(self.pin_hash) and (self.pin_fehler or 0) < MAX_PIN_FEHLER


class PersonenBild(ZentraleBase):
    """Eigene Tabelle, damit nicht jede Anfrage das Bild mitliest."""
    __tablename__ = "personen_bilder"
    person_id: Mapped[int] = mapped_column(ForeignKey("personen.id", ondelete="CASCADE"), primary_key=True)
    jpeg: Mapped[bytes] = mapped_column(LargeBinary)


class LogoBild(ZentraleBase):
    """Selbst hochgeladenes Logo. Hier statt in der Kasse, weil der Browser Bilder ohne Angabe der Kasse lädt."""
    __tablename__ = "logo_bilder"
    kennung: Mapped[str] = mapped_column(String(32), primary_key=True)  # zufällig, nicht zu erraten
    daten: Mapped[bytes] = mapped_column(LargeBinary)


class Mitgliedschaft(ZentraleBase):
    """Diese Person sieht diese Kasse."""
    __tablename__ = "mitgliedschaften"
    person_id: Mapped[int] = mapped_column(ForeignKey("personen.id", ondelete="CASCADE"), primary_key=True)
    kasse: Mapped[int] = mapped_column(Integer, primary_key=True)


class GemeinsameKasse(ZentraleBase):
    """Kasse mit mehreren Mitgliedern. Kassen ohne Eintrag hier sind privat."""
    __tablename__ = "gemeinsame_kassen"
    nr: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(40))
    besitzer_id: Mapped[int] = mapped_column(Integer)  # verwaltet Name und Mitglieder
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class KontoZiel(ZentraleBase):
    """Ein Konto aus dem privaten Bankzugang, dessen Umsätze in eine gemeinsame Kasse gehen (siehe teilen.py)."""
    __tablename__ = "konto_ziele"
    __table_args__ = (UniqueConstraint("quelle_kasse", "quelle_konto"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    quelle_kasse: Mapped[int] = mapped_column(Integer)
    quelle_konto: Mapped[int] = mapped_column(Integer)
    ziel_kasse: Mapped[int] = mapped_column(Integer)
    ziel_konto: Mapped[int] = mapped_column(Integer)
    person_id: Mapped[int] = mapped_column(Integer)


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


def _neuer_code(gruppen: int) -> str:
    """Zufälliger Code in Vierergruppen, je Zeichen knapp 5 Bit."""
    return "-".join("".join(secrets.choice(CODE_ZEICHEN) for _ in range(4)) for _ in range(gruppen))


def _code_hash(code: str) -> str:
    """Groß/klein, Leerzeichen und Striche sind beim Eintippen egal. Einfaches SHA-256 genügt, weil der Code zufällig
    und lang genug ist (anders als ein Passwort)."""
    return hashlib.sha256("".join(z for z in code.upper() if z.isalnum()).encode()).hexdigest()


def neue_wiederherstellung(p: Person) -> str:
    """Neuer Wiederherstellungscode, der bisherige gilt nicht mehr. Nur hier gibt es ihn im Klartext."""
    code = _neuer_code(5)
    p.wiederherstellung_hash = _code_hash(code)
    return code


def einrichtungscode(ordner: Path) -> str:
    """Code für die Ersteinrichtung im Browser. Er steht nur auf dem Server: Wer im selben Netz zufällig zuerst die
    Seite öffnet, kann BankPocket damit nicht übernehmen. Bleibt über Neustarts gleich."""
    datei = ordner / CODE_DATEI
    if datei.exists() and (code := datei.read_text().strip()):
        return code
    code = _neuer_code(3)
    with os.fdopen(os.open(datei, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(code + "\n")
    return code


def passwort_pruefen(passwort: str) -> str:
    if len(passwort) < MIN_PASSWORT:
        raise PersonenFehler(f"Das Passwort braucht mindestens {MIN_PASSWORT} Zeichen.")
    return passwort


def passwort_setzen(p: Person, passwort: str) -> None:
    p.passwort_hash = hash_passwort(passwort_pruefen(passwort))
    p.geheimnis = secrets.token_hex(32)  # meldet alle bisherigen Sitzungen dieser Person ab
    if (z := object_session(p)) and p.id is not None:  # und ihre Push-Geräte, sonst bekäme ein abgemeldetes weiter Nachrichten
        z.execute(delete(GeraeteAbo).where(GeraeteAbo.person_id == p.id))


def abos_der_kasse(nr: int):
    """Die Geräte aller Personen, die diese Kasse sehen."""
    return select(GeraeteAbo).join(Mitgliedschaft, Mitgliedschaft.person_id == GeraeteAbo.person_id).where(
        Mitgliedschaft.kasse == nr)


class Zentrale:
    def __init__(self, settings: Settings):
        self.session_factory: sessionmaker = make_sessionmaker(
            f"sqlite:///{settings.data_dir / DATEI}", settings.db_schluessel(), basis=ZentraleBase)
        self._ordner = settings.data_dir
        self.code_noetig = settings.einrichtungscode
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

    @staticmethod
    def bild(z: Session, person_id: int) -> bytes | None:
        b = z.get(PersonenBild, person_id)
        return b.jpeg if b else None

    def belegte_kassen(self) -> set[int]:
        with self.session_factory() as z:
            return set(z.scalars(select(Mitgliedschaft.kasse)))

    # ---------- Ersteinrichtung, Profil, Passwort vergessen ----------
    def einrichtung_vorbereiten(self) -> str | None:
        """Beim Start: der Einrichtungscode, solange der Betreiber noch kein Passwort hat und er nicht abgeschaltet ist."""
        with self.session_factory() as z:
            offen = not self.betreiber(z).passwort_hash
        if offen and self.code_noetig:
            return einrichtungscode(self._ordner)
        (self._ordner / CODE_DATEI).unlink(missing_ok=True)
        return None

    def einrichten(self, code: str, name: str, passwort: str) -> tuple[int, str]:
        """Das erste Passwort im Browser festlegen → (id, Wiederherstellungscode)."""
        with self._lock, self.session_factory() as z:
            p = self.betreiber(z)
            if p.passwort_hash:
                raise PersonenFehler("BankPocket ist schon eingerichtet. Bitte lade die Seite neu und melde dich an.")
            if self.code_noetig and not hmac.compare_digest(_code_hash(code), _code_hash(einrichtungscode(self._ordner))):
                raise PersonenFehler("Der Einrichtungscode stimmt nicht.")
            p.name = self._name_frei(z, name, ausser=p.id)
            passwort_setzen(p, passwort)
            wiederherstellung = neue_wiederherstellung(p)
            z.commit()
            (self._ordner / CODE_DATEI).unlink(missing_ok=True)
            return p.id, wiederherstellung

    def wiederherstellen(self, code: str, passwort: str) -> tuple[int, str]:
        """Neues Passwort mit dem Wiederherstellungscode → (id, nächster Code). Der Code gilt nur einmal."""
        with self._lock, self.session_factory() as z:
            p = z.scalar(select(Person).where(Person.wiederherstellung_hash == _code_hash(code),
                                              Person.passwort_hash.is_not(None)))
            if p is None:
                raise PersonenFehler("Dieser Wiederherstellungscode gilt nicht.")
            passwort_setzen(p, passwort)
            neuer = neue_wiederherstellung(p)
            z.commit()
            return p.id, neuer

    def umbenennen(self, person_id: int, name: str) -> str:
        with self._lock, self.session_factory() as z:
            p = z.get(Person, person_id)
            p.name = self._name_frei(z, name, ausser=p.id)
            z.commit()
            return p.name

    def pin_pruefen(self, person_id: int, pin: str) -> bool:
        with self._lock, self.session_factory() as z:
            p = z.get(Person, person_id)
            if not p.pin_gilt:
                raise PersonenFehler("Bitte gib dein Passwort ein.")
            p.pin_fehler = (p.pin_fehler or 0) + 1  # vor dem Prüfen gespeichert, ein Neustart setzt es nicht zurück
            z.commit()
            if not pruefe_passwort(pin, p.pin_hash):
                return False
            p.pin_fehler = 0
            z.commit()
            return True

    def bild_setzen(self, person_id: int, jpeg: bytes | None) -> str | None:
        """Profilbild ersetzen oder (None) löschen. Gibt den neuen Stand zurück."""
        if jpeg is not None and (len(jpeg) > MAX_BILD or not jpeg.startswith(b"\xff\xd8\xff")):
            raise PersonenFehler("Dieses Bild geht nicht. Es muss ein JPEG mit höchstens 300 KB sein.")
        with self._lock, self.session_factory() as z:
            z.execute(delete(PersonenBild).where(PersonenBild.person_id == person_id))
            if jpeg is not None:
                z.add(PersonenBild(person_id=person_id, jpeg=jpeg))
            p = z.get(Person, person_id)
            p.bild_stand = secrets.token_hex(4) if jpeg is not None else None
            z.commit()
            return p.bild_stand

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

    def annehmen(self, token: str, passwort: str, jetzt: datetime, neue_kasse: Callable[[], int],
                 name: str | None = None) -> tuple[int, str]:
        """Einladung einlösen: Passwort setzen und beim ersten Mal eine eigene, leere Kasse anlegen
        → (id, Wiederherstellungscode). name: falls die Person anders heißen will als in der Einladung."""
        with self._lock, self.session_factory() as z:
            p = self.eingeladen(z, token, jetzt)
            if p is None:
                raise PersonenFehler("Dieser Link gilt nicht mehr. Lass dir einen neuen schicken.")
            if name is not None:
                p.name = self._name_frei(z, name, ausser=p.id)
            passwort_setzen(p, passwort)
            wiederherstellung = neue_wiederherstellung(p)
            p.einladung_hash = p.einladung_bis = None
            if not self.kassen(z, p.id):
                z.add(Mitgliedschaft(person_id=p.id, kasse=neue_kasse()))
            z.commit()
            return p.id, wiederherstellung

    def entfernen(self, person_id: int) -> list[int]:
        """Anmeldung und Geräte der Person löschen. Gibt die Kassen zurück, die danach niemand mehr sieht."""
        with self._lock, self.session_factory() as z:
            p = z.get(Person, person_id)
            if p is None or p.betreiber:
                raise PersonenFehler("Diese Person lässt sich nicht entfernen.")
            meine = self.kassen(z, p.id)
            for tabelle in (Mitgliedschaft, GeraeteAbo, PersonenBild):
                z.execute(delete(tabelle).where(tabelle.person_id == p.id))
            z.delete(p)
            z.flush()
            belegt = set(z.scalars(select(Mitgliedschaft.kasse)))
            z.commit()
            return [nr for nr in meine if nr not in belegt]
