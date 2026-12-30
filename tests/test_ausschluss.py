"""Regeln „künftig nicht berücksichtigen“."""
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bankpocket.api import create_app
from bankpocket.config import Settings
from bankpocket.db import Account, TransactionRow
from bankpocket.models import Transaction
from bankpocket.service import import_transactions, speichere_transaktionen
from conftest import vertraege_bestaetigen

HEUTE = date(2026, 10, 4)
WG = "Mia Mitbewohnerin"


@pytest.fixture
def c(tmp_path):
    client = TestClient(create_app(Settings(data_dir=tmp_path, auth=False, scheduler=False), today=lambda: HEUTE))
    client.post("/api/accounts", json={"name": "Giro", "quelle": "ing", "typ": "giro", "gruppe": "Tägliche Konten"})
    buchen(client, *[(date(2026, m, 3), 450, WG, f"Miete {m}") for m in (6, 7, 8, 9)],
           (date(2026, 9, 12), 12, WG, "Pizza"), (date(2026, 9, 13), -20, WG, "Kino"), (date(2026, 9, 14), 99, "Oma Beispiel", ""))
    return client


def buchen(client, *zeilen):
    ctx = client.app.state.ctx
    with ctx.aktiv(), ctx.session_factory() as s:
        import_transactions(s, s.get(Account, 1), [Transaction(d, Decimal(b), wer, zweck, "DE99") for d, b, wer, zweck in zeilen], HEUTE)


def zaehlt_nicht(client):
    return sorted((b["datum"][5:], b["betrag"]) for b in client.get("/api/buchungen").json()["buchungen"] if b["ausgeschlossen"])


def finde(client, suche):
    return client.get("/api/buchungen", params={"suche": suche}).json()["buchungen"][0]["id"]


def monat(client, m):
    return client.get("/api/analysen/monat", params={"monat": m}).json()["einnahmen"]


def test_gilt_fuer_vorhandene_und_neue_und_laesst_sich_zuruecknehmen(c):
    miete = finde(c, "Miete 9")
    assert monat(c, "2026-09") == 450 + 12 + 99
    r = c.post("/api/ausschluesse", json={"buchung_id": miete}).json()
    assert r["geaendert"] == 4  # drei weitere Mieten und die Pizza, nicht das Geld an Mia
    assert monat(c, "2026-09") == 99
    buchen(c, (date(2026, 10, 3), 455, WG.upper(), "Miete 10"), (date(2026, 10, 3), -5, WG, "Eis"))
    assert monat(c, "2026-10") == 0
    d = c.get(f"/api/buchungen/{finde(c, 'Miete 10')}").json()
    assert d["ausgeschlossen"] and d["ausschluss_regel"] == {"id": r["id"], "name": WG, "betrag": None}
    # dieselbe Regel gibt es nur einmal
    assert c.post("/api/ausschluesse", json={"buchung_id": miete}).json() == {"id": r["id"], "geaendert": 0}

    # eine einzelne Buchung wieder mitzählen: bleibt so, auch nach dem nächsten Import
    c.patch(f"/api/buchungen/{finde(c, 'Pizza')}", json={"ausgeschlossen": False})
    buchen(c, (date(2026, 10, 4), 1, WG, "Rest"))
    assert monat(c, "2026-09") == 12 + 99

    assert [a["name"] for a in c.get("/api/kategorien").json()["ausschluesse"]] == [WG]
    assert c.delete(f"/api/ausschluesse/{r['id']}").json() == {"zaehlt_wieder": 5}
    assert zaehlt_nicht(c) == [("09-03", 450)]  # von Hand gewählt, das bleibt
    assert c.delete(f"/api/ausschluesse/{r['id']}").status_code == 404


def test_nur_ein_betrag_und_zwei_regeln(c):
    miete = finde(c, "Miete 9")
    nur = c.post("/api/ausschluesse", json={"buchung_id": miete, "nur_betrag": True}).json()
    assert nur["geaendert"] == 3 and monat(c, "2026-09") == 12 + 99
    buchen(c, (date(2026, 10, 3), 450, WG, "Miete 10"), (date(2026, 10, 3), 30, WG, "Einkauf"))
    assert monat(c, "2026-10") == 30
    c.post("/api/ausschluesse", json={"buchung_id": miete})
    assert monat(c, "2026-10") == 0
    assert c.delete(f"/api/ausschluesse/{nur['id']}").json() == {"zaehlt_wieder": 0}  # die weitere Regel passt noch
    assert monat(c, "2026-10") == 0


def test_rueckzahlung_bleibt(c):
    pizza = finde(c, "Pizza")
    c.patch(f"/api/buchungen/{pizza}", json={"rueckzahlung": True, "kategorie": "Restaurants"})
    c.post("/api/ausschluesse", json={"buchung_id": finde(c, "Miete 9")})
    assert not c.get(f"/api/buchungen/{pizza}").json()["ausgeschlossen"]


def test_ohne_namen_keine_regel(c):
    buchen(c, (date(2026, 10, 1), 5, "", "ohne Namen"))
    b = finde(c, "ohne Namen")
    assert c.get(f"/api/buchungen/{b}").json()["ausschluss_moeglich"] is False
    assert c.post("/api/ausschluesse", json={"buchung_id": b}).status_code == 422
    assert c.post("/api/ausschluesse", json={"buchung_id": 9999}).status_code == 404


def test_vertrag_zaehlt_in_keiner_summe(c):
    vertraege_bestaetigen(c)
    v = c.get("/api/contracts").json()["einnahmen"]
    bereich = c.post("/api/bereiche", json={"name": "Wohnung", "vertraege": [v[0]["vertraege"][0]["id"]]}).json()["id"]
    assert c.get("/api/contracts").json()["bereiche"][0]["monatlich"] == -450  # mindert die Kosten
    assert v[0]["summe"] == 450 and not v[0]["vertraege"][0]["nicht_beruecksichtigt"]
    assert "Mia" in str(c.get("/api/kalender").json())
    c.post("/api/ausschluesse", json={"buchung_id": finde(c, "Miete 9"), "nur_betrag": True})
    v = c.get("/api/contracts").json()["einnahmen"]
    assert v[0]["summe"] == 0 and v[0]["vertraege"][0]["nicht_beruecksichtigt"]
    gruppe = c.get("/api/contracts").json()["bereiche"][0]
    assert gruppe["monatlich"] == 0 and gruppe["vertraege"] == [v[0]["vertraege"][0]["id"]]  # steht dabei, zählt nicht
    assert c.get(f"/api/bereiche/{bereich}").json()["fix_monatlich"] == 0
    assert c.get(f"/api/contracts/{v[0]['vertraege'][0]['id']}").json()["nicht_beruecksichtigt"]
    assert "Mia" not in str(c.get("/api/kalender").json())


def test_buchungen_mit_kennung_der_quelle(c):
    c.post("/api/ausschluesse", json={"buchung_id": finde(c, "Miete 9")})
    with c.app.state.ctx.session_factory() as s:
        speichere_transaktionen(s, s.get(Account, 1), [Transaction(HEUTE, Decimal(7), WG, "Taxi", extern_id="x1")])
        s.commit()
        assert s.scalar(select(TransactionRow).where(TransactionRow.verwendungszweck == "Taxi")).ausgeschlossen
