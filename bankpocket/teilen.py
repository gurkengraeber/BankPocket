"""Gemeinsame Kassen: anlegen, Mitglieder, Konten aus dem eigenen Bankzugang zuordnen.

Der Bankzugang bleibt immer in der privaten Kasse der Person, die ihn angelegt hat. Ordnet sie ein Konto einer
gemeinsamen Kasse zu, liefert ihr Abruf dessen Umsätze und Kontostand dorthin (KontoZiel). Das private Konto bleibt
ausgeblendet bestehen: So erkennt der Abruf es wieder, und es lässt sich zurückholen. Seine bisherigen Buchungen können
mit umziehen (umzug.py).
"""
from __future__ import annotations

import logging
import threading

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from . import ki, lernen, umzug
from .context import AppContext
from .contracts import Teilung
from .db import GRUPPEN, Account, Balance, Holding, TransactionRow
from .personen import GemeinsameKasse, KontoZiel, Mitgliedschaft, Person, PersonenFehler, Zentrale
from .service import markiere_interne_umbuchungen, sync_contracts

log = logging.getLogger(__name__)
MAX_KASSEN = 20  # je Person angelegt – jede ist eine eigene Datei auf dem Server


def _name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise PersonenFehler("Bitte einen Namen für die Kasse angeben.")
    return name[:40]


def _verlauf_loeschen(s: Session, acc: Account, heute) -> None:
    """Buchungen und Stände des Kontos löschen, das Konto selbst bleibt. Überweisungen dorthin sind danach keine
    Umbuchungen mehr."""
    eigene = select(TransactionRow.id).where(TransactionRow.account_id == acc.id)
    zurueck = {"intern": False, "intern_fix": False, "gegenbuchung_id": None}
    s.execute(update(TransactionRow).where(TransactionRow.account_id != acc.id, TransactionRow.gegenbuchung_id.in_(eigene))
              .values(**zurueck), execution_options={"synchronize_session": False})
    if acc.iban:
        s.execute(update(TransactionRow).where(
            TransactionRow.iban_gegenpartei == acc.iban, TransactionRow.gegenbuchung_id.is_(None),
            TransactionRow.intern_fix.is_(False)).values(intern=False, intern_name=False),
            execution_options={"synchronize_session": False})
    for tabelle in (TransactionRow, Balance, Holding):
        s.execute(delete(tabelle).where(tabelle.account_id == acc.id))
    s.flush()
    s.expire_all()
    sync_contracts(s, heute)


class Teilen:
    def __init__(self, zentrale: Zentrale):
        self.zentrale = zentrale
        self.kassen = None  # Kassen, gesetzt sobald sie geöffnet sind
        self._lock = threading.RLock()  # Änderungen an Kassen, Mitgliedern und Zuordnungen nacheinander

    # ---------- Nachsehen ----------
    @staticmethod
    def private_nr(z: Session, person_id: int) -> int | None:
        return z.scalar(select(func.min(Mitgliedschaft.kasse)).where(
            Mitgliedschaft.person_id == person_id, Mitgliedschaft.kasse.not_in(select(GemeinsameKasse.nr))))

    def kassen_von(self, person_id: int) -> list[dict]:
        """Für den Umschalter: die eigene Kasse zuerst, dann die gemeinsamen."""
        with self.zentrale.session_factory() as z:
            namen = {k.nr: k.name for k in z.scalars(select(GemeinsameKasse))}
            return sorted(({"nr": nr, "name": namen.get(nr, "Privat"), "gemeinsam": nr in namen}
                           for nr in self.zentrale.kassen(z, person_id)), key=lambda k: (k["gemeinsam"], k["nr"]))

    def teilen_sich_eine(self, a: int, b: int) -> bool:
        with self.zentrale.session_factory() as z:
            return bool(set(self.zentrale.kassen(z, a)) & set(self.zentrale.kassen(z, b)))

    def details(self, person_id: int) -> list[dict]:
        """Die gemeinsamen Kassen einer Person mit Mitgliedern."""
        with self.zentrale.session_factory() as z:
            personen = {p.id: p for p in z.scalars(select(Person))}
            out = []
            for k in z.scalars(select(GemeinsameKasse).where(GemeinsameKasse.nr.in_(self.zentrale.kassen(z, person_id)))
                               .order_by(GemeinsameKasse.nr)):
                ids = z.scalars(select(Mitgliedschaft.person_id).where(Mitgliedschaft.kasse == k.nr)
                                .order_by(Mitgliedschaft.person_id))
                out.append({"nr": k.nr, "name": k.name, "verwalten": k.besitzer_id == person_id, "mitglieder": [
                    {"id": i, "name": personen[i].name, "bild": personen[i].bild_stand, "verwaltet": i == k.besitzer_id}
                    for i in ids]})
            return out

    def _privat(self, z: Session, person_id: int) -> AppContext:
        ctx = self.kassen.finden(self.private_nr(z, person_id) or 0)
        if ctx is None:
            raise PersonenFehler("Zu dir gibt es keine eigene Kasse.")
        return ctx

    def _kasse(self, z: Session, nr: int, person_id: int, verwalten: bool = False) -> GemeinsameKasse:
        k = z.get(GemeinsameKasse, nr)
        if k is None or z.get(Mitgliedschaft, (person_id, nr)) is None:
            raise PersonenFehler("Diese Kasse gibt es nicht.")
        if verwalten and k.besitzer_id != person_id:
            raise PersonenFehler("Das kann nur, wer die Kasse verwaltet.")
        return k

    def lieferant(self, nr: int, person_id: int) -> tuple[AppContext | None, list[int]]:
        """Private Kasse der Person und die Verbindungen darin, die Konten in die Kasse nr liefern."""
        with self.zentrale.session_factory() as z:
            ids = list(z.scalars(select(KontoZiel.quelle_konto).where(KontoZiel.ziel_kasse == nr,
                                                                      KontoZiel.person_id == person_id)))
            if not ids:
                return None, []
            ctx = self._privat(z, person_id)
        with ctx.session_factory() as s:
            return ctx, sorted({c for c in s.scalars(select(Account.connection_id).where(Account.id.in_(ids))) if c})

    # ---------- Kassen und Mitglieder ----------
    @staticmethod
    def _aktive_person(z: Session, person_id: int) -> Person:
        p = z.get(Person, person_id)
        if p is None or not p.passwort_hash:
            raise PersonenFehler("Diese Person gibt es nicht oder sie hat ihre Einladung noch nicht angenommen.")
        return p

    def anlegen(self, person_id: int, name: str, mitglieder: list[int]) -> int:
        name = _name(name)
        with self._lock, self.zentrale.session_factory() as z:
            if z.scalar(select(func.count()).select_from(GemeinsameKasse).where(
                    GemeinsameKasse.besitzer_id == person_id)) >= MAX_KASSEN:
                raise PersonenFehler(f"Mehr als {MAX_KASSEN} gemeinsame Kassen gehen nicht.")
            for i in set(mitglieder) - {person_id}:
                self._aktive_person(z, i)
            nr = self.kassen.anlegen().nr
            z.add(GemeinsameKasse(nr=nr, name=name, besitzer_id=person_id))
            z.add_all(Mitgliedschaft(person_id=i, kasse=nr) for i in {person_id, *mitglieder})
            z.commit()
            self.auffrischen()
            return nr

    def umbenennen(self, nr: int, person_id: int, name: str) -> None:
        with self._lock, self.zentrale.session_factory() as z:
            self._kasse(z, nr, person_id, verwalten=True).name = _name(name)
            z.commit()
            self.auffrischen()

    def aufnehmen(self, nr: int, person_id: int, neu: int) -> None:
        with self._lock, self.zentrale.session_factory() as z:
            self._kasse(z, nr, person_id, verwalten=True)
            self._aktive_person(z, neu)
            if z.get(Mitgliedschaft, (neu, nr)) is None:
                z.add(Mitgliedschaft(person_id=neu, kasse=nr))
                z.commit()
                self.auffrischen()

    def herausnehmen(self, nr: int, person_id: int, wen: int) -> None:
        """Mitglied entfernen oder selbst gehen. Von ihm gelieferte Konten bleiben mit ihrer Historie in der Kasse."""
        with self._lock, self.zentrale.session_factory() as z:
            self._kasse(z, nr, person_id, verwalten=wen != person_id)
            if z.get(Mitgliedschaft, (wen, nr)) is None:
                raise PersonenFehler("Diese Person ist kein Mitglied.")
            self._austragen(z, nr, wen, entfernt=wen != person_id)
            self.auffrischen()

    def _austragen(self, z: Session, nr: int, wen: int, entfernt: bool = False) -> None:
        ziele = list(z.scalars(select(KontoZiel).where(KontoZiel.ziel_kasse == nr, KontoZiel.person_id == wen)))
        try:
            self._zurueckgeben(ziele)
        except Exception:
            if not entfernt:
                raise
            # Der Zugriff muss trotzdem enden, die Buchungen liegen weiter in der Kasse
            log.exception("Buchungen aus Kasse %s ließen sich nicht zurückgeben", nr)
        zurueck = self._loesen(z, ziele)
        z.execute(delete(Mitgliedschaft).where(Mitgliedschaft.person_id == wen, Mitgliedschaft.kasse == nr))
        k = z.get(GemeinsameKasse, nr)
        naechster = z.scalar(select(func.min(Mitgliedschaft.person_id)).where(Mitgliedschaft.kasse == nr))
        if naechster is None:
            z.delete(k)
        elif k.besitzer_id == wen:
            k.besitzer_id = naechster
        z.commit()
        self._einblenden(zurueck)
        if naechster is None:
            self.kassen.stilllegen(nr)

    def aufloesen(self, nr: int, person_id: int) -> None:
        """Kasse für alle schließen. Die Daten bleiben auf dem Server liegen (kassen.stilllegen)."""
        with self._lock, self.zentrale.session_factory() as z:
            k = self._kasse(z, nr, person_id, verwalten=True)
            ziele = list(z.scalars(select(KontoZiel).where(KontoZiel.ziel_kasse == nr)))
            self._zurueckgeben(ziele)
            zurueck = self._loesen(z, ziele)
            z.execute(delete(Mitgliedschaft).where(Mitgliedschaft.kasse == nr))
            z.delete(k)
            z.commit()
            self._einblenden(zurueck)
            self.kassen.stilllegen(nr)
            self.auffrischen()

    def person_austragen(self, person_id: int) -> None:
        """Bevor eine Person entfernt wird: aus allen gemeinsamen Kassen nehmen."""
        with self._lock, self.zentrale.session_factory() as z:
            for nr in z.scalars(select(GemeinsameKasse.nr)).all():
                if z.get(Mitgliedschaft, (person_id, nr)):
                    self._austragen(z, nr, person_id)
            self.auffrischen()

    # ---------- Konten zuordnen ----------
    def auswahl(self, person_id: int) -> list[dict]:
        """Eigene Konten mit Bankzugang, die noch keiner gemeinsamen Kasse zugeordnet sind."""
        with self.zentrale.session_factory() as z:
            ctx = self._privat(z, person_id)
            vergeben = set(z.scalars(select(KontoZiel.quelle_konto).where(KontoZiel.quelle_kasse == ctx.nr)))
        with ctx.session_factory() as s:
            anzahl = dict(s.execute(select(TransactionRow.account_id, func.count()).group_by(TransactionRow.account_id)).all())
            return [{"id": a.id, "name": a.name, "quelle": a.quelle, "iban_ende": a.iban[-4:] if a.iban else None,
                     "buchungen": anzahl.get(a.id, 0)}
                    for a in s.scalars(select(Account).where(Account.connection_id.is_not(None)).order_by(Account.position, Account.id))
                    if a.id not in vergeben]

    def zuordnen(self, nr: int, person_id: int, konto_id: int, verlauf: str) -> tuple[AppContext, int]:
        """Eigenes Konto künftig in die gemeinsame Kasse liefern → (private Kasse, Verbindung zum Abrufen).
        verlauf: was mit den bisherigen Buchungen geschieht: mitnehmen, behalten oder loeschen."""
        with self._lock, self.zentrale.session_factory() as z:
            self._kasse(z, nr, person_id)
            privat, ziel = self._privat(z, person_id), self.kassen.finden(nr)
            with privat.session_factory() as s:
                acc = s.get(Account, konto_id)
                if acc is None or acc.connection_id is None:
                    raise PersonenFehler("Das geht nur mit einem Konto aus deinem Bankzugang.")
                if z.scalar(select(KontoZiel.id).where(KontoZiel.quelle_kasse == privat.nr, KontoZiel.quelle_konto == acc.id)):
                    raise PersonenFehler("Dieses Konto ist schon einer gemeinsamen Kasse zugeordnet.")
                conn_id = acc.connection_id
                stand = s.scalar(select(Balance).where(Balance.account_id == acc.id).order_by(Balance.datum.desc()).limit(1))
            with ziel.manager.schreiben, ziel.session_factory() as s:
                # dasselbe Konto kann schon da sein: aus dem Zugang eines anderen Mitglieds oder von früher
                gleich = ([Account.iban == acc.iban] if acc.iban else
                          [Account.kontonummer == acc.kontonummer, Account.unterkonto.is_(acc.unterkonto)
                           if acc.unterkonto is None else Account.unterkonto == acc.unterkonto, Account.quelle == acc.quelle])
                da = s.scalar(select(Account).where(*gleich).order_by(Account.id).limit(1)) if acc.iban or acc.kontonummer else None
                if da is None:
                    da = Account(quelle=acc.quelle, name=acc.name, typ=acc.typ, waehrung=acc.waehrung, iban=acc.iban,
                                 gruppe=acc.gruppe if acc.gruppe in GRUPPEN else GRUPPEN[0],
                                 kontonummer=acc.kontonummer, unterkonto=acc.unterkonto,
                                 zuletzt_aktualisiert=acc.zuletzt_aktualisiert)
                    s.add(da)
                    s.flush()
                    if stand:
                        s.add(Balance(account_id=da.id, datum=stand.datum, saldo=stand.saldo))
                s.commit()
                ziel_konto = da.id
            z.add(KontoZiel(quelle_kasse=privat.nr, quelle_konto=konto_id, ziel_kasse=nr, ziel_konto=ziel_konto,
                            person_id=person_id))
            z.commit()
            self.auffrischen(einordnen=False)
            with privat.aktiv(), privat.manager.schreiben, privat.session_factory() as s:
                acc = s.get(Account, konto_id)
                acc.aktiv = False
                if verlauf == "loeschen":
                    _verlauf_loeschen(s, acc, privat.today())
                s.commit()
            if verlauf == "mitnehmen":
                self._umziehen(privat, konto_id, ziel, ziel_konto)
            self._einordnen(self.kassen.alle())
            return privat, conn_id

    # ---------- Bisherige Buchungen ----------
    def verlauf(self, nr: int, person_id: int, ziel_konto: int) -> int:
        """Wie viele Buchungen eines zugeordneten Kontos noch in der eigenen Kasse liegen."""
        with self.zentrale.session_factory() as z:
            m = self._eigene_zuordnung(z, nr, person_id, ziel_konto)
            privat = self.kassen.finden(m.quelle_kasse)
        with privat.session_factory() as s:
            return umzug.anzahl(s, m.quelle_konto)

    def verlauf_mitnehmen(self, nr: int, person_id: int, ziel_konto: int) -> int:
        """Bisherige Buchungen eines schon zugeordneten Kontos nachholen → Anzahl."""
        with self._lock, self.zentrale.session_factory() as z:
            m = self._eigene_zuordnung(z, nr, person_id, ziel_konto)
            return self._umziehen(self.kassen.finden(m.quelle_kasse), m.quelle_konto, self.kassen.finden(nr), ziel_konto)

    @staticmethod
    def _eigene_zuordnung(z: Session, nr: int, person_id: int, ziel_konto: int) -> KontoZiel:
        m = z.scalar(select(KontoZiel).where(KontoZiel.ziel_kasse == nr, KontoZiel.ziel_konto == ziel_konto,
                                             KontoZiel.person_id == person_id))
        if m is None:
            raise PersonenFehler("Dieses Konto kommt nicht aus deinem Bankzugang.")
        return m

    @staticmethod
    def _kopieren(von: AppContext, konto: int, nach: AppContext, ziel_konto: int, regeln: bool) -> int:
        """Buchungen in die andere Kasse kopieren, speichern und nachzählen. Beide Sperren hält nur, wer auch
        self._lock hat, darum können sich zwei Umzüge nicht gegenseitig blockieren."""
        with nach.aktiv(), nach.manager.schreiben:
            try:
                with von.session_factory() as q, nach.session_factory() as s:
                    quelle, ziel = q.get(Account, konto), s.get(Account, ziel_konto)
                    if quelle is None or ziel is None:
                        return 0
                    kennungen = umzug.kopieren(q, quelle, s, ziel, nach.today(), regeln)
                    s.commit()
            except Exception:
                from .routes.kategorien import regeln_laden
                with nach.session_factory() as s:  # nichts gespeichert: auch im Speicher gelten wieder die alten Regeln
                    regeln_laden(s)
                    ki.laden(s)
                    lernen.laden(s)
                raise
            with nach.session_factory() as s:
                if not umzug.vollstaendig(s, ziel_konto, kennungen):
                    raise RuntimeError("Umzug der Buchungen unvollständig, an der alten Stelle wird nichts gelöscht.")
        return len(kennungen)

    def _umziehen(self, privat: AppContext, konto: int, ziel: AppContext, ziel_konto: int) -> int:
        with privat.manager.schreiben:  # kein Abruf darf zwischen Kopieren und Löschen etwas dazulegen
            anzahl = self._kopieren(privat, konto, ziel, ziel_konto, regeln=True)
            with privat.aktiv(), privat.session_factory() as s:
                umzug.vertraege_entfernen(s, konto)
                _verlauf_loeschen(s, s.get(Account, konto), privat.today())
                markiere_interne_umbuchungen(s)  # Überweisungen auf das Konto sind jetzt Beiträge
                s.flush()
                sync_contracts(s, privat.today())
                s.commit()
        return anzahl

    def _zurueckgeben(self, ziele: list[KontoZiel]) -> None:
        """Läuft ein Konto wieder privat, bekommt die eigene Kasse eine Kopie aller Buchungen. Sonst wären die
        mitgenommenen für die Person verloren, wenn die gemeinsame Kasse aufgelöst wird."""
        for m in ziele:
            von, nach = self.kassen.finden(m.ziel_kasse), self.kassen.finden(m.quelle_kasse)
            if von and nach:
                with von.manager.schreiben:
                    self._kopieren(von, m.ziel_konto, nach, m.quelle_konto, regeln=False)

    def zurueckholen(self, nr: int, person_id: int, ziel_konto: int) -> None:
        """Konto läuft wieder privat, mit einer Kopie aller Buchungen. In der gemeinsamen Kasse bleibt es stehen."""
        with self._lock, self.zentrale.session_factory() as z:
            m = self._eigene_zuordnung(z, nr, person_id, ziel_konto)
            self._zurueckgeben([m])
            zurueck = self._loesen(z, [m])
            z.commit()
            self._einblenden(zurueck)
            self.auffrischen()

    def konten_loesen(self, quelle_kasse: int, konten: list[int]) -> None:
        """Der Bankzugang ist weg: Die gemeinsame Kasse behält die Konten, bekommt aber nichts Neues mehr."""
        with self._lock, self.zentrale.session_factory() as z:
            if z.execute(delete(KontoZiel).where(KontoZiel.quelle_kasse == quelle_kasse,
                                                 KontoZiel.quelle_konto.in_(konten))).rowcount:
                z.commit()
                self.auffrischen()

    @staticmethod
    def _loesen(z: Session, ziele) -> list[tuple[int, int]]:
        ziele = list(ziele)
        for m in ziele:
            z.delete(m)
        return [(m.quelle_kasse, m.quelle_konto) for m in ziele]

    def _einblenden(self, konten: list[tuple[int, int]]) -> None:
        for kasse, konto in konten:
            if ctx := self.kassen.finden(kasse):
                with ctx.manager.schreiben, ctx.session_factory() as s:
                    if acc := s.get(Account, konto):
                        acc.aktiv = True
                        s.commit()

    # ---------- Was die Kassen voneinander wissen ----------
    def auffrischen(self, einordnen: bool = True) -> None:
        """Jeder Kasse mitgeben, welche Konten sie liefert oder bekommt und welche IBANs zu Kassen gehören, mit denen
        sie ein Mitglied teilt. Überweisungen dorthin sind Beiträge, keine Umbuchungen."""
        with self._lock:
            alle = self.kassen.alle()
            with self.zentrale.session_factory() as z:
                namen = {k.nr: k.name for k in z.scalars(select(GemeinsameKasse))}
                personen = dict(z.execute(select(Person.id, Person.name)).all())
                mitglieder: dict[int, set[int]] = {}
                for m in z.scalars(select(Mitgliedschaft)):
                    mitglieder.setdefault(m.kasse, set()).add(m.person_id)
                ziele = list(z.scalars(select(KontoZiel).order_by(KontoZiel.id)))
            abgegeben: dict[int, dict[int, int]] = {}
            geliefert: dict[int, dict[int, KontoZiel]] = {}
            for m in ziele:
                abgegeben.setdefault(m.quelle_kasse, {})[m.quelle_konto] = m.ziel_kasse
                geliefert.setdefault(m.ziel_kasse, {}).setdefault(m.ziel_konto, m)  # der zuerst zugeordnete liefert
            ibans: dict[int, set[str]] = {}
            if namen:  # ohne gemeinsame Kasse gibt es keine Beiträge
                for ctx in alle:
                    with ctx.session_factory() as s:
                        ibans[ctx.nr] = {i for nr, i in s.execute(select(Account.id, Account.iban))
                                         if i and nr not in abgegeben.get(ctx.nr, {})}
            for ctx in alle:
                fremd: set[str] = set()
                for andere in alle:
                    if (andere.nr != ctx.nr and (ctx.nr in namen or andere.nr in namen)
                            and mitglieder.get(ctx.nr, set()) & mitglieder.get(andere.nr, set())):
                        fremd |= ibans.get(andere.nr, set())
                ctx.zuordnung.teilung = Teilung(
                    name=namen.get(ctx.nr), beitrag_ibans=frozenset(fremd - ibans.get(ctx.nr, set())),
                    abgegeben={k: namen.get(nr, "") for k, nr in abgegeben.get(ctx.nr, {}).items()},
                    geliefert={k: (m.person_id, personen.get(m.person_id, "")) for k, m in geliefert.get(ctx.nr, {}).items()})
        if einordnen:
            self._einordnen(alle)

    @staticmethod
    def _einordnen(alle: list[AppContext]) -> None:
        """Vorhandene Buchungen nachziehen, wo sich die IBANs der anderen Kassen geändert haben."""
        for ctx in alle:
            ibans = ctx.zuordnung.teilung.beitrag_ibans
            if ibans == ctx.zuordnung.eingeordnet_mit:
                continue
            with ctx.aktiv(), ctx.manager.schreiben, ctx.session_factory() as s:
                markiere_interne_umbuchungen(s)
                s.flush()
                sync_contracts(s, ctx.today())
                s.commit()
            ctx.zuordnung.eingeordnet_mit = ibans

    # ---------- Beim Abruf ----------
    def ziele(self, quelle_kasse: int) -> dict[int, tuple[AppContext, int, bool]]:
        """Privates Konto → (gemeinsame Kasse, Konto dort, liefert). Haben mehrere Mitglieder dasselbe Konto in ihrem
        Zugang, liefert nur der zuerst zugeordnete – sonst kämen Buchungen je nach Schreibweise doppelt."""
        with self.zentrale.session_factory() as z:
            erste = dict(z.execute(select(func.min(KontoZiel.id), KontoZiel.ziel_konto)
                                   .group_by(KontoZiel.ziel_kasse, KontoZiel.ziel_konto)).all())
            return {m.quelle_konto: (ctx, m.ziel_konto, m.id in erste)
                    for m in z.scalars(select(KontoZiel).where(KontoZiel.quelle_kasse == quelle_kasse))
                    if (ctx := self.kassen.finden(m.ziel_kasse))}
