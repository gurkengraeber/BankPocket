"""Andere Währungen werden angezeigt, zählen aber in keiner Summe mit – mit erfundenen Beispieldaten."""
import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from bankpocket.api import create_app
from bankpocket.config import Settings
from bankpocket.csv_import import parse_depot, parse_transactions
from bankpocket.db import Account, Balance, Connection, ContractRow, TransactionRow, make_sessionmaker
from bankpocket.fetchers.enablebanking import umsatz
from bankpocket.models import Transaction
from bankpocket.service import speichere_transaktionen, sync_contracts
from bankpocket.waehrung import aus_rohdaten, kuerzel
from test_api import DEPOT_CSV

HEUTE = date(2026, 10, 1)


@pytest.fixture
def app(tmp_path):
    a = create_app(Settings(data_dir=tmp_path, auth=False, scheduler=False), today=lambda: HEUTE)
    return a.state.ctx.session_factory, TestClient(a)


def konto(s, waehrung="EUR", saldo=100, quelle="wise", **mehr):
    k = Account(name=f"Konto {waehrung}", quelle=quelle, typ="giro", gruppe="Tägliche Konten", waehrung=waehrung, **mehr)
    s.add(k)
    s.flush()
    if saldo is not None:
        s.add(Balance(account_id=k.id, datum=HEUTE, saldo=saldo))
    return k


def neues_konto(c):
    return c.post("/api/accounts", json={"name": "CSV", "quelle": "csv", "typ": "giro", "gruppe": "Tägliche Konten"}).json()["id"]


def hochladen(c, nr, datei):
    r = c.post(f"/api/accounts/{nr}/import", files={"file": ("e.csv", datei.encode() if isinstance(datei, str) else datei)})
    assert r.status_code == 200, r.text
    return r.json()


def test_summen_und_analysen_rechnen_nur_in_euro(app):
    S, c = app
    with S() as s:
        for w in ("EUR", "USD"):
            k = konto(s, w)
            speichere_transaktionen(s, k, [Transaction(date(2026, 9, 15), Decimal("-10"), f"Laden {w}", "Einkauf")])
        dollar = k.id
        s.commit()
        fremde = s.scalar(select(TransactionRow.id).where(TransactionRow.account_id == dollar))
    d = c.get("/api/accounts").json()
    taeglich = next(g for g in d["gruppen"] if g["name"] == "Tägliche Konten")
    assert (d["gesamtsumme"], d["fremd"]) == (100, [{"waehrung": "USD", "summe": 100}])
    assert (taeglich["summe"], taeglich["fremd"]) == (100, d["fremd"])
    monat = c.get("/api/analysen/monat?monat=2026-09").json()
    assert monat["ausgaben"] == 10
    v = c.get("/api/analysen/vermoegen").json()
    assert (v["aktuell"], v["fremd"]) == (100, d["fremd"])
    assert c.get(f"/api/analysen/vermoegen?konto={dollar}").json()["aktuell"] == 100
    b = c.get(f"/api/buchungen/{fremde}").json()
    assert (b["betrag"], b["waehrung"]) == (-10, "USD")
    assert len(c.get("/api/buchungen").json()["buchungen"]) == 2
    assert len(c.get("/api/buchungen?nur_euro=true").json()["buchungen"]) == 1
    assert c.post(f"/api/buchungen/{fremde}/vertrag", json={"turnus": "monatlich"}).status_code == 422
    eigene = [t["id"] for t in c.get("/api/buchungen?nur_euro=true").json()["buchungen"]]
    vertrag = c.post(f"/api/buchungen/{eigene[0]}/vertrag", json={"turnus": "monatlich"}).json()["id"]
    assert c.patch(f"/api/buchungen/{fremde}", json={"contract_id": vertrag}).status_code == 422
    with S() as s:  # auch als Rückzahlung nicht
        s.get(TransactionRow, fremde).betrag = 10
        s.commit()
    assert c.post(f"/api/contracts/{vertrag}/rueckzahlungen", json={"buchung_id": fremde}).status_code == 422
    with S() as s:
        s.get(TransactionRow, fremde).betrag = -10
        s.commit()
    # „Unklare Buchungen“ zählt Euro und Dollar desselben Händlers nicht zusammen
    with S() as s:
        for r in s.scalars(select(TransactionRow)):
            r.gegenpartei, r.verwendungszweck = "Xyzzy", ""
        s.commit()
    assert sorted((g["waehrung"], g["summe"]) for g in c.get("/api/unklar").json()["gruppen"]) == [("EUR", -10), ("USD", -10)]


def test_vertraege_und_umbuchungen_nur_in_einer_waehrung(app):
    S, _ = app
    with S() as s:
        euro, dollar = konto(s), konto(s, "USD")
        for k, name in ((euro, "Musikdienst"), (dollar, "Videodienst")):
            speichere_transaktionen(s, k, [Transaction(HEUTE - timedelta(days=30 * m + 5), Decimal("-9.99"), name, "Abo") for m in range(5)])
        speichere_transaktionen(s, euro, [Transaction(HEUTE, Decimal("-50"), "Wise", "Umbuchung eigene Konten")])
        speichere_transaktionen(s, dollar, [Transaction(HEUTE, Decimal("50"), "Wise", "Umbuchung eigene Konten")])
        sync_contracts(s, HEUTE)
        assert [v.name for v in s.scalars(select(ContractRow))] == ["Musikdienst"]
        from bankpocket.umbuchungen import automatisch_paaren, vorschlaege
        assert automatisch_paaren(s) == 0 and vorschlaege(s) == []


def test_waehrung_je_buchung_bei_enable_banking():
    e = {"entry_reference": "1", "transaction_amount": {"amount": "12.50", "currency": "USD"},
         "credit_debit_indicator": "DBIT", "booking_date": "2026-09-01", "creditor": {"name": "Beispielshop"}}
    assert umsatz(e).waehrung == "USD"


PAYPAL = ("Datum;Name;Betrag;Währung\n01.09.2026;Shop A;-10,00;USD\n01.09.2026;Umrechnung;10,00;USD\n"
          "01.09.2026;Umrechnung;-9,20;EUR\n")


def test_csv_mit_mehreren_waehrungen(app):
    S, c = app
    nr = neues_konto(c)
    assert hochladen(c, nr, PAYPAL)["importiert"] == 3
    assert hochladen(c, nr, PAYPAL)["importiert"] == 0
    with S() as s:
        assert s.get(Account, nr).waehrung == "EUR"
        assert sorted((t.betrag, t.waehrung) for t in s.scalars(select(TransactionRow))) == [
            (-10, "USD"), (Decimal("-9.20"), "EUR"), (10, "USD")]
    assert c.get("/api/analysen/monat?monat=2026-09").json()["ausgaben"] == 9.2


def test_neues_csv_konto_uebernimmt_die_waehrung_der_datei(app):
    S, c = app
    nr = neues_konto(c)
    hochladen(c, nr, "Date,Description,Amount,Currency,Balance\n2026-09-01,Shop,-10.00,usd,90.00\n")
    d = c.get("/api/accounts").json()
    assert (d["gesamtsumme"], d["fremd"]) == (0, [{"waehrung": "USD", "summe": 90}])
    assert c.get(f"/api/accounts/{nr}/verlauf").json()["waehrung"] == "USD"


def test_betragsspalte_in_euro_geht_der_waehrungsspalte_vor():
    (t,) = parse_transactions(b"Date,Payee Name,Amount (EUR),Currency\n2026-09-01,Shop,-9.20,USD\n", ",")
    assert t.waehrung == "EUR"


def test_depotuebersicht_in_anderer_waehrung(app):
    S, c = app
    zeile = "RENTEN FONDS;A40SPN;Fonds;5,00;50,00;EUR;250,00;EUR;40,00;EUR;01.10.2026 11:00:00;Fondsgesellschaft;200,00;EUR"
    text_ = DEPOT_CSV.decode()
    assert zeile in text_
    gemischt = parse_depot(text_.replace(zeile, zeile.replace("200,00;EUR", "200,00;USD")).encode())
    assert ([p["name"] for p in gemischt["positionen"]], gemischt["unlesbar"]) == (["WELT ETF 1C"], ["RENTEN FONDS (USD)"])
    kurs = parse_depot(text_.replace(zeile, zeile.replace("50,00;EUR", "55,00;USD", 1).replace("40,00;EUR", "44,00;USD")).encode())
    p = kurs["positionen"][1]
    assert (p["wert"], p["kurs"], p["einstand"], kurs["unlesbar"]) == (200, 40, None, [])

    nr = neues_konto(c)
    hochladen(c, nr, text_.replace(";EUR", ";USD"))
    d = c.get("/api/accounts").json()
    assert (d["gesamtsumme"], d["fremd"]) == (0, [{"waehrung": "USD", "summe": 700}])
    sparen = c.get("/api/sparen").json()
    assert (sparen["erspartes"], sparen["fremd"]) == (0, d["fremd"])


def test_fruehere_buchungen_bekommen_ihre_waehrung_beim_start(tmp_path):
    url = f"sqlite:///{tmp_path / 'alt.db'}"
    with make_sessionmaker(url)() as s:
        s.add(verb := Connection(art="enablebanking", bank="paypal", name="PayPal", blz="", server_url="", login_enc="x", pin_enc="y"))
        s.flush()
        pp, usd, csv, bar = (konto(s, quelle="paypal", connection_id=verb.id), konto(s, "USD", connection_id=verb.id),
                             konto(s, quelle="csv"), konto(s, quelle="manuell"))
        eb = json.dumps({"transaction_amount": {"amount": "5", "currency": "USD"}})
        for i, (k, roh) in enumerate([(pp, eb), (pp, ""), (usd, ""), (csv, json.dumps([["Betrag", "5"], ["Währung", "CHF"]], ensure_ascii=False)),
                                      (bar, ""), (pp, "kein JSON")]):
            s.add(TransactionRow(account_id=k.id, buchungsdatum=HEUTE, betrag=-5, hash=str(i), rohdaten=roh))
        s.commit()
        s.execute(text("UPDATE transactions SET waehrung = NULL"))
        s.commit()
        csv_id = csv.id
    for _ in range(2):  # auch ein zweiter Start ändert nichts mehr
        with make_sessionmaker(url)() as s:
            assert list(s.scalars(select(TransactionRow.waehrung).order_by(TransactionRow.id))) == ["USD", "EUR", "USD", "CHF", "EUR", "EUR"]
            assert s.get(Account, csv_id).waehrung == "CHF"


def test_kuerzel():
    assert [kuerzel(x) for x in ("usd", " € ", "$", "Prozent", "%", "", None, "USDT")] == ["USD", "EUR", "USD", None, None, None, None, "USDT"]
    assert aus_rohdaten('[["Betrag", "1"]]') is None
