"""Zwei Kassen in einer Installation sehen nichts voneinander – mit erfundenen Beispieldaten."""
import tarfile
import threading
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bankpocket import datenbank, ki
from bankpocket.api import create_app
from bankpocket.config import DbSchluesselFehler, Settings
from bankpocket.contracts import categorize, regeln_setzen, zuordnung
from bankpocket.db import Account, Connection, KiKategorieRow, TransactionRow, ist_klartext, make_sessionmaker
from bankpocket.fetchers.base import FetchedAccount, FetchResult
from bankpocket.fetchers.enablebanking import rueckkehr_state, verbindung_aus_state
from bankpocket.models import Transaction
from bankpocket.personen import Mitgliedschaft
from conftest import passwort_setzen

HEUTE = date(2026, 10, 1)
EINS, ZWEI = {"X-Kasse": "1"}, {"X-Kasse": "2"}


def bauen(tmp_path, zweite=True, **kw):
    felder = {"auth": False, "scheduler": False, **{k: kw.pop(k) for k in list(kw) if k in Settings.__dataclass_fields__}}
    app = create_app(Settings(data_dir=tmp_path, **felder), today=lambda: HEUTE, **kw)
    if zweite:
        nr = app.state.kassen.anlegen().nr
        with app.state.zentrale.session_factory() as z:  # eine Person, die beide Kassen sieht
            z.add(Mitgliedschaft(person_id=1, kasse=nr))
            z.commit()
    return app


@pytest.fixture
def app(tmp_path):
    return bauen(tmp_path)


def konto(c, kopf, name):
    r = c.post("/api/accounts", headers=kopf, json={"name": name, "quelle": "ing", "typ": "giro", "gruppe": "Tägliche Konten"})
    assert r.status_code == 201
    return r.json()["id"]


def verbindung(ctx, art="probe"):
    with ctx.session_factory() as s:
        v = Connection(art=art, bank="probe", name="Probebank", blz="", server_url="",
                       login_enc=ctx.vault.encrypt("x"), pin_enc=ctx.vault.encrypt("y"))
        s.add(v)
        s.commit()
        return v.id


def test_konten_und_regeln_bleiben_getrennt(app):
    c = TestClient(app)
    # beide Konten haben dieselbe Nummer – getrennt sind sie allein durch die Kasse
    assert konto(c, EINS, "Privat") == konto(c, ZWEI, "Haushalt") == 1
    csv = ("Buchung;Valuta;Auftraggeber/Empfänger;Buchungstext;Verwendungszweck;Saldo;Währung;Betrag;Währung\n"
           "02.09.2026;02.09.2026;Beispielladen Nord;Kartenzahlung;Einkauf;;EUR;-2,50;EUR").encode()
    for kopf in (EINS, ZWEI):
        assert c.post("/api/accounts/1/import", headers=kopf, files={"file": ("e.csv", csv)}).json()["importiert"] == 1
    c.post("/api/regeln", headers=EINS, json={"stichwort": "Beispielladen", "kategorie": "Freizeit"})

    kategorie = lambda kopf: c.get("/api/buchungen", headers=kopf).json()["buchungen"][0]["kategorie"]  # noqa: E731
    assert (kategorie(EINS), kategorie(ZWEI)) == ("Freizeit", "Sonstiges")
    c.post("/api/regeln", headers=ZWEI, json={"stichwort": "Beispielladen", "kategorie": "Geschenke"})
    assert (kategorie(EINS), kategorie(ZWEI)) == ("Freizeit", "Geschenke")
    namen = lambda kopf: [k["name"] for g in c.get("/api/accounts", headers=kopf).json()["gruppen"] for k in g["konten"]]  # noqa: E731
    assert (namen(EINS), namen(ZWEI)) == (["Privat"], ["Haushalt"])


def test_ki_ergebnisse_bleiben_getrennt_und_ueberstehen_den_neustart(tmp_path):
    erste, zweite = bauen(tmp_path).state.kassen.alle()
    with zweite.aktiv(), zweite.session_factory() as s:
        s.add(KiKategorieRow(typ="ausgabe", schluessel="beispielladen", kategorie="Freizeit"))
        s.commit()
        ki.laden(s)
        assert categorize("Beispielladen") == "Freizeit"
    with erste.aktiv():
        assert categorize("Beispielladen") == "Sonstiges"
    erste, zweite = bauen(tmp_path, zweite=False).state.kassen.alle()  # findet die zweite Kasse wieder
    with zweite.aktiv():
        assert categorize("Beispielladen") == "Freizeit"
        with erste.aktiv(), erste.session_factory() as s:
            ki.vergessen(s)
        assert categorize("Beispielladen") == "Freizeit"


def test_ohne_kasse_gelten_nur_eingebaute_regeln():
    assert not zuordnung().regeln and not zuordnung().ki
    with pytest.raises(RuntimeError):  # sonst gälten die Regeln für alle Kassen
        regeln_setzen([("beispiel", "Freizeit", "ausgabe")])


def test_anfrage_muss_die_kasse_nennen_sobald_es_mehrere_gibt(app, tmp_path):
    c = TestClient(app)
    assert c.get("/api/accounts").status_code == 400
    for falsch in ("3", "0", "-1", "zwei", "", "²", "9" * 30):
        assert c.get("/api/accounts", headers={"X-Kasse": falsch.encode()}).status_code == 404, falsch
    assert c.get("/api/health").status_code == c.get("/api/auth").status_code == 200
    # Logos lädt der Browser als Bild, ohne eigene Kopfzeilen
    logos = tmp_path / "logos"
    logos.mkdir(exist_ok=True)
    (logos / "netflix.com.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 200)
    assert c.get("/api/logo/netflix.com").status_code == 200
    # mit nur einer Kasse bleibt alles wie bisher
    allein = TestClient(bauen(tmp_path / "allein", zweite=False))
    assert allein.get("/api/accounts").status_code == 200
    assert not (tmp_path / "allein" / "kassen").exists()


def test_andere_kasse_braucht_dieselbe_anmeldung(tmp_path):
    app = bauen(tmp_path, auth=True)
    passwort_setzen(app, "ein-langes-passwort")
    c = TestClient(app)
    assert c.get("/api/accounts", headers=ZWEI).status_code == 401
    assert c.post("/api/login", json={"passwort": "ein-langes-passwort"}).status_code == 200
    assert c.get("/api/accounts", headers=ZWEI).status_code == 200


def quelle_mit_treffpunkt(treffpunkt):
    class Quelle:
        def __init__(self, *, kasse, **_andere):
            self.kasse = kasse

        def abrufen(self):
            treffpunkt.wait(10)  # beide Abrufe laufen wirklich gleichzeitig
            return FetchResult(konten=[FetchedAccount(
                kontonummer="1", iban=None, name=f"Konto {self.kasse}", typ="giro", saldo=None,
                transaktionen=[Transaction(buchungsdatum=HEUTE, betrag=-5, gegenpartei="Beispielladen", verwendungszweck="",
                                           extern_id=f"k{self.kasse}")])])
    return Quelle


def test_gleichzeitige_abrufe_landen_in_der_eigenen_kasse(tmp_path):
    app = bauen(tmp_path, quellen={"probe": quelle_mit_treffpunkt(threading.Barrier(2))})
    kassen = app.state.kassen.alle()
    gesehen = {}
    for ctx in kassen:
        assert verbindung(ctx) == 1
        with ctx.aktiv():
            regeln_setzen([("beispielladen", f"Kategorie {ctx.nr}", "ausgabe")])
        # im Thread des Abrufs nachsehen, welche Regeln dort gelten
        source = ctx.manager._source
        ctx.manager._source = lambda *a, nr=ctx.nr, f=source: (gesehen.update({nr: categorize("Beispielladen")}), f(*a))[1]
    for ctx in kassen:
        assert ctx.manager.starten(1)
    for ctx in kassen:
        assert ctx.manager.warte_auf_ende(20)
        with ctx.session_factory() as s:
            assert s.get(Connection, 1).status == "ok", s.get(Connection, 1).meldung
            assert [a.name for a in s.scalars(select(Account))] == [f"Konto {ctx.nr}"]
            assert len(list(s.scalars(select(TransactionRow)))) == 1
    assert gesehen == {1: "Kategorie 1", 2: "Kategorie 2"}


def test_zeitplan_ruft_alle_kassen_ab_und_sichert_einmal(tmp_path, monkeypatch):
    import bankpocket.api as api
    laeufe = {}

    class Zeitplan:
        def __init__(self, zeiten, zeitzone, job, verpasst):
            laeufe.update(job=job, verpasst=verpasst)

        def start(self): ...
        def stop(self): ...

    monkeypatch.setattr(api, "Scheduler", Zeitplan)
    app = bauen(tmp_path, scheduler=True)
    erste, zweite = app.state.kassen.alle()
    abgerufen = []

    def kaputt():
        abgerufen.append(1)
        raise RuntimeError("Probe")

    erste.manager.automatisch_abrufen = kaputt
    zweite.manager.automatisch_abrufen = lambda: abgerufen.append(2)
    with TestClient(app):
        laeufe["job"]()
        assert abgerufen == [1, 2]  # der Fehler der ersten hält die zweite nicht auf
        assert len(list((tmp_path / "backups").iterdir())) == 1
        geplant = datetime(2026, 10, 1, 6, 45)
        assert not laeufe["verpasst"](geplant)  # keine Verbindungen
        verbindung(zweite)
        assert laeufe["verpasst"](geplant)
        with zweite.session_factory() as s:
            s.get(Connection, 1).letzter_versuch = datetime(2026, 10, 1, 7, 0)
            s.commit()
        assert not laeufe["verpasst"](geplant)


def test_rueckkehr_von_der_bank_findet_die_kasse(app, monkeypatch):
    assert verbindung_aus_state(rueckkehr_state(7)) == (1, 7)
    assert verbindung_aus_state(rueckkehr_state(7, 2)) == (2, 7)
    assert verbindung_aus_state("bp7-fremd") is None
    gesehen = []
    for ctx in app.state.kassen.alle():
        verbindung(ctx, art="enablebanking")
        monkeypatch.setattr(ctx.manager, "eingabe", lambda nr, daten, k=ctx.nr: gesehen.append((k, nr)))
    c = TestClient(app, follow_redirects=False)
    for kasse in (2, 1, 9):
        assert c.get("/api/enablebanking/callback", params={"state": rueckkehr_state(1, kasse), "code": "X"}).status_code == 303
    assert gesehen == [(2, 1), (1, 1)]


def test_sicherung_enthaelt_alle_kassen(app, tmp_path):
    c = TestClient(app)
    konto(c, EINS, "Privat")
    konto(c, ZWEI, "Haushalt")
    # der Stand gilt für die ganze Installation, egal aus welcher Kasse man fragt
    assert c.post("/api/sicherung", headers=ZWEI).json()["zuletzt"]
    assert c.get("/api/einstellungen", headers=ZWEI).json()["sicherung"]["zuletzt"]
    [archiv] = (tmp_path / "backups").iterdir()
    ziel = tmp_path / "zurueck"
    with tarfile.open(archiv) as tar:
        assert {"bankpocket.db", "zentrale.db", "kassen/2/bankpocket.db", "secret.key"} <= set(tar.getnames())
        tar.extractall(ziel, filter="data")
    zurueck = TestClient(bauen(ziel, zweite=False))
    namen = [zurueck.get("/api/accounts", headers=k).json()["gruppen"][0]["konten"][0]["name"] for k in (EINS, ZWEI)]
    assert namen == ["Privat", "Haushalt"]


def test_werkzeuge_kennen_alle_kassen(app, tmp_path):
    settings = app.state.ctx.settings
    zweite = app.state.kassen.finden(2)
    verbindung(zweite)
    assert datenbank.abrufe_laufen(settings) == 0
    with zweite.session_factory() as s:
        s.get(Connection, 1).status = "laeuft"
        s.commit()
    assert datenbank.abrufe_laufen(settings) == 1  # sonst startete das Update mitten im Abruf neu
    assert any("Probebank" in z or "probe" in z for z in datenbank.verbindungen(settings))


def test_verschluesseln_stellt_alle_kassen_um(tmp_path):
    pytest.importorskip("sqlcipher3.dbapi2")
    app = bauen(tmp_path / "data")
    konto(TestClient(app), ZWEI, "Haushalt")
    for db in (*app.state.kassen.alle(), app.state.zentrale):
        db.session_factory.kw["bind"].dispose()
    settings = Settings(data_dir=tmp_path / "data", auth=False, scheduler=False, db_key_file=tmp_path / "db.key")
    assert len(datenbank.verschluesseln(settings, trotzdem=True)["klartext"]) == 3  # zwei Kassen und die zentrale
    pfad = tmp_path / "data" / "kassen" / "2" / "bankpocket.db"
    assert not ist_klartext(pfad) and datenbank.pruefen(settings)["zeilen"] >= 1
    with make_sessionmaker(f"sqlite:///{pfad}", settings.db_schluessel())() as s:
        assert s.get(Account, 1).name == "Haushalt"
    assert len(datenbank.klartext_reste(settings)) == 3
    neu = create_app(settings)
    assert not ist_klartext(neu.state.kassen.anlegen().settings.data_dir / "bankpocket.db")  # neue gleich verschlüsselt


def test_werkzeug_ohne_datenbank(tmp_path):
    with pytest.raises(DbSchluesselFehler):  # das Update-Skript wartet dann lieber
        datenbank.abrufe_laufen(Settings(data_dir=tmp_path))
