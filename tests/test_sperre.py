"""Automatische Sperre: nach Zeit ohne Nutzung gibt der Server nichts mehr heraus, bis PIN oder Passwort stimmen."""
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from bankpocket import auth
from bankpocket.api import create_app
from bankpocket.config import Settings
from conftest import passwort_setzen

PW = "ein-langes-passwort"


@pytest.fixture
def uhr(monkeypatch):
    class Uhr:
        jetzt = time.time()

        def weiter(self, minuten):
            self.jetzt += minuten * 60

    u = Uhr()
    monkeypatch.setattr(auth, "time", type("Zeit", (), {"time": staticmethod(lambda: u.jetzt)}))
    return u


def bauen(tmp_path, **mehr):
    return create_app(Settings(data_dir=tmp_path, scheduler=False, **mehr))


def anmelden(app):
    c = TestClient(app)
    assert c.post("/api/login", json={"passwort": PW}).status_code == 200
    return c


@pytest.fixture
def app(tmp_path, uhr):
    app = bauen(tmp_path)
    passwort_setzen(app, PW)
    return app


@pytest.fixture
def ich(app):
    c = anmelden(app)
    assert c.put("/api/sperre", json={"minuten": 5}).json() == {"minuten": 5}
    return c


def pin_festlegen(c, pin="4711"):
    return c.put("/api/pin", json={"pin": pin, "passwort": PW})


def offen(c):
    status = c.get("/api/accounts").status_code
    assert status in (200, 423)
    assert c.get("/api/auth").json()["sperre"]["gesperrt"] is (status == 423)
    return status == 200


def test_ohne_einstellung_keine_sperre(app, uhr):
    c = anmelden(app)
    uhr.weiter(60 * 24 * 30)
    assert offen(c)


def test_sperrt_nur_ohne_nutzung(ich, uhr):
    for _ in range(4):
        uhr.weiter(4)
        assert offen(ich)
        assert ich.post("/api/aktiv").status_code == 200
    uhr.weiter(4)
    assert offen(ich)  # Anfragen allein zählen nicht als Nutzung
    uhr.weiter(2)
    assert not offen(ich)
    assert ich.post("/api/aktiv").status_code == 423  # hebt die Sperre nicht auf
    for methode, pfad in (("PUT", "/api/sperre"), ("PUT", "/api/pin"), ("PUT", "/api/passwort"), ("GET", "/api/push")):
        assert ich.request(methode, pfad, json={}).status_code == 423
    a = ich.get("/api/auth").json()
    assert a["angemeldet"] and a["person"] is None and a["kassen"] == []


def test_entsperren_mit_passwort(ich, uhr):
    uhr.weiter(10)
    assert ich.post("/api/entsperren", json={"passwort": "falsch"}).status_code == 422
    assert ich.post("/api/entsperren", json={}).status_code == 422
    assert ich.post("/api/entsperren", json={"pin": "4711"}).status_code == 422  # keine festgelegt
    assert not offen(ich)
    assert ich.post("/api/entsperren", json={"passwort": PW}).status_code == 200
    assert offen(ich)


def test_pin(ich, uhr):
    assert ich.put("/api/pin", json={"pin": "4711", "passwort": "falsch"}).status_code == 422
    for schlecht in ("123", "123456789", "12a4", "١٢٣٤", "1234\n", ""):
        assert pin_festlegen(ich, schlecht).status_code == 422, schlecht
    assert pin_festlegen(ich).json() == {"pin": True}
    uhr.weiter(10)
    assert ich.get("/api/auth").json()["sperre"] == {"minuten": 5, "pin": True, "gesperrt": True}
    assert ich.post("/api/entsperren", json={"pin": "0000"}).json()["detail"] == "Die PIN stimmt nicht."
    assert ich.post("/api/entsperren", json={"pin": "4711"}).status_code == 200
    assert offen(ich)
    assert pin_festlegen(ich, None).json() == {"pin": False}


def test_nach_fuenf_falschen_pins_nur_das_passwort(ich, uhr, tmp_path):
    pin_festlegen(ich)
    uhr.weiter(10)
    for _ in range(5):
        ich.post("/api/entsperren", json={"pin": "0000"})
    neu = TestClient(bauen(tmp_path), cookies=ich.cookies)  # ein Neustart hilft nicht
    for c in (ich, neu):
        assert c.post("/api/entsperren", json={"pin": "4711"}).status_code == 422
        assert c.get("/api/auth").json()["sperre"]["pin"] is False
    assert ich.post("/api/entsperren", json={"passwort": PW}).status_code == 200
    ich.post("/api/sperren")
    assert ich.post("/api/entsperren", json={"pin": "4711"}).status_code == 200  # gilt wieder


def test_jetzt_sperren_und_neu_anmelden(ich, app):
    zweites = anmelden(app)
    ich.post("/api/sperren")
    assert not offen(ich) and offen(zweites)
    # der Nachweis eines anderen Geräts passt nicht zu dieser Sitzung
    ich.cookies.set(auth.COOKIE_OFFEN, zweites.cookies[auth.COOKIE_OFFEN])
    assert not offen(ich)
    ich.cookies.clear()
    ich.post("/api/login", json={"passwort": PW})
    assert offen(ich)
    ich.post("/api/logout")
    assert not ich.cookies


def test_gefaelschter_nachweis(ich, uhr):
    sitzung = ich.cookies[auth.COOKIE]
    for wert in ("", ".", "x.y", f"{int(uhr.jetzt)}.", f"{int(uhr.jetzt)}.{'0' * 64}", "ä.ö"):
        assert not auth.ist_offen(b"geheim", wert, sitzung, 5)
    zeit, _, signatur = auth.erzeuge_offen(b"geheim", sitzung).partition(".")
    assert auth.ist_offen(b"geheim", f"{zeit}.{signatur}", sitzung, 5)
    assert not auth.ist_offen(b"geheim", f"{int(zeit) + 600}.{signatur}", sitzung, 5)


def test_passwort_aendern_bleibt_offen(ich):
    assert ich.put("/api/passwort", json={"alt": PW, "neu": "noch-ein-langes-passwort"}).status_code == 200
    assert offen(ich)


def test_ohne_anmeldung_wirkungslos(ich, tmp_path):
    ohne = TestClient(bauen(tmp_path, auth=False))
    assert offen(ohne)
    assert ohne.put("/api/sperre", json={"minuten": 1}).status_code == 409


def test_alte_datenbank(app, tmp_path, uhr):
    with sqlite3.connect(tmp_path / "zentrale.db") as con:
        for spalte in ("sperre_minuten", "pin_hash", "pin_fehler"):
            con.execute(f"alter table personen drop column {spalte}")
    c = anmelden(bauen(tmp_path))
    assert offen(c)
    assert c.put("/api/sperre", json={"minuten": 1}).status_code == 200
    uhr.weiter(2)
    assert not offen(c)
