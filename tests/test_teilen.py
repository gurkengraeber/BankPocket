"""Gemeinsame Kasse: Mitglieder, Konten aus dem privaten Bankzugang, Beiträge – mit erfundenen Beispieldaten."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bankpocket.api import create_app
from bankpocket.config import Settings
from bankpocket.db import Account, Connection, TransactionRow
from bankpocket.fetchers.base import FetchedAccount, FetchResult
from bankpocket.models import Transaction
from bankpocket.personen import KontoZiel
from conftest import passwort_setzen

HEUTE = date(2026, 10, 1)
PW, PW_ANNA = "ein-langes-passwort", "annas-langes-passwort"
GIRO, GEMEINSAM, ANNAS = "DE02100100100000000001", "DE02100100100000000002", "DE02100100100000000003"


def b(tag, betrag, partei, iban="", zweck=""):
    return Transaction(HEUTE - timedelta(days=tag), betrag, partei, zweck, iban)


class Bank:
    """Liefert je Verbindung die Konten, die im Test gerade eingestellt sind."""
    konten: dict = {}
    letzte: dict = {}

    def __init__(self, *, kasse, verbindung_id, letzte_buchung, **_):
        self.nr = (kasse, verbindung_id)
        Bank.letzte[self.nr] = letzte_buchung

    def abrufen(self):
        return FetchResult(konten=[FetchedAccount(kontonummer=iban[-4:], iban=iban, name=name, typ="giro", saldo=saldo,
                                                  transaktionen=list(tx)) for name, iban, saldo, tx in Bank.konten[self.nr]])


def app_bauen(tmp_path):
    return create_app(Settings(data_dir=tmp_path, scheduler=False), today=lambda: HEUTE, quellen={"probe": Bank})


def verbinden(ctx):
    with ctx.session_factory() as s:
        v = Connection(art="probe", bank="probe", name="Probebank", blz="", server_url="",
                       login_enc=ctx.vault.encrypt("x"), pin_enc=ctx.vault.encrypt("y"))
        s.add(v)
        s.commit()
        assert ctx.manager.ausfuehren(v.id) == "ok"


@pytest.fixture
def wg(tmp_path):
    """Max (Kasse 1, Giro + Gemeinschaftskonto) und Anna (Kasse 2, eigenes Giro)."""
    app = app_bauen(tmp_path)
    passwort_setzen(app, PW)
    ich, anna = TestClient(app), TestClient(app)
    ich.post("/api/login", json={"passwort": PW})
    token = ich.post("/api/personen", json={"name": "Anna", "eigener_name": "Max"}).json()["token"]
    assert anna.post("/api/einladung/annehmen", json={"token": token, "passwort": PW_ANNA}).status_code == 200
    Bank.konten = {
        (1, 1): [("Giro", GIRO, 1000, [b(5, -800, "Max und Anna", GEMEINSAM), b(3, -20, "Beispielladen Nord")]),
                 ("Gemeinsam", GEMEINSAM, 700, [b(5, 800, "Max", GIRO, "Gehalt"), b(4, 300, "Anna", ANNAS), b(2, -400, "Vermieter Muster")])],
        (2, 1): [("Annas Giro", ANNAS, 50, [b(4, -300, "Max und Anna", GEMEINSAM)])]}
    for ctx in app.state.kassen.alle():
        verbinden(ctx)
    return app, ich, anna


def kopf(nr):
    return {"X-Kasse": str(nr)}


def konten(c, nr):
    r = c.get("/api/accounts", headers=kopf(nr))
    assert r.status_code == 200, r.text
    return {k["name"]: k for g in r.json()["gruppen"] for k in g["konten"]}


def buchungen(c, nr):
    return {(x["konto_name"], x["gegenpartei"]): x for x in c.get("/api/buchungen", headers=kopf(nr)).json()["buchungen"]}


def haushalt(ich, mitglieder=(2,)):
    r = ich.post("/api/kassen", headers=kopf(1), json={"name": "Haushalt", "mitglieder": list(mitglieder)})
    assert r.status_code == 201, r.text
    return r.json()["nr"]


def teilen(app, c, nr, privat, konto, **mehr):
    r = c.post(f"/api/kassen/{nr}/konten", headers=kopf(privat), json={"konto_id": konto, **mehr})
    assert r.status_code == 201, r.text
    assert app.state.kassen.finden(privat).manager.warte_auf_ende(10)
    return r.json()


def test_ohne_gemeinsame_kasse_bleibt_alles_wie_bisher(wg):
    app, ich, anna = wg
    assert buchungen(ich, 1)[("Giro", "Max und Anna")]["intern"]  # Umbuchung zwischen eigenen Konten
    assert not buchungen(anna, 2)[("Annas Giro", "Max und Anna")]["kategorie"] == "Beitrag"
    assert "Beitrag" not in ich.get("/api/kategorien").json()["ausgabe"]
    assert [k["name"] for k in ich.get("/api/auth").json()["kassen"]] == ["Privat"]


def test_konto_in_die_gemeinsame_kasse(wg, tmp_path):
    app, ich, anna = wg
    nr = haushalt(ich)
    assert ich.get("/api/auth").json()["kassen"] == [{"nr": 1, "name": "Privat", "gemeinsam": False},
                                                     {"nr": nr, "name": "Haushalt", "gemeinsam": True}]
    assert [k["name"] for k in ich.get("/api/kassen/auswahl", headers=kopf(nr)).json()] == ["Giro", "Gemeinsam"]
    r = teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    assert r == {"kasse": 1, "gestartet": [1]}
    # beide sehen dasselbe Konto mit Umsätzen, aber nichts aus den privaten Kassen
    for c in (ich, anna):
        assert list(konten(c, nr)) == ["Gemeinsam"]
        k = konten(c, nr)["Gemeinsam"]
        assert (k["saldo"], k["geliefert_von"], k["stand_setzbar"], k["connection_id"]) == (700, "Max", False, None)
        assert len(buchungen(c, nr)) == 3
    assert anna.get("/api/accounts", headers=kopf(1)).status_code == 404 and list(konten(anna, 2)) == ["Annas Giro"]
    assert anna.get("/api/verbindungen", headers=kopf(nr)).json() == []
    # Geld von Mitgliedern ist ein Beitrag, auch wenn „Gehalt“ im Verwendungszweck steht
    hier = buchungen(anna, nr)
    assert [hier[("Gemeinsam", p)]["kategorie"] for p in ("Max", "Anna")] == ["Beitrag", "Beitrag"]
    assert not hier[("Gemeinsam", "Max")]["intern"] and not hier[("Gemeinsam", "Max")]["kategorie_manuell"]
    # und bei Anna eine Ausgabe „Beitrag“, ohne dass sie etwas tun muss
    ihre = buchungen(anna, 2)[("Annas Giro", "Max und Anna")]
    assert (ihre["kategorie"], ihre["intern"]) == ("Beitrag", False)
    # privat ausgeblendet, zählt nicht mehr
    privat = konten(ich, 1)["Gemeinsam"]
    assert (privat["aktiv"], privat["abgegeben_an"]) == (False, "Haushalt")
    assert ich.patch(f"/api/accounts/{privat['id']}", headers=kopf(1), json={"aktiv": True}).status_code == 409
    # neue Umsätze gehen nur noch in die gemeinsame Kasse, der eigene Beitrag zählt privat als Ausgabe
    Bank.konten[(1, 1)][0][3].append(b(0, -500, "Max und Anna", GEMEINSAM))
    Bank.konten[(1, 1)][1][3].append(b(0, 500, "Max", GIRO))
    anzahl = lambda c, k: len(c.get("/api/buchungen", headers=kopf(k)).json()["buchungen"])  # noqa: E731
    vorher = anzahl(ich, 1)
    assert app.state.kassen.finden(1).manager.ausfuehren(1) == "ok"
    assert Bank.letzte[(1, 1)][GEMEINSAM] == HEUTE - timedelta(days=2)  # aus der gemeinsamen Kasse gelesen
    assert (anzahl(ich, 1), anzahl(ich, nr)) == (vorher + 1, 4)
    neu = ich.get("/api/buchungen", headers=kopf(1)).json()["buchungen"][0]
    assert (neu["betrag"], neu["kategorie"], neu["intern"]) == (-500, "Beitrag", False)
    # übersteht einen Neustart
    neu_app = app_bauen(tmp_path)
    c = TestClient(neu_app, cookies=ich.cookies)
    assert konten(c, nr)["Gemeinsam"]["geliefert_von"] == "Max" and neu_app.state.kassen.finden(1).manager.ausfuehren(1) == "ok"
    assert anzahl(c, nr) == 4


def test_verlauf_loeschen(wg):
    app, ich, _ = wg
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"], verlauf_loeschen=True)
    assert set(buchungen(ich, 1)) == {("Giro", "Max und Anna"), ("Giro", "Beispielladen Nord")}
    beitrag = buchungen(ich, 1)[("Giro", "Max und Anna")]
    assert (beitrag["kategorie"], beitrag["intern"], beitrag["gegenbuchung_id"]) == ("Beitrag", False, None)
    assert len(buchungen(ich, nr)) == 3


def test_eigene_wahl_geht_vor(wg):
    app, ich, anna = wg
    t = buchungen(anna, 2)[("Annas Giro", "Max und Anna")]
    anna.patch(f"/api/buchungen/{t['id']}", headers=kopf(2), json={"kategorie": "Miete"})
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    assert buchungen(anna, 2)[("Annas Giro", "Max und Anna")]["kategorie"] == "Miete"


def test_zurueckholen(wg):
    app, ich, anna = wg
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    dort = konten(ich, nr)["Gemeinsam"]["id"]
    assert ich.delete(f"/api/accounts/{dort}", headers=kopf(nr)).status_code == 409
    assert anna.delete(f"/api/kassen/{nr}/konten/{dort}", headers=kopf(2)).status_code == 422
    assert ich.delete(f"/api/kassen/{nr}/konten/{dort}", headers=kopf(nr)).status_code == 204
    Bank.konten[(1, 1)][1][3].append(b(0, -9, "Beispielcafé"))
    app.state.kassen.finden(1).manager.ausfuehren(1)
    assert konten(ich, 1)["Gemeinsam"]["aktiv"] and ("Gemeinsam", "Beispielcafé") in buchungen(ich, 1)
    assert len(buchungen(ich, nr)) == 3 and konten(ich, nr)["Gemeinsam"]["geliefert_von"] is None
    # wieder zuordnen findet dasselbe Konto dort wieder und verdoppelt nichts
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    assert list(konten(ich, nr)) == ["Gemeinsam"] and len(buchungen(ich, nr)) == 4


def test_beide_haben_das_konto_im_zugang(wg):
    app, ich, anna = wg
    Bank.konten[(2, 1)].append(("Unser Konto", GEMEINSAM, 700, [b(2, -400, "VERMIETER MUSTER/anders geschrieben")]))
    app.state.kassen.finden(2).manager.ausfuehren(1)
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    assert buchungen(anna, 2)[("Annas Giro", "Max und Anna")]["intern"]  # bei ihr ist es noch ein eigenes Konto
    teilen(app, anna, nr, 2, konten(anna, 2)["Unser Konto"]["id"])
    assert list(konten(ich, nr)) == ["Gemeinsam"] and len(buchungen(ich, nr)) == 3  # nur Max liefert
    # geht Max, übernimmt Annas Zugang
    assert ich.delete(f"/api/kassen/{nr}/mitglieder/1", headers=kopf(1)).status_code == 204
    assert konten(anna, nr)["Gemeinsam"]["geliefert_von"] == "Anna"
    assert ich.get("/api/accounts", headers=kopf(nr)).status_code == 404
    assert anna.get("/api/kassen", headers=kopf(2)).json()["kassen"][0]["verwalten"]


def test_nur_mitglieder_und_verwalter(wg):
    app, ich, anna = wg
    nr = haushalt(ich, mitglieder=())
    assert anna.get("/api/accounts", headers=kopf(nr)).status_code == 404
    eigenes = konten(anna, 2)["Annas Giro"]["id"]
    for methode, pfad, body in (("PATCH", f"/{nr}", {"name": "x"}), ("DELETE", f"/{nr}", None), ("DELETE", f"/{nr}/mitglieder/1", None),
                                ("POST", f"/{nr}/mitglieder", {"person_id": 2}), ("POST", f"/{nr}/konten", {"konto_id": eigenes}),
                                ("POST", "/1/konten", {"konto_id": eigenes}), ("DELETE", "/1", None)):
        assert anna.request(methode, f"/api/kassen{pfad}", headers=kopf(2), json=body).status_code == 422, pfad
    assert ich.post(f"/api/kassen/{nr}/mitglieder", headers=kopf(1), json={"person_id": 9}).status_code == 422
    assert ich.post(f"/api/kassen/{nr}/mitglieder", headers=kopf(1), json={"person_id": 2}).status_code == 201
    assert anna.get("/api/accounts", headers=kopf(nr)).status_code == 200
    assert anna.patch(f"/api/kassen/{nr}", headers=kopf(2), json={"name": "x"}).status_code == 422  # Mitglied, nicht Verwalter
    assert ich.post("/api/verbindungen", headers=kopf(nr), json={"bank": "ing", "login": "a", "pin": "b"}).status_code == 409
    assert ich.post("/api/kassen", headers=kopf(1), json={"name": "  "}).status_code == 422


def test_aufloesen_und_person_entfernen(wg, tmp_path):
    app, ich, anna = wg
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    zweite = anna.post("/api/kassen", headers=kopf(2), json={"name": "Urlaub", "mitglieder": [1]}).json()["nr"]
    teilen(app, anna, zweite, 2, konten(anna, 2)["Annas Giro"]["id"])
    assert ich.delete("/api/personen/2", headers=kopf(1)).status_code == 204
    # Annas Kasse „Urlaub“ übernimmt Max, ihr Konto bleibt dort mit Historie stehen
    assert konten(ich, zweite)["Annas Giro"]["geliefert_von"] is None and len(buchungen(ich, zweite)) == 1
    assert ich.delete(f"/api/kassen/{nr}", headers=kopf(1)).status_code == 204
    assert (tmp_path / "kassen" / f"{nr}.entfernt" / "bankpocket.db").exists() and (tmp_path / "kassen" / "2.entfernt").exists()
    assert konten(ich, 1)["Gemeinsam"]["aktiv"]
    with app.state.zentrale.session_factory() as z:
        assert not list(z.scalars(select(KontoZiel)))
    assert app.state.kassen.finden(1).manager.ausfuehren(1) == "ok"


def test_verbindung_entfernen_loest_die_zuordnung(wg):
    app, ich, _ = wg
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    assert ich.delete("/api/verbindungen/1", headers=kopf(1)).status_code == 204
    k = konten(ich, nr)["Gemeinsam"]
    assert k["geliefert_von"] is None and k["stand_setzbar"] and len(buchungen(ich, nr)) == 3


def test_aktualisieren_und_uebersicht_in_der_gemeinsamen_kasse(wg):
    app, ich, anna = wg
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    u, ihre = (c.get("/api/uebersicht", headers=kopf(nr)).json() for c in (ich, anna))
    assert (u["abruf_kasse"], [v["id"] for v in u["verbindungen"]]) == (1, [1]) and ihre["verbindungen"] == []
    assert u["letzte_aktualisierung"] == ihre["letzte_aktualisierung"] is not None
    assert anna.post("/api/aktualisieren", headers=kopf(nr)).json() == {"kasse": None, "gestartet": []}
    assert ich.post("/api/aktualisieren", headers=kopf(nr)).json() == {"kasse": 1, "gestartet": [1]}
    assert app.state.kassen.finden(1).manager.warte_auf_ende(10)
    with app.state.kassen.finden(1).session_factory() as s:
        s.get(Connection, 1).status = "freigabe_noetig"
        s.commit()
    assert ich.get("/api/uebersicht", headers=kopf(nr)).json()["banner"][0]["link"] == "/?kasse=1#/verbindung/1"
    assert anna.get("/api/uebersicht", headers=kopf(nr)).json()["banner"] == []


def test_push_nennt_die_kasse_und_erreicht_alle_mitglieder(wg):
    app, ich, anna = wg
    nr = haushalt(ich)
    for c, n in ((ich, "max"), (anna, "anna")):
        c.post("/api/push/abo", headers=kopf(nr), json={"endpoint": f"https://push.example/{n}", "keys": {"p256dh": "a", "auth": "b"}})
    gesendet, melder = [], app.state.kassen.finden(nr).notifier
    melder._sender = lambda abo, p: gesendet.append((abo.endpoint[-4:], p["kasse"]))
    melder.asynchron = False
    melder.push({"titel": "x"})
    assert sorted(gesendet) == [("/max", nr), ("anna", nr)]


def test_fehler_beim_liefern_geht_nicht_verloren(wg, monkeypatch):
    app, ich, _ = wg
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    Bank.konten[(1, 1)][1][3].append(b(0, -9, "Beispielcafé"))
    ziel, privat = app.state.kassen.finden(nr).manager, app.state.kassen.finden(1).manager
    with monkeypatch.context() as m:
        m.setattr(ziel, "annehmen", lambda *a, **k: 1 / 0)
        assert privat.ausfuehren(1) == "fehler"
    assert privat.ausfuehren(1) == "ok" and ("Gemeinsam", "Beispielcafé") in buchungen(ich, nr)


def test_konten_gleicher_nummer_werden_nicht_verwechselt(wg):
    app, ich, _ = wg
    nr = haushalt(ich)
    ich.post("/api/accounts", headers=kopf(nr), json={"name": "Bargeld", "typ": "virtuell", "gruppe": "Virtuell"})
    teilen(app, ich, nr, 1, konten(ich, 1)["Gemeinsam"]["id"])
    assert set(konten(ich, nr)) == {"Bargeld", "Gemeinsam"}
    with app.state.kassen.finden(nr).session_factory() as s:
        assert {s.get(Account, t.account_id).name for t in s.scalars(select(TransactionRow))} == {"Gemeinsam"}
