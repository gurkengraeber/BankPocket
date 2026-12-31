"""Selbst gewählte Logos: Suche, Vertrag, Händler, eigenes Bild (Issue 42)."""
from datetime import date
from decimal import Decimal as D

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bankpocket import logos
from bankpocket.api import create_app
from bankpocket.config import Settings
from bankpocket.db import Account, ContractRow, TransactionRow
from bankpocket.personen import LogoBild

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 900


@pytest.fixture
def app(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, auth=False, scheduler=False), today=lambda: date(2026, 10, 1))
    with app.state.ctx.session_factory() as s:
        s.add(Account(id=1, quelle="ing", name="Giro", typ="giro", gruppe="Tägliche Konten"))
        s.add(ContractRow(id=1, name="Rundfunk ARD, ZDF, DRadio", kategorie="Rundfunk", turnus="quartalsweise", typ="ausgabe",
                          erwarteter_betrag=D("-55.08"), naechste_faelligkeit=date(2026, 11, 15), quelle="manuell"))
        s.flush()
        for i, (name, vertrag) in enumerate([("Rundfunk ARD, ZDF, DRadio", 1), ("Beispielbäcker", None), ("Beispielbäcker", None),
                                             ("Netflix", None), ("", None)], 1):
            s.add(TransactionRow(id=i, account_id=1, buchungsdatum=date(2026, 9, i), betrag=D("-5"), gegenpartei=name,
                                 contract_id=vertrag, hash=f"h{i}"))
        s.commit()
    return app


def stand(c):
    return {b["id"]: b["logo"] for b in c.get("/api/buchungen").json()["buchungen"]}


def bilder(app):
    with app.state.zentrale.session_factory() as z:
        return list(z.scalars(select(LogoBild.kennung)))


def test_suche_und_adresse(app):
    c = TestClient(app)
    suche = lambda t: c.get("/api/logos/suche", params={"text": t}).json()  # noqa: E731
    assert suche("netfl") == {"treffer": ["netflix.com"], "adresse": None, "online": True}
    assert "ard.de" in suche("ard")["treffer"] and suche("") == {"treffer": [], "adresse": None, "online": True}
    assert suche("https://www.Beispiel-Laden.de/shop") == {"treffer": [], "adresse": "beispiel-laden.de", "online": True}
    for falsch in ("beispiel", "192.168.1.10", "localhost", "a b.de", "../x.de/", "x.de:80"):
        assert logos.adresse_lesen(falsch) is None, falsch
    c.put("/api/einstellungen/logos", json={"an": False})
    assert suche("beispiel-laden.de") == {"treffer": [], "adresse": None, "online": False}


def test_logo_fuer_vertrag_und_haendler(app):
    c = TestClient(app)
    # der nichtssagende Pfeil des Rundfunkbeitrags erscheint nicht mehr von selbst
    assert c.get("/api/contracts/1").json()["logo"] is None
    assert stand(c) == {1: None, 2: None, 3: None, 4: "netflix.com", 5: None}
    assert c.put("/api/logos/vertrag/1", json={"logo": "ard.de"}).status_code == 200
    v = c.get("/api/contracts/1").json()
    assert (v["logo"], v["logo_wahl"]) == ("ard.de", "ard.de") and stand(c)[1] == "ard.de"
    # ein Händler: alle seine Buchungen
    c.put("/api/logos/buchung/2", json={"logo": "tchibo.de"})
    assert stand(c)[2] == stand(c)[3] == "tchibo.de"
    # kein Logo, dann wieder automatisch
    c.put("/api/logos/buchung/4", json={"logo": "keins"})
    assert stand(c)[4] is None and c.get("/api/buchungen/4").json()["logo_wahl"] == "keins"
    c.put("/api/logos/buchung/4", json={"logo": ""})
    assert stand(c)[4] == "netflix.com"
    assert c.put("/api/logos/buchung/5", json={"logo": "ard.de"}).status_code == 422  # ohne Namen
    assert c.put("/api/logos/vertrag/1", json={"logo": "boese.example"}).status_code == 422
    assert c.put("/api/logos/vertrag/9", json={"logo": ""}).status_code == 404


def test_eigenes_bild(app):
    c = TestClient(app)
    laden = lambda art, nr, daten: c.put(f"/api/logos/{art}/{nr}/bild", files={"datei": ("l.png", daten)})  # noqa: E731
    assert laden("vertrag", 1, b"<svg onload=alert(1)>").status_code == 422
    assert laden("vertrag", 1, PNG + b"x" * logos.MAX_LOGO).status_code == 422
    assert laden("vertrag", 1, PNG).status_code == 200
    logo = c.get("/api/contracts/1").json()["logo"]
    r = c.get(f"/api/logo/{logo}")
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, PNG, "image/png")
    # ein neues Bild ersetzt das alte, ein anderes bleibt; ungenutzte werden gelöscht
    laden("buchung", 2, PNG)
    laden("vertrag", 1, PNG)
    assert len(bilder(app)) == 2 and c.get(f"/api/logo/{logo}").status_code == 404
    c.put("/api/logos/vertrag/1", json={"logo": ""})
    assert [f"bild-{k}" for k in bilder(app)] == [stand(c)[2]]


def test_logo_von_einer_adresse(app, monkeypatch):
    c, gefragt = TestClient(app), []

    def dienst(req):
        gefragt.append(req.url.host)
        return httpx.Response(200, content=PNG) if "beispiel-laden.de" in str(req.url) else httpx.Response(404)

    echt = logos.abrufen
    monkeypatch.setattr(logos, "abrufen", lambda d: echt(d, httpx.Client(transport=httpx.MockTransport(dienst))))
    setzen = lambda a: c.put("/api/logos/vertrag/1", json={"adresse": a}).status_code  # noqa: E731
    assert setzen("https://www.beispiel-laden.de/") == 200 and gefragt == ["www.google.com"]  # nie die Adresse selbst
    assert c.get("/api/contracts/1").json()["logo"].startswith("bild-") and len(bilder(app)) == 1
    assert setzen("gibts-nicht.example") == 404 and setzen("kein name") == 422
    c.put("/api/einstellungen/logos", json={"an": False})
    assert setzen("beispiel-laden.de") == 409
