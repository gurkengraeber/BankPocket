"""Dieselbe Buchung aus Abruf, CSV-Datei und zweitem Konto erkennen – mit erfundenen Beispieldaten."""
from datetime import date
from decimal import Decimal
from itertools import permutations

import pytest

from bankpocket.abgleich import eigene_ibans, zuordnen
from bankpocket.db import Account, TransactionRow
from bankpocket.models import Transaction
from bankpocket.service import speichere_transaktionen, transaction_hash
from test_api import DEPOT_CSV, _csv, _historie, _namen, client, make_account, upload  # noqa: F401

IBAN_A, IBAN_B, IBAN_EIGEN = "DE02100100100000000099", "DE02200200200000000088", "DE02300300300000000077"


def b(wer="", zweck="", iban="", mandat=""):
    return Transaction(date(2026, 9, 20), Decimal("-20"), wer, zweck, iban_gegenpartei=iban, mandatsreferenz=mandat)


def ergebnis(neue, da, eigene=()):
    e = zuordnen(enumerate(neue), enumerate(da), eigene)
    return e.paare, e.fragen


def sitzung(client):  # noqa: F811
    return client.app.state.ctx.session_factory()


def abrufen(client, konto, *txs):  # noqa: F811
    """Ein gewöhnlicher Folgeabruf, nicht der erste."""
    with sitzung(client) as s:
        neu = speichere_transaktionen(s, s.get(Account, konto), list(txs), abgleich="abruf")
        s.commit()
        return neu


def fragen(client):  # noqa: F811
    return client.get("/api/unklar").json()["doppelte"]


def antworten(client, frage, gleich):  # noqa: F811
    r = client.post(f"/api/buchungen/{frage['abgerufen']['id']}/doppelt", json={"gleich": gleich})
    assert r.status_code == 200
    return r.json()


# ---------- Zuordnung ----------
@pytest.mark.parametrize("neu, da", [
    (b("BAECKEREI KARTE", "Kartenzahlung"), b("Bäckerei", "Brot")),  # Name mit Beiwerk
    (b("MUSTER HAUSVERWALTUNG NO", "NK 09"), b("Muster Hausverwaltung Nord GmbH", "Nebenkosten")),  # abgeschnitten
    (b("Kartenzahlung", "Bäckerei Brot"), b("Bäckerei", "Brot")),  # Händler steht im Verwendungszweck
    (b("BW Vertrieb", "Rechnung", IBAN_A), b("Beispielwerke", "Abschlag", "DE02 1001 0010 0000 0000 99")),
    (b("BW Vertrieb", mandat="MR-100"), b("Beispielwerke", mandat="mr100")),
    (b("Zahlungsdienst B", "BESTELLUNG 471199"), b("Shop A", "Bestellung 471199")),
    (b("", "Lastschrift Mitgliedsbeitrag Verein"), b("Sportverein", "Lastschrift Mitgliedsbeitrag Verein")),
    (b("", "Kartenzahlung"), b("", "Kartenzahlung")),  # Wort für Wort gleich
])
def test_sichere_paare(neu, da):
    assert ergebnis([neu], [da]) == ({0: 0}, {})
    assert ergebnis([da], [neu]) == ({0: 0}, {})


@pytest.mark.parametrize("neu, da", [
    (b("Apotheke", "Kartenzahlung"), b("Bäckerei", "Kartenzahlung")),  # gleicher, aber nichtssagender Text
    (b("Apotheke", "Kartenzahlung 20.09.2026 10:15 Karte 1234"), b("Bäckerei", "Kartenzahlung 20.09.2026 10:15 Karte 1234")),
    (b("Apotheke", "Danke für deinen Besuch"), b("Bäckerei", "Danke für deinen Besuch")),
    (b("", "Kartenzahlung"), b("Bäckerei", "Kartenzahlung")),
    (b("PayPal Europe", iban=IBAN_A), b("PayPal Europe", "Ihr Einkauf bei Beispielshop", IBAN_A)),
    (b("Sparen", "Umbuchung", IBAN_A), b("Sparen", "Umbuchung", IBAN_B)),
])
def test_unsichere_werden_zur_frage(neu, da):
    assert ergebnis([neu], [da]) == ({}, {0: [0]})


def test_verschiedene_mandate_sind_nie_dieselbe():
    assert ergebnis([b("Verein", "Beitrag", mandat="M-1")], [b("Verein", "Beitrag", mandat="X-2")]) == ({}, {})


def test_reihenfolge_ist_egal():
    neue = [b("APOTHEKE", "Kartenzahlung"), b("BAECKEREI KARTE", "Kartenzahlung"), b("KIOSK 12", "Kartenzahlung")]
    da = [b("Bäckerei", "Kartenzahlung"), b("Kiosk", "Kartenzahlung")]
    for n in permutations(neue):
        for d in permutations(da):
            e = zuordnen(((t.gegenpartei, t) for t in n), ((t.gegenpartei, t) for t in d))
            assert e.paare == {"BAECKEREI KARTE": "Bäckerei", "KIOSK 12": "Kiosk"} and e.fragen == {}


def test_gleich_gute_paare():
    einkauf = b("Bäckerei", "Brot")
    assert ergebnis([einkauf] * 3, [b("BAECKEREI KARTE")] * 2) == ({0: 0, 1: 1}, {})
    # Welche der beiden Filialen es war, sagt „Shop“ nicht: nicht raten
    paare, offen = ergebnis([b("Shop", "Kartenzahlung")], [b("Shop Nord", "Kartenzahlung"), b("Shop Süd", "Kartenzahlung")])
    assert paare == {} and sorted(offen[0]) == [0, 1]
    # Mehr neue als vorhandene mit verschiedenem Text: Eine wäre es, aber welche?
    paare, offen = ergebnis([b("Shop", "Schuhe"), b("Shop", "Hose")], [b("Shop", "Bestellung")])
    assert paare == {} and offen == {0: [0], 1: [0]}


def test_iban_des_eigenen_kontos_sagt_nichts():
    zeilen = [b(wer, iban=IBAN_EIGEN) for wer in ("Bäckerei", "Apotheke", "Kiosk", "Shop")]
    assert eigene_ibans(zeilen) == {IBAN_EIGEN}
    assert eigene_ibans([b("Vermieter", iban=IBAN_A)] * 5, "DE02 3003 0030 0000 0000 77", None) == {IBAN_EIGEN}
    paare, offen = ergebnis([b("Apotheke", iban=IBAN_EIGEN)], [b("Bäckerei", iban=IBAN_EIGEN)], {IBAN_EIGEN})
    assert paare == {} and offen == {0: [0]}
    assert ergebnis([b("Bäckerei", iban=IBAN_A)], [b("Bäckerei", iban=IBAN_EIGEN)], {IBAN_EIGEN}) == ({0: 0}, {})


# ---------- Abruf ----------
@pytest.mark.parametrize("andersherum", [False, True])
def test_abruf_ordnet_unabhaengig_von_der_reihenfolge_zu(client, andersherum):  # noqa: F811
    konto = make_account(client)
    upload(client, konto, _csv(("20", "Bäckerei", "Kartenzahlung", "-20,00")))
    zeilen = [(20, "APOTHEKE", "Kartenzahlung"), (20, "BAECKEREI KARTE", "Kartenzahlung")]
    assert _historie(client, konto, *(zeilen[::-1] if andersherum else zeilen)) == 1
    assert _namen(client, konto) == ["APOTHEKE", "Bäckerei"] and fragen(client) == []


def test_haendler_im_verwendungszweck(client):  # noqa: F811
    konto = make_account(client)
    upload(client, konto, _csv(("20", "Bäckerei", "Brot", "-20,00")))
    assert _historie(client, konto, (20, "Kartenzahlung", "Apotheke Salbe"), (20, "Kartenzahlung", "Bäckerei Brot")) == 1
    assert _namen(client, konto) == ["Bäckerei", "Kartenzahlung"] and fragen(client) == []


def test_nach_nein_kommt_die_naechste_moegliche(client):  # noqa: F811
    konto = make_account(client)
    upload(client, konto, _csv(("20", "Bäckerei", "Brot", "-20,00"), ("20", "Apotheke", "Salbe", "-20,00")))
    assert abrufen(client, konto, b("Zahlung 1"), b("Zahlung 2")) == 2
    offen = fragen(client)
    assert len(offen) == 2 and len({f["datei"]["id"] for f in offen}) == 2  # nicht beide nach derselben
    assert antworten(client, offen[0], False)["weiter"]
    neu = next(f for f in fragen(client) if f["abgerufen"]["id"] == offen[0]["abgerufen"]["id"])
    assert neu["datei"]["id"] == offen[1]["datei"]["id"]
    antworten(client, neu, True)
    # Die andere fragte nach derselben Zeile. Sie kann es nicht mehr sein, also die nächste
    (rest,) = fragen(client)
    assert rest["datei"]["id"] == offen[0]["datei"]["id"]
    assert not antworten(client, rest, False)["weiter"]
    assert fragen(client) == [] and len(_namen(client, konto)) == 3


def test_zwei_abgerufene_fragen_nach_derselben_zeile(client):  # noqa: F811
    konto = make_account(client)
    upload(client, konto, _csv(("20", "Bäckerei", "Brot", "-20,00")))
    abrufen(client, konto, b("Zahlung 1"), b("Zahlung 2"))
    offen = fragen(client)
    assert len(offen) == 2
    antworten(client, offen[0], False)
    (rest,) = fragen(client)
    antworten(client, rest, True)
    assert fragen(client) == [] and len(_namen(client, konto)) == 2


@pytest.mark.parametrize("gefragt", [False, True])
def test_verbundene_buchung_bleibt_beiden_quellen_bekannt(client, gefragt):  # noqa: F811
    konto = make_account(client)
    datei = _csv(("20", "Bäckerei", "Brot", "-20,00"))
    upload(client, konto, datei)
    vom_abruf = b("Zahlung 1" if gefragt else "BAECKEREI KARTE")
    abrufen(client, konto, vom_abruf)
    if gefragt:
        antworten(client, *fragen(client), True)
    for _ in range(2):
        assert abrufen(client, konto, vom_abruf) == 0
        r = upload(client, konto, datei)
        assert (r["importiert"], r["duplikate"], r["unsicher"]) == (0, 1, [])
    assert _namen(client, konto) == ["Bäckerei"]
    # Ein zweiter Einkauf am selben Tag ist trotzdem neu
    assert abrufen(client, konto, vom_abruf, vom_abruf) == 1


def test_datei_nach_dem_abruf_merkt_sich_die_zeile(client):  # noqa: F811
    konto = make_account(client)
    abrufen(client, konto, Transaction(date(2026, 9, 20), Decimal("-20"), "BAECKEREI KARTE", "", rohdaten="{}"))
    datei = _csv(("20", "Bäckerei", "Brot", "-20,00"))
    assert upload(client, konto, datei)["duplikate"] == 1
    with sitzung(client) as s:
        (r,) = s.query(TransactionRow).filter_by(account_id=konto)
        assert r.gegenpartei == "BAECKEREI KARTE" and len(r.kennungen.split("\n")) == 1
    # Eine zweite, ähnliche Zeile kann diese Buchung nicht mehr sein
    r = upload(client, konto, _csv(("20", "Bäckerei", "Brot", "-20,00"), ("20", "Bäckerei", "Kuchen", "-20,00")))
    assert (r["importiert"], r["duplikate"]) == (1, 1)


def test_quelle_mit_eigener_nummer_erkennt_csv_zeilen(client):  # noqa: F811
    konto = make_account(client)
    upload(client, konto, _csv(("20", "Bäckerei", "Brot", "-20,00")))
    t = Transaction(date(2026, 9, 20), Decimal("-20"), "BAECKEREI KARTE", "", extern_id="eb-1", rohdaten="{}")
    assert abrufen(client, konto, t) == 0 and abrufen(client, konto, t) == 0
    assert _namen(client, konto) == ["Bäckerei"]


# ---------- Gleicher Text ----------
def test_waehrung_und_mandat_unterscheiden_buchungen(client):  # noqa: F811
    konto = make_account(client)
    kopf = "Datum;Name;Verwendungszweck;Betrag;Währung;Mandatsreferenz\n"
    zeilen = [f"01.09.2026;Shop;Kauf;-10,00;{w};{m}\n" for w, m in (("EUR", "M-1"), ("USD", "M-1"), ("EUR", "X-2"))]
    for z in zeilen:
        assert upload(client, konto, (kopf + z).encode())["importiert"] == 1
    r = upload(client, konto, (kopf + "".join(reversed(zeilen))).encode())
    assert (r["importiert"], r["duplikate"], r["unsicher"]) == (0, 3, [])
    # alle in einer Datei, danach einzeln
    konto = make_account(client)
    assert upload(client, konto, (kopf + "".join(zeilen)).encode())["importiert"] == 3
    for z in zeilen:
        assert upload(client, konto, (kopf + z).encode())["duplikate"] == 1


def test_buchungen_von_vor_dem_update_bleiben_bekannt(client):  # noqa: F811
    konto = make_account(client)
    txs = [b("Shop", "Kauf", IBAN_A, "M-1"), b("Shop", "Kauf", IBAN_A, "M-1")]
    with sitzung(client) as s:
        s.add_all(TransactionRow(account_id=konto, buchungsdatum=t.buchungsdatum, betrag=t.betrag, gegenpartei=t.gegenpartei,
                                 verwendungszweck=t.verwendungszweck, hash=transaction_hash(konto, t, n), kennungen=None,
                                 doppelt_weitere=None) for n, t in enumerate(txs))
        s.commit()
    assert abrufen(client, konto, *txs) == 0


# ---------- Konten zusammenführen ----------
def test_zusammenfuehren_verschluckt_keine_buchung(client):  # noqa: F811
    alt, neu = make_account(client), make_account(client)
    datei = _csv(("20", "Bäckerei", "Brot", "-20,00"), ("21", "Kiosk", "Zeitung", "-20,00"))
    upload(client, alt, datei)
    abrufen(client, neu, b("Apotheke", "Salbe"), Transaction(date(2026, 9, 21), Decimal("-20"), "KIOSK 12", "", rohdaten="{}"))
    r = client.post(f"/api/accounts/{alt}/zusammenfuehren", json={"ziel_id": neu}).json()
    assert (r["uebernommen"], r["doppelt"], r["fragen"]) == (2, 1, 1)
    assert _namen(client, neu) == ["Apotheke", "Bäckerei", "Kiosk"]
    (f,) = fragen(client)
    assert {f["abgerufen"]["gegenpartei"], f["datei"]["gegenpartei"]} == {"Apotheke", "Bäckerei"}
    antworten(client, f, False)
    # Das Ziel erkennt den Abruf und die alte Datei wieder
    assert abrufen(client, neu, b("Apotheke", "Salbe"), Transaction(date(2026, 9, 21), Decimal("-20"), "KIOSK 12", "")) == 0
    assert upload(client, neu, datei)["duplikate"] == 2


def test_zusammenfuehren_nach_frueherem_umzug_mit_gleicher_datei(client):  # noqa: F811
    datei = _csv(("20", "Bäckerei", "Brot", "-20,00"))
    ziel = make_account(client)
    for _ in range(3):  # dieselbe Datei kommt über mehrere Konten herein, deren Nummer sich wiederholen kann
        alt = make_account(client)
        upload(client, alt, datei)
        assert client.post(f"/api/accounts/{alt}/zusammenfuehren", json={"ziel_id": ziel}).status_code == 200
    assert _namen(client, ziel) == ["Bäckerei"] and fragen(client) == []


def test_zusammenfuehren_nur_bei_gleicher_waehrung(client):  # noqa: F811
    dollar, bar = make_account(client), make_account(client, quelle="manuell")
    upload(client, dollar, b"Date,Description,Amount,Currency\n2026-09-01,Shop,-10.00,USD\n")
    client.post(f"/api/accounts/{bar}/transactions", json={"datum": "2026-09-01", "betrag": "100"})
    r = client.post(f"/api/accounts/{dollar}/zusammenfuehren", json={"ziel_id": bar})
    assert r.status_code == 422 and "USD" in r.json()["detail"]
    with sitzung(client) as s:  # so könnte es von früher noch dastehen
        s.add(TransactionRow(account_id=bar, buchungsdatum=date(2026, 9, 2), betrag=Decimal("-10"), waehrung="USD", hash="usd"))
        s.commit()
    stand = next(k["saldo"] for g in client.get("/api/accounts").json()["gruppen"] for k in g["konten"] if k["id"] == bar)
    assert stand == 100


# ---------- Dateien ----------
def test_betrag_in_euro_geht_vor(client):  # noqa: F811
    from bankpocket import waehrung
    from bankpocket.csv_import import parse_transactions
    (t,) = parse_transactions("Datum;Name;Betrag;Betrag (EUR);Währung\n01.09.2026;Shop;-10,00;-9,20;USD\n".encode())
    assert (t.betrag, t.waehrung) == (Decimal("-9.20"), "EUR")
    assert waehrung.aus_rohdaten(t.rohdaten) == "USD"  # früher wurde daraus „Betrag“ gespeichert, also -10 US-Dollar
    (t,) = parse_transactions("Datum;Name;Betrag;Betrag (EUR);Währung\n01.09.2026;Shop;-10,00;;USD\n".encode())
    assert (t.betrag, t.waehrung) == (Decimal("-10"), "USD")


def _depot(client):  # noqa: F811
    konto = client.post("/api/accounts", json={"name": "Depot", "quelle": "csv", "typ": "giro", "gruppe": "Tägliche Konten"}).json()["id"]
    assert upload(client, konto, DEPOT_CSV)["depot"]
    return konto


def test_depot_nennt_zeilen_ohne_stueckzahl_und_kennnummer(client):  # noqa: F811
    konto = _depot(client)
    luecke = DEPOT_CSV.replace(b"RENTEN FONDS;A40SPN;Fonds;5,00;", b"RENTEN FONDS;;Fonds;;")
    assert luecke != DEPOT_CSV
    r = upload(client, konto, luecke)
    assert r["importiert"] == 0 and r["unlesbar"] == ["RENTEN FONDS"]


def test_depot_behaelt_seine_waehrung(client):  # noqa: F811
    konto = _depot(client)
    vorher = client.get(f"/api/accounts/{konto}/positionen").json()
    dollar = DEPOT_CSV.replace(b";EUR", b";USD")
    r = client.post(f"/api/accounts/{konto}/import", files={"file": ("depot.csv", dollar)})
    assert r.status_code == 422 and "EUR" in r.json()["detail"]
    assert client.get(f"/api/accounts/{konto}/positionen").json() == vorher
