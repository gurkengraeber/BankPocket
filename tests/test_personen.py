"""Mehrere Personen: Einladung, getrennte Anmeldung, eigene Kasse – mit erfundenen Beispieldaten."""
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bankpocket import datenbank, passwort
from bankpocket.api import create_app
from bankpocket.auth import hash_passwort
from bankpocket.config import DbSchluesselFehler, Settings
from bankpocket.db import Connection, PushSubscription, kv_set, make_sessionmaker
from bankpocket.personen import GeraeteAbo, Person
from conftest import passwort_setzen

PW, PW_ANNA = "ein-langes-passwort", "annas-langes-passwort"


class Uhr:
    jetzt = datetime(2026, 10, 1, 9, 0)

    def __call__(self):
        return self.jetzt


def bauen(tmp_path, uhr=None, auth=True):
    app = create_app(Settings(data_dir=tmp_path, scheduler=False, auth=auth), now=uhr or Uhr())
    if auth:
        passwort_setzen(app, PW)
    return app


def anmelden(app, name="", pw=PW):
    c = TestClient(app)
    r = c.post("/api/login", json={"name": name, "passwort": pw})
    assert r.status_code == 200, r.text
    return c


def einladen(ich, name="Anna", **mehr):
    r = ich.post("/api/personen", json={"name": name, "eigener_name": "Max", **mehr})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def zwei(tmp_path):
    """(App, angemeldeter Betreiber Max, angemeldete Anna)"""
    app = bauen(tmp_path)
    ich = anmelden(app)
    token = einladen(ich)["token"]
    anna = TestClient(app)
    assert anna.post("/api/einladung/annehmen", json={"token": token, "passwort": PW_ANNA}).status_code == 200
    return app, ich, anna


def konto(c, name):
    assert c.post("/api/accounts", json={"name": name, "quelle": "ing", "typ": "giro", "gruppe": "Tägliche Konten"}).status_code == 201


def konten(c):
    return [k["name"] for g in c.get("/api/accounts").json()["gruppen"] for k in g["konten"]]


def test_bestehende_installation_wird_uebernommen(tmp_path):
    S = make_sessionmaker(f"sqlite:///{tmp_path}/bankpocket.db")
    with S() as s:
        kv_set(s, "passwort_hash", hash_passwort(PW))
        s.add(PushSubscription(endpoint="https://push.example/1", p256dh="x", auth="y"))
        s.commit()
    app = create_app(Settings(data_dir=tmp_path, scheduler=False))
    c = anmelden(app)  # gleiches Passwort, kein Name
    assert c.get("/api/auth").json() == {"aktiv": True, "passwort_gesetzt": True, "einrichtungscode_noetig": True,
                                         "angemeldet": True, "name_noetig": False,
                                         "sperre": {"minuten": 0, "pin": False, "gesperrt": False},
                                         "kassen": [{"nr": 1, "name": "Privat", "gemeinsam": False}],
                                         "person": {"id": 1, "name": "", "betreiber": True, "bild": None,
                                                    "wiederherstellung": False}}
    assert c.get("/api/push").json()["abos"] == 1
    with sqlite3.connect(tmp_path / "bankpocket.db") as con:  # für einen Rückweg zur alten Version noch da
        assert con.execute("select count(*) from einstellungen where key='passwort_hash'").fetchone()[0] == 1
    assert (tmp_path / "zentrale.db").stat().st_mode & 0o077 == 0
    # zweiter Start übernimmt nichts noch einmal, die Sitzung gilt weiter
    neu = TestClient(create_app(Settings(data_dir=tmp_path, scheduler=False)), cookies=c.cookies)
    assert neu.get("/api/accounts").status_code == 200 and neu.get("/api/push").json()["abos"] == 1


def test_einladung_und_getrennte_kassen(zwei, tmp_path):
    app, ich, anna = zwei
    konto(ich, "Konto von Max")
    assert konten(anna) == []
    konto(anna, "Konto von Anna")
    assert (konten(ich), konten(anna)) == (["Konto von Max"], ["Konto von Anna"])
    # auch mit ausdrücklicher Angabe kommt niemand an die fremde Kasse, sie sieht aus wie eine, die es nicht gibt
    fremd, keine = (ich.get("/api/accounts", headers={"X-Kasse": n}) for n in ("2", "9"))
    assert fremd.status_code == keine.status_code == 404 and fremd.json() == keine.json()
    assert anna.get("/api/accounts", headers={"X-Kasse": "1"}).status_code == 404
    assert anna.get("/api/auth").json()["person"] == {"id": 2, "name": "Anna", "betreiber": False, "bild": None,
                                                       "wiederherstellung": True}
    # nach einem Neustart unverändert
    neu = create_app(Settings(data_dir=tmp_path, scheduler=False))
    assert konten(anmelden(neu, " anna ", PW_ANNA)) == ["Konto von Anna"]
    assert konten(anmelden(neu, "Max")) == ["Konto von Max"]


def test_anmeldung_mit_name(zwei):
    app, _, _ = zwei
    c = TestClient(app)
    assert c.get("/api/auth").json()["name_noetig"]
    for name, pw in (("", PW), ("Max", PW_ANNA), ("Anna", PW), ("Niemand", PW), ("Niemand", "")):
        r = c.post("/api/login", json={"name": name, "passwort": pw})
        assert (r.status_code, r.json()["detail"]) == (401, "Name oder Passwort falsch.")


def test_bremse_je_name(zwei):
    app, _, _ = zwei
    c = TestClient(app)
    for _ in range(5):
        c.post("/api/login", json={"name": "Anna", "passwort": "falsch"})
    assert c.post("/api/login", json={"name": " ANNA", "passwort": PW_ANNA}).status_code == 429
    anmelden(app, "Max")  # Max ist nicht betroffen
    for n in range(60):
        r = c.post("/api/login", json={"name": f"x{n}", "passwort": "falsch"})
    assert r.status_code == 429  # erfundene Namen kosten nicht endlos Rechenzeit


def test_nur_der_betreiber_verwaltet(zwei):
    _, ich, anna = zwei
    for methode, pfad in (("GET", "/api/personen"), ("POST", "/api/personen"), ("POST", "/api/personen/1/einladung"),
                          ("DELETE", "/api/personen/1"), ("POST", "/api/sicherung")):
        assert anna.request(methode, pfad, json={"name": "Eva"}).status_code == 403, pfad
    assert anna.get("/api/einstellungen").json()["sicherung"] is None
    assert ich.get("/api/einstellungen").json()["sicherung"] is not None
    assert ich.delete("/api/personen/1").status_code == 422  # sich selbst nicht
    assert ich.post("/api/personen/1/einladung").status_code == 422


def test_logos_schaltet_der_betreiber_fuer_alle(zwei, monkeypatch):
    app, ich, anna = zwei
    gefragt = []
    monkeypatch.setattr("bankpocket.routes.logos.logos.logo_datei",
                        lambda ordner, domain, holen: gefragt.append(holen))
    assert ich.get("/api/einstellungen").json()["logos"] is True
    assert anna.get("/api/einstellungen").json()["logos"] is None
    assert anna.put("/api/einstellungen/logos", json={"an": False}).status_code == 403
    assert anna.put("/api/einstellungen/kurse", json={"an": False}).status_code == 403
    anna.get("/api/logo/netflix.com")
    assert ich.put("/api/einstellungen/logos", json={"an": False}).json() == {"logos": False}
    assert ich.get("/api/einstellungen").json()["logos"] is False
    anna.get("/api/logo/netflix.com")
    ich.put("/api/einstellungen/logos", json={"an": True})
    anna.get("/api/logo/netflix.com")
    assert gefragt == [True, False, True]


def test_einladung_gilt_einmal_und_24_stunden(tmp_path):
    uhr = Uhr()
    app = bauen(tmp_path, uhr)
    ich = anmelden(app)
    assert ich.post("/api/personen", json={"name": "Anna"}).status_code == 422  # erst der eigene Name
    neu = einladen(ich)
    c = TestClient(app)
    assert not c.get("/api/auth").json()["name_noetig"]  # solange nur einer ein Passwort hat
    pruefen = lambda t: c.post("/api/einladung/pruefen", json={"token": t}).json()  # noqa: E731
    annehmen = lambda t, pw=PW_ANNA: c.post("/api/einladung/annehmen", json={"token": t, "passwort": pw}).status_code  # noqa: E731
    assert pruefen(neu["token"]) == {"gueltig": True, "name": "Anna", "neu": True} and not pruefen("x" * 43)["gueltig"]
    with app.state.zentrale.session_factory() as z:
        assert neu["token"] not in (z.get(Person, neu["id"]).einladung_hash or "")
    assert annehmen(neu["token"], "zu kurz") == 422 and not (tmp_path / "kassen").exists()
    uhr.jetzt += timedelta(hours=25)
    assert annehmen(neu["token"]) == 422 and not pruefen(neu["token"])["gueltig"]
    zweiter = ich.post(f"/api/personen/{neu['id']}/einladung").json()["token"]
    assert annehmen(neu["token"]) == 422  # der alte Link bleibt tot
    assert annehmen(zweiter) == 200 and annehmen(zweiter) == 422
    assert ich.post("/api/personen", json={"name": "ANNA"}).status_code == 422  # Namen sind eindeutig


def test_vergessenes_passwort_behaelt_die_kasse(zwei):
    app, ich, anna = zwei
    konto(anna, "Konto von Anna")
    token = ich.post("/api/personen/2/einladung").json()["token"]
    assert anna.get("/api/accounts").status_code == 200  # bis der Link benutzt wird, gilt das alte
    c = TestClient(app)
    assert c.post("/api/einladung/annehmen", json={"token": token, "passwort": "ein-ganz-neues-passwort"}).status_code == 200
    assert konten(c) == ["Konto von Anna"]
    assert anna.get("/api/accounts").status_code == 401 and ich.get("/api/accounts").status_code == 200


def test_passwort_aendern_meldet_nur_die_eigenen_anderen_geraete_ab(zwei):
    app, ich, anna = zwei
    zweites = anmelden(app, "Anna", PW_ANNA)
    assert anna.put("/api/passwort", json={"alt": "falsch", "neu": "noch-ein-passwort"}).status_code == 422
    assert anna.put("/api/passwort", json={"alt": PW_ANNA, "neu": "kurz"}).status_code == 422
    assert anna.put("/api/passwort", json={"alt": PW_ANNA, "neu": "noch-ein-passwort"}).status_code == 200
    assert [c.get("/api/accounts").status_code for c in (anna, zweites, ich)] == [200, 401, 200]


def test_fremder_oder_veraenderter_cookie(zwei):
    app, ich, _ = zwei
    echt = ich.cookies["bp_session"]
    nr, rest = echt.split(".", 1)
    assert nr == "1"
    for token in (f"2.{rest}", rest, "", "1", f"1.{rest}ä", f"x.{rest}", f"99.{rest}", "1..."):
        c = TestClient(app)
        assert c.get("/api/accounts", headers={"Cookie": f"bp_session={token}".encode()}).status_code == 401, token


def test_push_gehoert_der_zuletzt_angemeldeten_person(zwei):
    app, ich, anna = zwei
    gesendet = []
    for ctx in app.state.kassen.alle():
        ctx.notifier._sender = lambda abo, p, nr=ctx.nr: gesendet.append((nr, abo.endpoint))
        ctx.notifier.asynchron = False
    abo = lambda n: {"endpoint": f"https://push.example/{n}", "keys": {"p256dh": "a", "auth": "b"}}  # noqa: E731
    ich.post("/api/push/abo", json=abo("max"))
    ich.post("/api/push/abo", json=abo("tablet"))
    anna.post("/api/push/abo", json=abo("tablet"))  # dasselbe Gerät, jetzt meldet sich Anna darauf an
    assert (ich.get("/api/push").json()["abos"], anna.get("/api/push").json()["abos"]) == (1, 1)
    for ctx in app.state.kassen.alle():
        ctx.notifier.push({"titel": "x"})
    assert gesendet == [(1, "https://push.example/max"), (2, "https://push.example/tablet")]
    ich.request("DELETE", "/api/push/abo", json={"endpoint": "https://push.example/tablet"})  # nicht mehr seins
    assert anna.post("/api/push/test").json() == {"gesendet": 1} and gesendet[-1] == (2, "https://push.example/tablet")


def test_passwortwechsel_meldet_die_eigenen_push_geraete_ab(zwei):
    _, ich, anna = zwei
    abo = lambda n: {"endpoint": f"https://push.example/{n}", "keys": {"p256dh": "a", "auth": "b"}}  # noqa: E731
    ich.post("/api/push/abo", json=abo("max"))
    for n in ("altes-handy", "dieses"):
        anna.post("/api/push/abo", json=abo(n))
    assert anna.put("/api/passwort", json={"alt": "falsch", "neu": "noch-ein-passwort"}).status_code == 422
    assert anna.get("/api/push").json()["abos"] == 2
    assert anna.put("/api/passwort", json={"alt": PW_ANNA, "neu": "noch-ein-passwort"}).status_code == 200
    assert (ich.get("/api/push").json()["abos"], anna.get("/api/push").json()["abos"]) == (1, 0)
    anna.post("/api/push/abo", json=abo("dieses"))  # die Oberfläche meldet das eigene Gerät gleich wieder an
    assert anna.get("/api/push").json()["abos"] == 1


def test_person_entfernen(zwei, tmp_path):
    app, ich, anna = zwei
    konto(anna, "Konto von Anna")
    anna.post("/api/push/abo", json={"endpoint": "https://push.example/a", "keys": {"p256dh": "a", "auth": "b"}})
    with app.state.kassen.finden(2).session_factory() as s:
        s.add(Connection(art="fints", bank="x", name="x", blz="", server_url="", login_enc="", pin_enc="", status="laeuft"))
        s.commit()
    assert ich.delete("/api/personen/2").status_code == 204
    assert anna.get("/api/accounts").status_code == 401
    assert TestClient(app).post("/api/login", json={"name": "Anna", "passwort": PW_ANNA}).status_code == 401
    assert [c.nr for c in app.state.kassen.alle()] == [1]  # keine Abrufe mehr
    assert datenbank.abrufe_laufen(app.state.ctx.settings) == 0  # sonst wartete das Update-Skript für immer
    with app.state.zentrale.session_factory() as z:
        assert not list(z.scalars(select(GeraeteAbo)))
    # die Daten sind nicht gelöscht, und eine neue Person bekommt nie den alten Ordner
    assert (tmp_path / "kassen" / "2.entfernt" / "bankpocket.db").exists()
    token = einladen(ich, "Anna")["token"]
    c = TestClient(app)
    assert c.post("/api/einladung/annehmen", json={"token": token, "passwort": PW_ANNA}).status_code == 200
    assert konten(c) == [] and (tmp_path / "kassen" / "3").is_dir()


def test_ohne_anmeldung_keine_weiteren_personen(tmp_path):
    c = TestClient(bauen(tmp_path, auth=False))
    assert c.get("/api/auth").json()["angemeldet"] and c.get("/api/accounts").status_code == 200
    assert not c.get("/api/personen").json()["moeglich"]
    assert c.post("/api/personen", json={"name": "Anna", "eigener_name": "Max"}).status_code == 409


def test_passwort_auf_dem_server_setzen(tmp_path, monkeypatch):
    monkeypatch.setenv("BANKPOCKET_DATA_DIR", str(tmp_path))
    eingaben = iter([PW, PW])
    monkeypatch.setattr(passwort, "getpass", lambda _: next(eingaben))
    monkeypatch.setattr("sys.argv", ["passwort"])
    passwort.main()  # vor dem allerersten Start
    anmelden(create_app(Settings(data_dir=tmp_path, scheduler=False)))
    monkeypatch.setattr("sys.argv", ["passwort", "Niemand"])
    with pytest.raises(SystemExit):
        passwort.main()


def test_falscher_schluessel_legt_keine_zentrale_an(tmp_path):
    pytest.importorskip("sqlcipher3.dbapi2")
    make_sessionmaker(f"sqlite:///{tmp_path}/bankpocket.db", "a" * 64)
    with pytest.raises(DbSchluesselFehler):
        create_app(Settings(data_dir=tmp_path, scheduler=False, db_key="b" * 64))
    assert not Path(tmp_path / "zentrale.db").exists()
    create_app(Settings(data_dir=tmp_path, scheduler=False, db_key="a" * 64))
