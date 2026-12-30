"""Ersteinrichtung im Browser, Profil und Wiederherstellungscode – mit erfundenen Beispieldaten."""
import pytest
from fastapi.testclient import TestClient

from bankpocket import datenschutz, passwort
from bankpocket.api import create_app
from bankpocket.config import Settings
from bankpocket.personen import MAX_BILD, Person
from test_personen import PW, PW_ANNA, anmelden, bauen, einladen, konten, konto, zwei  # noqa: F401 – zwei ist eine Fixture

NEU = "ein-ganz-neues-passwort"
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100


def frisch(tmp_path, **mehr):
    return create_app(Settings(data_dir=tmp_path, scheduler=False, **mehr))


def einrichten(c, code, name="Max", pw=PW):
    return c.post("/api/einrichten", json={"code": code, "name": name, "passwort": pw})


def test_ersteinrichtung_nur_mit_code_vom_server(tmp_path):
    datei = tmp_path / "einrichtungscode.txt"
    c = TestClient(frisch(tmp_path))
    code = datei.read_text().strip()
    assert datei.stat().st_mode & 0o077 == 0
    c = TestClient(frisch(tmp_path))  # ein Neustart ändert den Code nicht
    assert datei.read_text().strip() == code
    assert code not in c.get("/api/auth").text
    for falsch in ("", "ABCD-EFGH-JKMN", code[:-1]):
        assert einrichten(c, falsch).status_code == 422
    assert einrichten(c, code, name=" ").status_code == 422 and einrichten(c, code, pw="kurz").status_code == 422
    assert c.get("/api/accounts").status_code == 401 and not c.get("/api/auth").json()["passwort_gesetzt"]
    r = einrichten(c, code.lower().replace("-", " "))
    assert r.status_code == 200 and len(r.json()["wiederherstellungscode"]) == 24
    assert c.get("/api/auth").json()["person"]["name"] == "Max" and c.get("/api/accounts").status_code == 200
    # danach ist die Einrichtung zu, auch mit dem richtigen Code
    assert not datei.exists()
    assert einrichten(TestClient(c.app), code, "Fremd", NEU).status_code == 422
    anmelden(c.app)
    frisch(tmp_path)
    assert not datei.exists()


def test_hoher_datenschutz_bei_der_einrichtung(tmp_path, monkeypatch):
    monkeypatch.setattr("bankpocket.logos.abrufen", lambda *a: pytest.fail("fragt nach außen"))
    c = TestClient(frisch(tmp_path / "a"))
    online = lambda c: [c.get("/api/einstellungen").json()[was] for was in ("logos", "kurse")]  # noqa: E731
    wahl = {"name": "Max", "passwort": PW, "hoher_datenschutz": True}
    assert c.post("/api/einrichten", json={**wahl, "code": "falsch"}).status_code == 422
    assert datenschutz.erlaubt(c.app.state.ctx, "logos")  # ohne den Code ändert niemand etwas
    code = (tmp_path / "a" / "einrichtungscode.txt").read_text()
    assert c.post("/api/einrichten", json={**wahl, "code": code}).status_code == 200
    assert online(c) == [False, False] and c.get("/api/logo/netflix.com").status_code == 404
    # später einzeln änderbar
    assert c.put("/api/einstellungen/kurse", json={"an": True}).json() == {"kurse": True} and online(c) == [False, True]
    # ohne die Wahl bleibt es wie bisher
    c = TestClient(frisch(tmp_path / "b", einrichtungscode=False))
    assert einrichten(c, "").status_code == 200 and online(c) == [True, True]


def test_einrichtung_auf_dem_server_oder_ohne_anmeldung(tmp_path, monkeypatch):
    c = TestClient(frisch(tmp_path / "a", auth=False))
    assert not (tmp_path / "a" / "einrichtungscode.txt").exists() and einrichten(c, "x").status_code == 409
    c = TestClient(frisch(tmp_path / "b"))
    code = (tmp_path / "b" / "einrichtungscode.txt").read_text()
    monkeypatch.setenv("BANKPOCKET_DATA_DIR", str(tmp_path / "b"))
    monkeypatch.setattr(passwort, "getpass", lambda _: PW)
    monkeypatch.setattr("sys.argv", ["passwort"])
    passwort.main()
    assert not (tmp_path / "b" / "einrichtungscode.txt").exists()
    assert einrichten(c, code).status_code == 422


def test_einrichtungscode_abschalten(tmp_path, monkeypatch):
    frisch(tmp_path)  # hat schon einen Code angelegt
    monkeypatch.setenv("BANKPOCKET_EINRICHTUNGSCODE", "aus")
    assert not Settings.from_env().einrichtungscode
    c = TestClient(frisch(tmp_path, einrichtungscode=False))
    assert not c.get("/api/auth").json()["einrichtungscode_noetig"]
    assert not (tmp_path / "einrichtungscode.txt").exists()
    assert c.post("/api/einrichten", json={"name": "Max", "passwort": PW}).status_code == 200
    assert einrichten(TestClient(c.app), "", "Fremd", NEU).status_code == 422  # ein zweites Mal geht auch ohne Code nicht


def test_wiederherstellungscode(zwei):  # noqa: F811
    app, ich, anna = zwei
    konto(anna, "Konto von Anna")
    assert anna.post("/api/wiederherstellungscode", json={"passwort": PW}).status_code == 422
    erster, code = (anna.post("/api/wiederherstellungscode", json={"passwort": PW_ANNA}).json()["wiederherstellungscode"]
                    for _ in range(2))
    with app.state.zentrale.session_factory() as z:
        assert code not in z.get(Person, 2).wiederherstellung_hash
    c = TestClient(app)
    vergessen = lambda code, pw=NEU: c.post("/api/passwort-vergessen", json={"code": code, "passwort": pw})  # noqa: E731
    # Max hat noch keinen Code: Ein leerer passt nicht zu ihm. Ein neuer Code macht den vorigen ungültig.
    for falsch in ("", "ABCD", erster):
        assert vergessen(falsch).status_code == 422
    assert vergessen(code, "kurz").status_code == 422
    assert anna.get("/api/accounts").status_code == 200
    r = vergessen(f" {code.lower()} ")
    assert r.status_code == 200 and r.json()["name"] == "Anna" and konten(c) == ["Konto von Anna"]
    assert anna.get("/api/accounts").status_code == 401 and ich.get("/api/accounts").status_code == 200
    assert vergessen(code).status_code == 422  # gilt nur einmal
    assert vergessen(r.json()["wiederherstellungscode"]).status_code == 200
    anmelden(app, "Anna", NEU)


def test_code_erraten_im_angemeldeten_browser_wird_gebremst(tmp_path):
    ich = anmelden(bauen(tmp_path))
    for _ in range(5):
        ich.post("/api/wiederherstellungscode", json={"passwort": "falsch"})
    assert ich.post("/api/wiederherstellungscode", json={"passwort": PW}).status_code == 429


def test_name_aendern(zwei):  # noqa: F811
    app, ich, anna = zwei
    assert anna.put("/api/profil", json={"name": "max"}).status_code == 422
    assert anna.put("/api/profil", json={"name": " "}).status_code == 422
    assert anna.put("/api/profil", json={"name": " Anna  Beispiel "}).json() == {"name": "Anna Beispiel"}
    anmelden(app, "anna beispiel", PW_ANNA)


def test_name_in_der_einladung_aendern(tmp_path):
    app = bauen(tmp_path)
    token = einladen(anmelden(app))["token"]
    c = TestClient(app)
    annehmen = lambda name: c.post("/api/einladung/annehmen", json={"token": token, "passwort": PW_ANNA, "name": name})  # noqa: E731
    assert annehmen("Max").status_code == 422 and not (tmp_path / "kassen").exists()
    assert len(annehmen("Anni").json()["wiederherstellungscode"]) == 24
    assert c.get("/api/auth").json()["person"]["name"] == "Anni"


def test_profilbild(zwei):  # noqa: F811
    app, ich, anna = zwei
    hoch = lambda c, inhalt: c.put("/api/profil/bild", files={"datei": ("b.jpg", inhalt, "image/jpeg")})  # noqa: E731
    for falsch in (b"", b"<svg onload=alert(1)>", JPEG + b"0" * MAX_BILD):
        assert hoch(anna, falsch).status_code == 422
    stand = hoch(anna, JPEG).json()["bild"]
    assert anna.get("/api/auth").json()["person"]["bild"] == stand != hoch(anna, JPEG).json()["bild"]
    r = anna.get("/api/personen/2/bild")
    assert (r.content, r.headers["content-type"]) == (JPEG, "image/jpeg")
    assert ich.get("/api/personen/2/bild").status_code == 200  # für die Liste der Personen
    hoch(ich, JPEG)
    assert anna.get("/api/personen/1/bild").status_code == 404
    assert TestClient(app).get("/api/personen/2/bild").status_code == 401
    assert ich.delete("/api/profil/bild").status_code == 204 and ich.get("/api/personen/1/bild").status_code == 404
    assert ich.delete("/api/personen/2").status_code == 204 and ich.get("/api/personen/2/bild").status_code == 404
