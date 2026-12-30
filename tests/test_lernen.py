"""Lernen aus Korrekturen: ähnliche Schreibweisen, Vorschläge, Zusammenspiel mit Regeln und KI. Alle Händler sind erfunden."""
from datetime import date
from decimal import Decimal as D

from fastapi.testclient import TestClient

from bankpocket.api import create_app
from bankpocket.config import Settings
from bankpocket.contracts import bekannte_marke
from bankpocket.db import Account, TransactionRow
from bankpocket.lernen import Gelernt
from test_ki import FakeMistral

HEUTE = date(2026, 10, 1)


def gelernt(*paare):
    return Gelernt([("ausgabe", name, kategorie, 1) for name, kategorie in paare])


def app(tmp_path, buchungen, fake=None, quelle="ing"):
    a = create_app(Settings(data_dir=tmp_path, auth=False, scheduler=False, fints_product_id="TEST"),
                   today=lambda: HEUTE, ki_client=lambda key: fake)
    with a.state.ctx.session_factory() as s:
        acc = Account(quelle=quelle, name="Giro", typ="giro", gruppe="Tägliche Konten")
        s.add(acc)
        s.flush()
        for i, (name, text) in enumerate(buchungen):
            s.add(TransactionRow(account_id=acc.id, buchungsdatum=date(2026, 9, 1 + i), betrag=D("-12.50"), gegenpartei=name,
                                 verwendungszweck="", buchungstext=text, hash=f"h{i}"))
        s.commit()
    return TestClient(a)


def stand(c, nr):
    b = c.get(f"/api/buchungen/{nr}").json()
    return b["kategorie"], b["kategorie_quelle"]


def test_andere_schreibweise_wird_erkannt():
    g = gelernt(("Trattoria Fantasia", "Restaurants"), ("Schuhhaus Senkelmann", "Shopping"), ("Blütenzauber Gänseblum", "Geschenke"))
    for name in ("Trattoria Fantasia", "SumUp *Trattoria Fantasia", "TRATTORIA FANTASIA FIL.0815", "Trattoria Fantasia Musterstadt DE",
                 "Trattoria Fanta"):
        assert g.kategorie(name, "", "ausgabe") == "Restaurants", name
    assert g.kategorie("BLUETENZAUBER GAENSEBLUM", "", "ausgabe") == "Geschenke"
    assert g.kategorie("Trattoria Fantasia", "", "einnahme") is None  # Einnahmen lernen getrennt


def test_im_zweifel_offen():
    g = gelernt(("Anna Beispiel", "Geschenke"), ("Trattoria Fantasia", "Restaurants"))
    for name in ("Anna Muster", "Tom Beispiel", "Anna Beispielhuber", "Trattoria Musterhof", "Fantasia", "", "4711"):
        assert g.kategorie(name, "", "ausgabe") is None, name
    # derselbe Händler, verschieden eingeordnet
    assert gelernt(("Kombinat Süd", "Restaurants"), ("Kombinat Süd", "Freizeit")).kategorie("Kombinat Süd", "", "ausgabe") is None
    # ein Ausreißer ändert nichts
    g = Gelernt([("ausgabe", "Kombinat Süd", "Restaurants", 9), ("ausgabe", "Kombinat Süd", "Freizeit", 1)])
    assert g.kategorie("Kombinat Süd", "", "ausgabe") == "Restaurants"


def test_vorschlaege_auch_ohne_korrekturen():
    g = Gelernt()
    assert g.kategorie("Eisdiele Pinguino", "", "ausgabe") is None
    assert "Friseur & Pflege" in g.vorschlaege("Friseurstube Lockenkopf", "", "ausgabe")
    assert "Sonstiges" not in g.vorschlaege("Friseurstube Lockenkopf", "", "ausgabe")
    assert g.vorschlaege("", "", "ausgabe") == []


def test_korrektur_wirkt_sofort_und_laesst_sich_abschalten(tmp_path):
    c = app(tmp_path, [("Kombinat Süd", "Kartenzahlung"), ("SumUp *Kombinat Süd", "Kartenzahlung"), ("REWE Markt", "Kartenzahlung"),
                       ("Halle 99 Muster", "Kartenzahlung")])
    assert stand(c, 2) == ("Sonstiges", "standard")
    c.patch("/api/buchungen/1", json={"kategorie": "Freizeit"})
    assert stand(c, 1) == ("Freizeit", "manuell")
    assert stand(c, 2) == ("Freizeit", "gelernt")
    assert stand(c, 3) == ("Lebensmittel", "regel")
    gruppen = c.get("/api/unklar").json()["gruppen"]
    assert [g["haendler"] for g in gruppen] == ["Halle 99 Muster"] and len(gruppen[0]["vorschlaege"]) <= 3
    assert c.get("/api/einstellungen").json()["lernen"] is True

    c.put("/api/einstellungen/lernen", json={"an": False})
    assert stand(c, 1) == ("Freizeit", "manuell") and stand(c, 2) == ("Sonstiges", "standard")
    assert all(g["vorschlaege"] == [] for g in c.get("/api/unklar").json()["gruppen"])
    c.put("/api/einstellungen/lernen", json={"an": True})
    assert stand(c, 2) == ("Freizeit", "gelernt")
    c.patch("/api/buchungen/1", json={"kategorie": None})  # Korrektur zurückgenommen
    assert stand(c, 2) == ("Sonstiges", "standard")


def test_gelerntes_gilt_nach_neustart(tmp_path):
    c = app(tmp_path, [("Kombinat Süd", ""), ("Kombinat Süd 0815", "")])
    c.patch("/api/buchungen/1", json={"kategorie": "Freizeit"})
    neu = TestClient(create_app(Settings(data_dir=tmp_path, auth=False, scheduler=False, fints_product_id="TEST"), today=lambda: HEUTE))
    assert stand(neu, 2) == ("Freizeit", "gelernt")


def test_bekannte_haendler_gehen_nicht_an_die_ki(tmp_path):
    fake = FakeMistral({"Halle 99 Muster": "Freizeit"})
    c = app(tmp_path, [("Kombinat Süd", "Kartenzahlung"), ("SumUp *Kombinat Süd", "Kartenzahlung"), ("Halle 99 Muster", "Kartenzahlung")], fake)
    c.put("/api/ki", json={"schluessel": "abcdefghij0123456789ABCD", "aktiv": True})
    c.patch("/api/buchungen/1", json={"kategorie": "Restaurants"})
    c.post("/api/ki/einordnen")
    assert "Halle 99 Muster" in fake.anfragen[0]["frage"] and "Kombinat" not in fake.anfragen[0]["frage"]


def test_eingetipptes_ist_kein_lernstoff(tmp_path):
    c = app(tmp_path, [("Hund", ""), ("Hund", "")], quelle="manuell")
    c.patch("/api/buchungen/1", json={"kategorie": "Haustier"})
    assert stand(c, 2) == ("Sonstiges", "standard")


def test_geloeschte_regel_lebt_nicht_weiter(tmp_path):
    c = app(tmp_path, [("Kombinat Süd", ""), ("Kombinat Süd", "")])
    regel = c.post("/api/regeln", json={"stichwort": "kombinat", "kategorie": "Freizeit", "anwenden": True}).json()["id"]
    c.delete(f"/api/regeln/{regel}")
    c.patch("/api/buchungen/2", json={"kategorie": None})
    assert stand(c, 1) == ("Freizeit", "manuell") and stand(c, 2) == ("Sonstiges", "standard")
    c.patch("/api/buchungen/1", json={"kategorie": "Restaurants"})  # neu entschieden
    assert stand(c, 2) == ("Restaurants", "gelernt")


def test_marken_werden_erkannt_aber_nicht_in_menschen():
    marke = lambda name, text="Kartenzahlung": bekannte_marke(name, "", "ausgabe", text)  # noqa: E731
    assert marke("FLACONI GMBH") == "Drogerie" and marke("Motel One Musterstadt") == "Reisen"
    assert marke("NKD FIL 0815") == "Shopping" and marke("MÜLLER 4711", "") == "Drogerie"
    assert marke("Müller Beispiel", "Überweisung") is None and marke("Anna Müller") is None
    assert marke("Star Musterimbiss") is None and marke("Max Mustermann", "Lastschrift") is None
    assert bekannte_marke("Flaconi", "", "einnahme", "") is None


def test_eigene_korrektur_schlaegt_marke(tmp_path):
    c = app(tmp_path, [("Flaconi", "Kartenzahlung"), ("Flaconi GmbH 0815", "Kartenzahlung")])
    assert stand(c, 2) == ("Drogerie", "regel")
    c.patch("/api/buchungen/1", json={"kategorie": "Geschenke"})
    assert stand(c, 2) == ("Geschenke", "gelernt")
