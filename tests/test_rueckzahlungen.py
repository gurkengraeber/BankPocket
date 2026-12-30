"""Regelmäßige Rückzahlungen an einem Vertrag: der Mitbewohner zahlt seinen Teil der Miete."""
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bankpocket.api import create_app
from bankpocket.config import Settings
from bankpocket.db import Account, ContractRow, Notice, TransactionRow
from bankpocket.models import Transaction
from bankpocket.service import import_transactions, pruefe_ueberfaellig
from conftest import vertraege_bestaetigen

WG = "Mia Mitbewohnerin"
VERMIETER = "Wohnbau Beispiel eG"
MONATE = (6, 7, 8, 9)


class Uhr:
    heute = date(2026, 10, 4)


@pytest.fixture
def c(tmp_path):
    Uhr.heute = date(2026, 10, 4)
    client = TestClient(create_app(Settings(data_dir=tmp_path, auth=False, scheduler=False), today=lambda: Uhr.heute))
    client.post("/api/accounts", json={"name": "Giro", "quelle": "ing", "typ": "giro", "gruppe": "Tägliche Konten"})
    buchen(client, *[(date(2026, m, 1), -1000, VERMIETER, "Miete") for m in (*MONATE, 10)],
           *[(date(2026, m, 3), 500, WG, f"Anteil {m}") for m in MONATE],
           *[(date(2026, m, 28), 2500, "Musterwerk GmbH", "Gehalt") for m in MONATE],
           (date(2026, 9, 12), 12, WG, "Pizza"))
    vertraege_bestaetigen(client)
    return client


def buchen(client, *zeilen):
    ctx = client.app.state.ctx
    with ctx.aktiv(), ctx.session_factory() as s:
        import_transactions(s, s.get(Account, 1), [Transaction(d, Decimal(b), wer, zweck) for d, b, wer, zweck in zeilen], Uhr.heute)


def finde(client, suche):
    return client.get("/api/buchungen", params={"suche": suche}).json()["buchungen"][0]


def vertrag(client, name=VERMIETER):
    d = client.get("/api/contracts").json()
    alle = [v for teil in ("ausgaben", "einnahmen") for g in d[teil] for v in g["vertraege"]]
    treffer = [v for v in alle if v["name"] == name]
    return client.get(f"/api/contracts/{treffer[0]['id']}").json() if treffer else None


def eintragen(client, suche="Anteil 9", name=VERMIETER):
    return client.post(f"/api/contracts/{vertrag(client, name)['id']}/rueckzahlungen", json={"buchung_id": finde(client, suche)["id"]})


def monat(client, m):
    d = client.get("/api/analysen/monat", params={"monat": m}).json()
    return d["einnahmen"], d["ausgaben"]


def test_anteil_ergibt_sich_aus_den_rueckzahlungen(c):
    assert vertrag(c, WG) is not None  # bisher eine eigene Einnahme
    assert monat(c, "2026-09") == (3012, 1000)
    r = eintragen(c)
    assert r.status_code == 201 and (r.json()["anzahl"], r.json()["turnus"], r.json()["status"]) == (4, "monatlich", "aktiv")
    v = vertrag(c)
    assert (v["betrag"], v["mein_betrag"], v["monatlich"], v["jaehrlich"]) == (-1000, -500, 500, 6000)
    assert (v["rueckzahler"][0]["name"], v["rueckzahler"][0]["betrag"]) == (WG, 500)
    assert vertrag(c, WG) is None  # zählt nicht mehr zusätzlich als Einnahme
    assert c.get("/api/contracts").json()["ausgaben_monatlich"] == 500
    assert monat(c, "2026-09") == (2512, 500)  # die Pizza bleibt eine Einnahme
    assert not finde(c, "Pizza")["rueckzahlung"]

    # der nächste Eingang kommt von selbst dazu, auch mit etwas anderem Betrag; ein ganz anderer nicht
    buchen(c, (date(2026, 10, 3), 510, WG, "Anteil 10"), (date(2026, 10, 4), 30, WG, "Kino"))
    v = vertrag(c)
    assert (v["betrag"], v["mein_betrag"], v["betrag_gestiegen"]) == (-1000, -490, False)
    assert monat(c, "2026-10") == (30, 490)


def test_halber_vertrag_wird_nicht_doppelt_gemindert(c):
    miete = vertrag(c)["id"]
    c.patch(f"/api/contracts/{miete}", json={"anteil_prozent": 50})
    # eine einzelne Erstattung des Vermieters teilt man sich, in jeder Auswertung gleich
    buchen(c, (date(2026, 9, 20), 100, VERMIETER, "Guthaben"))
    c.patch(f"/api/buchungen/{finde(c, 'Guthaben')['id']}", json={"rueckzahlung": True, "contract_id": miete, "kategorie": "Miete"})
    assert monat(c, "2026-09")[1] == 450
    eintragen(c)
    v = vertrag(c)
    assert (v["anteil_prozent"], v["mein_betrag"]) == (100, -500)
    assert monat(c, "2026-08")[1] == 500
    assert c.patch(f"/api/contracts/{miete}", json={"anteil_prozent": 50}).status_code == 409


@pytest.mark.parametrize("vorher", ["einzeln", "fester Betrag"])
def test_schon_abgezogene_rueckzahlung_geht_nicht_noch_einmal_ab(c, vorher):
    miete = vertrag(c)["id"]
    buchen(c, (date(2026, 10, 3), 500, WG, "Anteil 10"))
    if vorher == "einzeln":
        c.patch(f"/api/buchungen/{finde(c, 'Anteil 10')['id']}", json={"rueckzahlung": True, "contract_id": miete, "kategorie": "Miete"})
    else:
        c.patch(f"/api/contracts/{miete}", json={"betrag": 500})
    assert vertrag(c)["betrag"] == -500
    eintragen(c)
    v = vertrag(c)
    assert (v["betrag"], v["mein_betrag"], v["betrag_fix"]) == (-1000, -500, False)
    assert len([z for z in v["zahlungen"] if z["rueckzahlung"]]) == 5


def test_regel_zum_weglassen_und_rueckzahlung(c):
    """Erst „künftig nicht berücksichtigen“, dann am Vertrag eingetragen: die Miete zählt einmal, die Pizza bleibt weg."""
    c.post("/api/ausschluesse", json={"buchung_id": finde(c, "Pizza")["id"]})
    assert monat(c, "2026-08") == (2500, 1000)
    eintragen(c)
    buchen(c, (date(2026, 10, 3), 500, WG, "Anteil 10"), (date(2026, 10, 4), 30, WG, "Kino"))
    # die von Hand gewählte Pizza und das Kino zählen weiter nicht
    assert monat(c, "2026-08") == (2500, 500) and monat(c, "2026-10") == (0, 500)
    assert vertrag(c)["nicht_beruecksichtigt"] is False


def test_bereich_zieht_sie_einmal_ab(c):
    eintragen(c)
    b = c.post("/api/bereiche", json={"name": "Wohnung", "vertraege": [vertrag(c)["id"]]}).json()["id"]
    d = c.get(f"/api/bereiche/{b}").json()
    assert d["fix_monatlich"] == 500 and [m["summe"] for m in d["monate"][-5:-1]] == [500] * 4


def test_selbst_angelegte_einnahme_ruht(c):
    alt = vertrag(c, WG)["id"]
    c.delete(f"/api/contracts/{alt}")
    neu = c.post("/api/contracts", json={"name": WG, "kategorie": "Sonstige Einnahmen", "turnus": "monatlich", "betrag": 500,
                                         "naechste_faelligkeit": "2026-10-03"}).json()["id"]
    buchen(c, (date(2026, 10, 3), 500, WG, "Anteil 10"))
    eintragen(c)
    assert vertrag(c, WG) is None
    regel = vertrag(c)["rueckzahler"][0]["id"]
    assert c.delete(f"/api/contracts/{vertrag(c)['id']}/rueckzahlungen/{regel}").status_code == 204
    assert vertrag(c, WG)["id"] == neu


def test_ausgebliebene_rueckzahlung(c):
    eintragen(c)
    ctx = c.app.state.ctx

    def hinweise():
        with ctx.aktiv(), ctx.session_factory() as s:
            pruefe_ueberfaellig(ctx.notifier, s, Uhr.heute, push=False)
            s.commit()
            return [n.titel for n in s.scalars(select(Notice)) if "Rückzahlung" in n.titel]

    assert hinweise() == []
    Uhr.heute = date(2026, 10, 12)
    assert vertrag(c)["rueckzahler"][0]["status"] == "ueberfaellig"
    assert hinweise() == hinweise() == [f"{VERMIETER}: Rückzahlung fehlt"]  # nur einmal
    assert vertrag(c)["mein_betrag"] == -500
    # nach gut zwei Monaten zählt sie nicht mehr
    Uhr.heute = date(2026, 12, 10)
    buchen(c, (date(2026, 11, 1), -1000, VERMIETER, "Miete"), (date(2026, 12, 1), -1000, VERMIETER, "Miete"))
    assert (vertrag(c)["mein_betrag"], vertrag(c)["rueckzahler"][0]["status"]) == (-1000, "inaktiv")


def test_buchung_loesen_und_regel_beenden(c):
    eintragen(c)
    miete = vertrag(c)
    acht = finde(c, "Anteil 8")["id"]
    c.patch(f"/api/buchungen/{acht}", json={"rueckzahlung": False})
    buchen(c, (date(2026, 10, 3), 500, WG, "Anteil 10"))
    assert not c.get(f"/api/buchungen/{acht}").json()["rueckzahlung"]  # bleibt so nach dem Abgleich
    assert monat(c, "2026-08") == (3000, 1000)
    pfad = f"/api/contracts/{miete['id']}/rueckzahlungen/{miete['rueckzahler'][0]['id']}"
    assert c.delete(pfad).status_code == 204 and c.delete(pfad).status_code == 404
    assert vertrag(c)["rueckzahler"] == [] and monat(c, "2026-09")[1] == 500  # Vergangenes bleibt
    buchen(c, (date(2026, 10, 4), 500, WG, "Anteil 11"))
    assert not finde(c, "Anteil 11")["rueckzahlung"]


def test_neuer_betrag_ersetzt_den_alten(c):
    eintragen(c)
    buchen(c, (date(2026, 10, 3), 600, WG, "Neuer Anteil"))
    assert not finde(c, "Neuer Anteil")["rueckzahlung"]  # zu weit weg, wird nicht geraten
    eintragen(c, "Neuer Anteil")
    v = vertrag(c)
    assert len(v["rueckzahler"]) == 1 and v["mein_betrag"] == -400


def test_monatlich_zurueck_bei_vertrag_im_quartal(c):
    buchen(c, *[(date(2026, m, 15), -90, "Stadtwerke Musterstadt", "Abschlag") for m in (1, 4, 7)],
           *[(date(2026, m, 16), 10, "Tom Beispiel", f"Strom {m}") for m in (5, 6, 7, 8, 9)])
    vertraege_bestaetigen(c)
    assert eintragen(c, "Strom 9", "Stadtwerke Musterstadt").status_code == 201
    v = vertrag(c, "Stadtwerke Musterstadt")
    assert (v["turnus"], v["mein_betrag"], v["monatlich"]) == ("quartalsweise", -60, 20)


def test_frei_verfuegbar_rechnet_mit_dem_noch_offenen_teil(c):
    vorher = c.get("/api/gehalt/buchungen", params={"art": "vertraege"}).json()["offen"]
    eintragen(c)
    offen = c.get("/api/gehalt/buchungen", params={"art": "vertraege"}).json()["offen"]
    assert vorher == [] and offen == []  # am 4.10. ist sie einen Tag drüber und wird nicht einfach mitgerechnet
    Uhr.heute = date(2026, 10, 2)
    offen = c.get("/api/gehalt/buchungen", params={"art": "vertraege"}).json()["offen"]
    assert [(p["name"], p["betrag"], p["datum"]) for p in offen] == [(f"Rückzahlung von {WG}", -500, "2026-10-03")]
    assert c.get("/api/analysen/offen").json()["posten"] == []  # „Noch fällig“ meint nur Abbuchungen


def test_was_nicht_geht(c):
    miete = vertrag(c)["id"]
    def post(vertrag_id, buchung_id):
        return c.post(f"/api/contracts/{vertrag_id}/rueckzahlungen", json={"buchung_id": buchung_id}).status_code
    assert post(miete, finde(c, "Wohnbau")["id"]) == 422  # Ausgabe
    assert post(vertrag(c, WG)["id"], finde(c, "Pizza")["id"]) == 422  # Einnahme-Vertrag
    assert post(9999, 1) == 404 and post(miete, 9999) == 404


def test_vertrag_loeschen_nimmt_die_regel_mit(c):
    eintragen(c)
    c.delete(f"/api/contracts/{vertrag(c)['id']}")
    buchen(c, (date(2026, 10, 3), 500, WG, "Anteil 10"))
    assert not finde(c, "Anteil 10")["rueckzahlung"]
    ctx = c.app.state.ctx
    with ctx.session_factory() as s:
        assert not s.scalar(select(TransactionRow).where(TransactionRow.rueckzahlung_id.is_not(None)).limit(1))
        assert s.scalar(select(ContractRow).where(ContractRow.name == VERMIETER)).entfernt
