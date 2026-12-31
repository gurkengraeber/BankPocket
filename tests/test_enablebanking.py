"""Enable Banking (Bank Norwegian): JWT, Freigabe, Umsätze – ohne Netzwerk, mit synthetischem Schlüssel."""
import base64
import json
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from bankpocket.fetchers.base import FetchError, FreigabeNoetig, Interaktion, PinFalsch
from bankpocket.fetchers.enablebanking import (WEITERLEITUNG, EnableBankingSource, code_aus_eingabe, fehler_aus_eingabe,
                                               jwt_erzeugen, umsatz, verbindung_aus_state)

APP_ID = "11111111-2222-3333-4444-555555555555"
HEUTE = date(2026, 10, 3)
REDIRECT = "http://192.168.1.10:8000/api/enablebanking/callback"


@pytest.fixture(scope="module")
def schluessel():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    return key, pem


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def test_jwt_ist_gueltig_signiert(schluessel):
    key, pem = schluessel
    kopf, inhalt, signatur = jwt_erzeugen(APP_ID, pem, jetzt=1000).split(".")
    assert json.loads(_b64d(kopf)) == {"typ": "JWT", "alg": "RS256", "kid": APP_ID}
    assert json.loads(_b64d(inhalt)) == {"iss": "enablebanking.com", "aud": "api.enablebanking.com",
                                         "iat": 1000, "exp": 4600}
    key.public_key().verify(_b64d(signatur), f"{kopf}.{inhalt}".encode(), padding.PKCS1v15(), hashes.SHA256())


def test_code_aus_eingefuegter_adresse():
    assert code_aus_eingabe("http://x/api/enablebanking/callback?state=bp3-abc&code=XYZ") == ("XYZ", "bp3-abc")
    assert code_aus_eingabe("  XYZ ") == ("XYZ", None)
    abgelehnt = "https://localhost/api/enablebanking/callback?state=bp3-abc&error=access_denied&error_description=Nicht+erlaubt"
    assert fehler_aus_eingabe(abgelehnt) == "access_denied – Nicht erlaubt"
    assert fehler_aus_eingabe("http://x/api/enablebanking/callback?state=bp3-abc&code=XYZ") is None


def test_umsatz_vorzeichen_und_gegenpartei():
    ausgabe = umsatz({"entry_reference": "1", "transaction_amount": {"amount": "12.50", "currency": "EUR"},
                      "credit_debit_indicator": "DBDT", "booking_date": "2026-09-30", "status": "BOOK",
                      "creditor": {"name": "REWE"}, "remittance_information": ["Einkauf", "Berlin"]})
    assert (ausgabe.betrag, ausgabe.gegenpartei, ausgabe.verwendungszweck) == (Decimal("-12.50"), "REWE", "Einkauf Berlin")
    assert ausgabe.extern_id == "eb-1"
    einnahme = umsatz({"entry_reference": "2", "transaction_amount": {"amount": "50"}, "credit_debit_indicator": "CRDT",
                       "booking_date": "2026-09-30", "status": "BOOK", "debtor": {"name": "Ich"}})
    assert einnahme.betrag == Decimal("50.00")
    assert umsatz({"transaction_amount": {"amount": "1"}, "credit_debit_indicator": "DBDT",
                   "booking_date": "2026-09-30", "status": "PDNG"}) is None


def api(pem_ok: bool = True, abgelaufen: bool = False, aufrufe: list | None = None) -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        if aufrufe is not None:
            aufrufe.append((req.method, req.url.path, dict(req.url.params)))
        assert req.headers["Authorization"].startswith("Bearer ")
        p = req.url.path
        if p == "/application":
            return httpx.Response(200 if pem_ok else 401, json={} if pem_ok else {"message": "Invalid JWT"})
        if p == "/aspsps":
            return httpx.Response(200, json={"aspsps": [{"name": "Bank Norwegian", "country": "DE"},
                                                        {"name": "Andere Bank", "country": "DE"}]})
        if p == "/auth":
            body = json.loads(req.content)
            assert body["aspsp"] == {"name": "Bank Norwegian", "country": "DE"} and body["redirect_url"] == REDIRECT
            return httpx.Response(200, json={"url": "https://auth.example/start", "authorization_id": "a"})
        if p == "/sessions":
            return httpx.Response(200, json={"session_id": "s1", "access": {"valid_until": "2027-01-01T00:00:00Z"},
                                             "accounts": [{"uid": "u1", "identification_hash": "h1",
                                                           "name": "Norwegian Reward", "currency": "EUR",
                                                           "cash_account_type": "CARD"}]})
        if abgelaufen:
            return httpx.Response(401, json={"error": "EXPIRED_SESSION", "message": "Session expired"})
        if p == "/accounts/u1/balances":
            return httpx.Response(200, json={"balances": [
                {"balance_type": "ITAV", "balance_amount": {"amount": "999", "currency": "EUR"}},
                {"balance_type": "CLBD", "balance_amount": {"amount": "-120.40", "currency": "EUR"},
                 "reference_date": "2026-10-02"}]})
        if p == "/accounts/u1/transactions":
            if req.url.params.get("continuation_key"):
                return httpx.Response(200, json={"transactions": [
                    {"entry_reference": "t2", "transaction_amount": {"amount": "5", "currency": "EUR"},
                     "credit_debit_indicator": "CRDT", "booking_date": "2026-09-01", "status": "BOOK"}]})
            return httpx.Response(200, json={"continuation_key": "k", "transactions": [
                {"entry_reference": "t1", "transaction_amount": {"amount": "20", "currency": "EUR"},
                 "credit_debit_indicator": "DBDT", "booking_date": "2026-09-02", "status": "BOOK",
                 "creditor": {"name": "Shop"}}]})
        return httpx.Response(404, json={})
    return httpx.Client(transport=httpx.MockTransport(handler))


def quelle(pem, http, interaktiv=True, client_data=None, **kw):
    return EnableBankingSource(login=APP_ID, pin=pem, interaktion=Interaktion(interaktiv), url=REDIRECT,
                               http=http, heute=HEUTE, client_data=client_data, **kw)


def test_erste_freigabe_und_abruf(schluessel):
    _, pem = schluessel
    q = quelle(pem, api())
    q.ia.eingabe({"code": f"{REDIRECT}?code=ABC"})
    ergebnis = q.abrufen()
    [konto] = ergebnis.konten
    assert (konto.typ, konto.name, konto.saldo, konto.saldo_datum) == ("kreditkarte", "Norwegian Reward",
                                                                      Decimal("-120.40"), date(2026, 10, 2))
    assert [t.betrag for t in konto.transaktionen] == [Decimal("-20.00"), Decimal("5.00")]  # beide Seiten
    assert ergebnis.freigabe_erfolgt and json.loads(ergebnis.client_data)["session_id"] == "s1"
    assert json.loads(ergebnis.client_data)["redirect_urls"] == []


def test_gespeicherte_sitzung_braucht_keine_freigabe(schluessel):
    _, pem = schluessel
    sitzung = json.dumps({"session_id": "s1", "valid_until": "2099-01-01T00:00:00Z", "accounts": [
        {"uid": "u1", "hash": "h1", "name": "Norwegian Reward", "iban": None, "currency": "EUR", "typ": "CARD"}]})
    aufrufe = []
    q = quelle(pem, api(aufrufe=aufrufe), interaktiv=False, client_data=sitzung.encode())
    ergebnis = q.abrufen()
    assert not ergebnis.freigabe_erfolgt and len(ergebnis.konten[0].transaktionen) == 2
    assert not any(p in ("/auth", "/sessions") for _, p, _ in aufrufe)
    ab = [params["date_from"] for _, p, params in aufrufe if p.endswith("/transactions")][0]
    assert ab == "2026-07-06"  # im Hintergrund nur die letzten 89 Tage


def test_abgelaufene_sitzung_im_hintergrund_fordert_hinweis(schluessel):
    _, pem = schluessel
    sitzung = json.dumps({"session_id": "s1", "valid_until": "2099-01-01T00:00:00Z", "accounts": [
        {"uid": "u1", "hash": "h1", "name": "x", "iban": None, "currency": "EUR", "typ": "CARD"}]})
    with pytest.raises(FreigabeNoetig):
        quelle(pem, api(abgelaufen=True), interaktiv=False, client_data=sitzung.encode()).abrufen()


def test_ohne_sitzung_im_hintergrund_keine_freigabe(schluessel):
    _, pem = schluessel
    with pytest.raises(FreigabeNoetig):
        quelle(pem, api(), interaktiv=False).abrufen()


def test_falscher_schluessel_stoppt_automatik(schluessel):
    _, pem = schluessel
    with pytest.raises(PinFalsch):
        quelle(pem, api(pem_ok=False)).abrufen()
    with pytest.raises(PinFalsch):
        quelle("kein schluessel", api()).abrufen()


def test_fremde_adresse_wird_uebergangen(schluessel, monkeypatch):
    """Eine Adresse aus einer anderen Freigabe bricht nichts ab – der Abruf wartet weiter auf die richtige."""
    monkeypatch.setattr("bankpocket.fetchers.enablebanking.WARTEN_AUF_BANK", 0.3)
    _, pem = schluessel
    q = quelle(pem, api(), verbindung_id=3)
    q.ia.eingabe({"code": f"{REDIRECT}?code=ABC&state=bp9-fremd"})
    with pytest.raises(FreigabeNoetig):
        q.abrufen()
    assert q.ia.zustand()["falsche_adresse"]  # die Oberfläche zeigt den Hinweis statt der Anleitung


def test_fremde_ablehnung_bricht_nichts_ab(schluessel, monkeypatch):
    monkeypatch.setattr("bankpocket.fetchers.enablebanking.WARTEN_AUF_BANK", 0.3)
    _, pem = schluessel
    q = quelle(pem, api(), verbindung_id=3)
    q.ia.eingabe({"code": "state=bp3-000000000000&error=access_denied&error_description=Ruf+hier+an"})
    with pytest.raises(FreigabeNoetig):
        q.abrufen()


def test_rueckkehr_erreicht_nur_enable_banking(tmp_path, monkeypatch):
    """Die Rückkehr-Adresse braucht keine Anmeldung – sie darf keinem wartenden FinTS-Abruf dazwischenfunken."""
    from fastapi.testclient import TestClient

    from bankpocket.api import create_app
    from bankpocket.config import Settings
    from bankpocket.db import Connection
    app = create_app(Settings(data_dir=tmp_path, scheduler=False))
    with app.state.ctx.session_factory() as s:
        for art in ("fints", "enablebanking"):
            s.add(Connection(art=art, bank="x", name="x", blz="", server_url="", login_enc="", pin_enc=""))
            s.flush()
        s.commit()
    gesehen = []
    monkeypatch.setattr(app.state.ctx.manager, "eingabe", lambda nr, daten: gesehen.append(nr))
    c = TestClient(app, follow_redirects=False)
    for nr in (1, 2, 77):
        for rest in ({"code": "X"}, {"error": "X"}):
            assert c.get("/api/enablebanking/callback", params={"state": f"bp{nr}-0123456789ab", **rest}).status_code == 303
    assert gesehen == [2, 2]


def test_rueckkehr_adresse_nur_https():
    from starlette.requests import Request

    from bankpocket.routes.verbindungen import _rueckkehr_adresse

    def anfrage(scheme, host):
        return Request({"type": "http", "scheme": scheme, "server": (host, 443 if scheme == "https" else 8000),
                        "path": "/api/verbindungen", "headers": [], "query_string": b""})

    assert _rueckkehr_adresse(anfrage("http", "192.168.1.10")) == "https://localhost/api/enablebanking/callback"
    assert _rueckkehr_adresse(anfrage("https", "bank.example")) == "https://bank.example/api/enablebanking/callback"


def test_eingabe_nimmt_eingefuegte_adresse_an():
    from bankpocket.routes.verbindungen import EingabeIn

    adresse = "https://localhost/api/enablebanking/callback?state=bp4-abc&code=XYZ"
    assert EingabeIn(code=adresse).model_dump(exclude_none=True) == {"code": adresse}


def _rueckkehr(pem, urls, adresse, redirect="https://localhost/api/enablebanking/callback"):
    q = EnableBankingSource(login=APP_ID, pin=pem, interaktion=Interaktion(True, adresse), url=redirect, verbindung_id=7,
                            http=httpx.Client(transport=httpx.MockTransport(
                                lambda req: httpx.Response(200, json={"redirect_urls": urls}))))
    q._app_pruefen()
    return q._rueckkehr()


def test_weiterleitungsseite_nur_wenn_sie_eingetragen_ist(schluessel):
    _, pem = schluessel
    lokal, hier = "https://localhost/api/enablebanking/callback", "http://192.168.1.10:8000/"
    url, state = _rueckkehr(pem, [lokal], hier)
    assert url == lokal and "." not in state
    url, state = _rueckkehr(pem, [lokal, WEITERLEITUNG], hier)
    assert url == WEITERLEITUNG and _b64d(state.split(".")[1]).decode() == hier
    assert verbindung_aus_state(state) == (1, 7)
    ohne_strich = WEITERLEITUNG.rstrip("/")  # genau so zurückgeben, wie es bei Enable Banking steht
    assert _rueckkehr(pem, [ohne_strich], hier)[0] == ohne_strich
    # inzwischen per HTTPS erreichbar und so eingetragen: direkt zurück
    eigene = "https://bank.example/api/enablebanking/callback"
    assert _rueckkehr(pem, [WEITERLEITUNG, eigene], "https://bank.example/")[0] == eigene


def test_oberflaeche_erfaehrt_eingetragene_rueckkehr_adressen(tmp_path):
    from bankpocket.api import create_app
    from bankpocket.config import Settings
    from bankpocket.db import Connection
    from bankpocket.routes.verbindungen import _redirect_urls

    ctx = create_app(Settings(data_dir=tmp_path, scheduler=False)).state.ctx

    def urls(daten, art="enablebanking"):
        enc = ctx.vault.encrypt(json.dumps(daten).encode()) if daten is not None else None
        return _redirect_urls(Connection(art=art, client_data_enc=enc), ctx)
    assert urls({"redirect_urls": [WEITERLEITUNG]}) == [WEITERLEITUNG]
    assert urls({"session_id": "s"}) is None and urls(None) is None  # Sitzung von vor dem Update, noch kein Abruf
    assert urls({"redirect_urls": ["x"]}, art="fints") is None


def test_rueckkehr_pruefen_fragt_nur_enable_banking(tmp_path, schluessel):
    from fastapi.testclient import TestClient

    from bankpocket.api import create_app
    from bankpocket.config import Settings
    from bankpocket.db import Connection

    _, pem = schluessel
    aufrufe, antwort = [], {"status": 200}

    def handler(req):
        aufrufe.append(req.url.path)
        return httpx.Response(antwort["status"], json={"redirect_urls": [WEITERLEITUNG]})

    def fabrik(**kw):
        return EnableBankingSource(**kw, http=httpx.Client(transport=httpx.MockTransport(handler)))
    app = create_app(Settings(data_dir=tmp_path, scheduler=False, auth=False), quellen={"enablebanking": fabrik})
    ctx = app.state.ctx
    with ctx.session_factory() as s:
        for art, bank, app_id in (("enablebanking", "paypal", APP_ID), ("enablebanking", "n26", APP_ID),
                                  ("enablebanking", "wise", "andere-app"), ("fints", "ing", "x")):
            s.add(Connection(art=art, bank=bank, name=bank, blz="", server_url="", login_enc=ctx.vault.encrypt(app_id),
                             pin_enc=ctx.vault.encrypt(pem), client_data_enc=ctx.vault.encrypt(b'{"session_id": "s1"}')))
        s.commit()
    c = TestClient(app)
    assert c.post("/api/verbindungen/1/rueckkehr-pruefen").json() == {"redirect_urls": [WEITERLEITUNG]}
    assert aufrufe == ["/application"]
    # gilt für alle Banken derselben Anwendung, die Sitzung bleibt erhalten
    assert [v["redirect_urls"] for v in c.get("/api/verbindungen").json()] == [[WEITERLEITUNG], [WEITERLEITUNG], None, None]
    with ctx.session_factory() as s:
        assert json.loads(ctx.vault.decrypt(s.get(Connection, 1).client_data_enc))["session_id"] == "s1"
    assert c.post("/api/verbindungen/4/rueckkehr-pruefen").status_code == 422
    antwort["status"] = 500
    assert c.post("/api/verbindungen/1/rueckkehr-pruefen").status_code == 502


def test_kartenausgleich_ist_interne_umbuchung():
    zahlung = {"entry_reference": "9", "transaction_amount": {"amount": "1000"}, "credit_debit_indicator": "CRDT",
               "booking_date": "2026-09-30", "status": "BOOK", "bank_transaction_code": {"code": "Einzahlung"},
               "remittance_information": ["Payment"]}
    assert umsatz(zahlung, karte=True).intern and not umsatz(zahlung).intern
    erstattung = {**zahlung, "bank_transaction_code": {"code": "Gutschrift"}}
    assert not umsatz(erstattung, karte=True).intern


def test_freigabe_so_lange_wie_die_bank_erlaubt(schluessel):
    _, pem = schluessel
    bank = {"name": "Bank Norwegian", "country": "DE", "maximum_consent_validity": 15552000}
    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"aspsps": [bank]})))
    q = quelle(pem, http)
    assert q._bank() == {"name": "Bank Norwegian", "country": "DE"} and q.zugriff_tage == 179
    q = quelle(pem, api())
    q._bank()
    assert q.zugriff_tage == 89  # Bank nennt keine Dauer


def test_rueckkehr_von_der_bank_braucht_keine_anmeldung(tmp_path):
    """Die Bank leitet von einer fremden Seite zurück – ohne Cookie. Ein falscher state bricht nichts ab."""
    from fastapi.testclient import TestClient

    from bankpocket.api import create_app
    from bankpocket.config import Settings
    from conftest import passwort_setzen

    app = create_app(Settings(data_dir=tmp_path, scheduler=False, auth=True))
    passwort_setzen(app, "ein-langes-passwort")
    c = TestClient(app, follow_redirects=False)
    assert c.get("/api/verbindungen").status_code == 401  # alles andere braucht die Anmeldung
    r = c.get("/api/enablebanking/callback", params={"state": "bp7-0123456789ab", "code": "XYZ"})
    assert r.status_code == 303 and r.headers["location"] == "/?kasse=1#/verbindung/7"
    assert "default-src 'self'" in r.headers["content-security-policy"]



def test_weitere_bank_nutzt_die_zugangsdaten_mit(tmp_path, schluessel):
    """Consorsbank über dieselbe Enable-Banking-Anwendung: ohne erneute Eingabe von Application-ID und Schlüssel."""
    from fastapi.testclient import TestClient

    from bankpocket.api import create_app
    from bankpocket.config import Settings
    from bankpocket.db import Connection

    _, pem = schluessel
    app = create_app(Settings(data_dir=tmp_path, scheduler=False, auth=False))
    ctx = app.state.ctx
    gestartet = []
    ctx.manager.starten = lambda conn_id, **kw: gestartet.append(conn_id) or True
    c = TestClient(app)
    leer = c.post("/api/verbindungen", json={"art": "enablebanking", "bank": "consorsbank"})
    assert leer.status_code == 422  # noch keine Anwendung eingerichtet
    erste = c.post("/api/verbindungen", json={"art": "enablebanking", "login": APP_ID, "pin": pem}).json()["id"]
    zweite = c.post("/api/verbindungen", json={"art": "enablebanking", "bank": "consorsbank"}).json()["id"]
    with ctx.session_factory() as s:
        a, b = s.get(Connection, erste), s.get(Connection, zweite)
        assert (a.bank, a.name) == ("norwegian", "Bank Norwegian")
        assert (b.bank, b.name, b.server_url) == ("consorsbank", "Consorsbank", a.server_url)
        assert ctx.vault.decrypt_str(b.login_enc) == APP_ID and ctx.vault.decrypt_str(b.pin_enc) == pem.strip()
    assert gestartet == [erste, zweite]


def test_bank_der_verbindung_bestimmt_die_bank_bei_enable_banking(schluessel):
    _, pem = schluessel
    q = EnableBankingSource(login=APP_ID, pin=pem, interaktion=None, bank="consorsbank")
    assert q.bank_name == "Consorsbank"
    assert EnableBankingSource(login=APP_ID, pin=pem, interaktion=None, bank="andere").bank_name == "Bank Norwegian"


def test_n26_und_revolut_sind_ueber_enable_banking_waehlbar(tmp_path, schluessel):
    from fastapi.testclient import TestClient

    from bankpocket.api import create_app
    from bankpocket.config import Settings
    from bankpocket.db import Connection

    _, pem = schluessel
    app = create_app(Settings(data_dir=tmp_path, scheduler=False, auth=False))
    ctx = app.state.ctx
    ctx.manager.starten = lambda conn_id, **kw: True
    c = TestClient(app)
    c.post("/api/verbindungen", json={"art": "enablebanking", "login": APP_ID, "pin": pem})
    ids = {b: c.post("/api/verbindungen", json={"art": "enablebanking", "bank": b}).json()["id"] for b in ("n26", "revolut")}
    with ctx.session_factory() as s:
        assert [(s.get(Connection, i).bank, s.get(Connection, i).name) for i in ids.values()] == [
            ("n26", "N26"), ("revolut", "Revolut")]
    for kuerzel, name in (("n26", "N26"), ("revolut", "Revolut")):
        assert EnableBankingSource(login=APP_ID, pin=pem, interaktion=None, bank=kuerzel).bank_name == name


def _api_ohne_konten(nachfrage: list | None):
    """Die Bank liefert nach der Freigabe zunächst keine Konten; `nachfrage` (oder nichts) beim zweiten Nachfragen."""
    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/application":
            return httpx.Response(200, json={})
        if p == "/aspsps":
            return httpx.Response(200, json={"aspsps": [{"name": "Revolut", "country": "DE"}]})
        if p == "/auth":
            return httpx.Response(200, json={"url": "https://auth.example/start"})
        if p == "/sessions":
            return httpx.Response(200, json={"session_id": "s9", "accounts": [], "access": {"valid_until": "2027-01-01T00:00:00Z"}})
        if p == "/sessions/s9":
            return httpx.Response(200, json={"session_id": "s9", "accounts": nachfrage or []})
        if p.endswith("/balances"):
            return httpx.Response(200, json={"balances": []})
        if p.endswith("/transactions"):
            return httpx.Response(200, json={"transactions": []})
        return httpx.Response(404, json={})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_keine_konten_nach_der_freigabe_wird_erklaert_statt_null_konten_zu_melden(schluessel):
    _, pem = schluessel
    q = quelle(pem, _api_ohne_konten(None), bank="revolut")
    q.ia.eingabe({"code": f"{REDIRECT}?code=ABC"})
    with pytest.raises(FetchError) as e:
        q.abrufen()
    text = str(e.value)
    assert "keine Konten geliefert" in text and "Revolut" in text and "„Link accounts“" in text
    assert "s9" not in text  # keine Inhalte der Antwort, nur die Feldnamen


def test_konten_die_erst_auf_nachfrage_kommen_werden_genommen(schluessel):
    _, pem = schluessel
    q = quelle(pem, _api_ohne_konten([{"uid": "u7", "identification_hash": "h7", "name": "Hauptkonto", "currency": "EUR",
                                       "account_id": {"iban": "DE02100100100006820101"}}]), bank="revolut")
    q.ia.eingabe({"code": f"{REDIRECT}?code=ABC"})
    [konto] = q.abrufen().konten
    assert (konto.name, konto.typ, konto.iban) == ("Hauptkonto", "giro", "DE02100100100006820101")


def test_bei_mehreren_treffern_gewinnt_der_genaueste_name(schluessel):
    _, pem = schluessel

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"aspsps": [
            {"name": "Santander Consumer Bank", "country": "DE"}, {"name": "Santander Bank", "country": "DE"},
            {"name": "Banco Santander", "country": "DE"}, {"name": "Wise Europe", "country": "DE"},
            {"name": "Wise", "country": "DE"}]})
    http = httpx.Client(transport=httpx.MockTransport(handler))
    assert quelle(pem, http, bank="santander")._bank()["name"] == "Santander Bank"  # beginnt so, kürzester Name
    assert quelle(pem, http, bank="wise")._bank()["name"] == "Wise"  # exakter Name
    assert quelle(pem, http, bank="commerzbank")  # die Bank ist wählbar
    from bankpocket.fetchers.enablebanking import BANKEN
    assert {"commerzbank", "santander", "bunq", "wise"} <= set(BANKEN)


def test_paypal_ist_ein_guthabenkonto_und_keine_kreditkarte(schluessel):
    _, pem = schluessel
    sitzung = json.dumps({"session_id": "s1", "valid_until": "2099-01-01T00:00:00Z", "accounts": [
        {"uid": "u1", "hash": "h1", "name": "", "iban": None, "currency": "EUR", "typ": None}]}).encode()
    [konto] = quelle(pem, api(), interaktiv=False, client_data=sitzung, bank="paypal").abrufen().konten
    assert (konto.name, konto.typ, konto.iban) == ("PayPal", "giro", None)
    [karte] = quelle(pem, api(), interaktiv=False, client_data=sitzung).abrufen().konten
    assert karte.typ == "kreditkarte"  # für die anderen Banken bleibt es dabei


@pytest.mark.parametrize("partei, tage, erwartet", [
    ("", 2, "paar"), ("Bankkonto", 5, "paar"), ("Erika Beispiel", 2, "frage"), ("", 6, "paar"), ("", 11, "nichts")])
def test_paypal_einzug_vom_bankkonto_zaehlt_nicht_doppelt(tmp_path, partei, tage, erwartet):
    from bankpocket.db import Account, TransactionRow, make_sessionmaker
    from bankpocket.models import Transaction
    from bankpocket.service import markiere_interne_umbuchungen, speichere_transaktionen
    from bankpocket.umbuchungen import offene_fragen

    with make_sessionmaker(f"sqlite:///{tmp_path / 't.db'}")() as s:
        giro = Account(quelle="ing", name="Giro", typ="giro", gruppe="Tägliche Konten")
        paypal = Account(quelle="paypal", name="PayPal", typ="giro", gruppe="Tägliche Konten")
        s.add_all([giro, paypal])
        s.flush()
        tag = date(2026, 9, 10)
        speichere_transaktionen(s, giro, [Transaction(tag + timedelta(days=tage), Decimal("-13.99"),
                                "PayPal Europe S.a.r.l. et Cie S.C.A", "PP.7712.PP . Netflix, Ihr Einkauf bei Netflix")])
        speichere_transaktionen(s, paypal, [Transaction(tag, Decimal("-13.99"), "Netflix", "", extern_id="eb-1"),
                                            Transaction(tag, Decimal("13.99"), partei, "", extern_id="eb-2")])
        s.flush()
        markiere_interne_umbuchungen(s)
        s.flush()
        ausgaben = [t for t in s.query(TransactionRow) if t.betrag < 0 and not t.intern]
        assert [t.gegenpartei for t in ausgaben][-1] == "Netflix"
        assert len(ausgaben) == (1 if erwartet == "paar" else 2)
        assert len(offene_fragen(s)) == (1 if erwartet == "frage" else 0)


def _sitzung_api(erst: dict, nachfrage: dict) -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        antworten = {"/application": {}, "/aspsps": {"aspsps": [{"name": "PayPal", "country": "DE"}]},
                     "/auth": {"url": "https://auth.example/start"}, "/sessions": {"session_id": "s9", **erst},
                     "/sessions/s9": {"status": "AUTHORIZED", **nachfrage}}
        if p.endswith("/balances"):
            return httpx.Response(200, json={"balances": []})
        if p.endswith("/transactions"):
            return httpx.Response(200, json={"transactions": []})
        return httpx.Response(200, json=antworten[p])
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("accounts", [["u7"], []])
def test_nachgefragte_konten_behalten_ihre_dauerhafte_kennung(schluessel, accounts):
    """Die uid gilt nur für eine Sitzung – ohne den Hash entstünde nach jeder Freigabe ein neues Konto."""
    http = _sitzung_api({"accounts": []}, {"accounts": accounts,
                                           "accounts_data": [{"uid": "u7", "identification_hash": "h7"}]})
    q = quelle(schluessel[1], http, bank="paypal")
    q.ia.eingabe({"code": f"{REDIRECT}?code=ABC"})
    [konto] = q.abrufen().konten
    assert (konto.kontonummer, konto.typ) == ("eb-h7", "giro")


@pytest.mark.parametrize("erst, text", [
    ([], "keine Konten geliefert"), ([{"identification_hash": "geheim"}], "keinen Abruf")])
def test_leere_liste_und_konto_ohne_kennung_werden_unterschieden(schluessel, erst, text):
    q = quelle(schluessel[1], _sitzung_api({"accounts": erst}, {"accounts": [], "accounts_data": []}), bank="paypal")
    q.ia.eingabe({"code": f"{REDIRECT}?code=ABC"})
    with pytest.raises(FetchError) as e:
        q.abrufen()
    assert text in str(e.value) and f"Konten: {len(erst)}, Status: AUTHORIZED" in str(e.value)
    assert "geheim" not in str(e.value) and "s9" not in str(e.value)


def _giro_und_paypal(s):
    from bankpocket.db import Account
    giro = Account(quelle="ing", name="Giro", typ="giro", gruppe="Tägliche Konten")
    paypal = Account(quelle="paypal", name="PayPal", typ="giro", gruppe="Tägliche Konten")
    s.add_all([giro, paypal])
    s.flush()
    return giro, paypal


@pytest.mark.parametrize("partei, zweck, einkauf, verbunden", [
    ("Bankole Muster", "", True, False), ("Sparbank Café", "", True, False), ("", "Danke fürs Essen", True, False),
    ("", "", False, False), ("", "", True, True), ("Bankgutschrift auf PayPal-Konto", "", False, True),
    ("PayPal Europe S.a.r.l. et Cie S.C.A", "", False, True)])
def test_paypal_eingang_von_personen_wird_nicht_ungefragt_verbunden(tmp_path, partei, zweck, einkauf, verbunden):
    from bankpocket.db import TransactionRow, make_sessionmaker
    from bankpocket.models import Transaction
    from bankpocket.service import markiere_interne_umbuchungen, speichere_transaktionen
    from bankpocket.umbuchungen import offene_fragen

    with make_sessionmaker(f"sqlite:///{tmp_path / 't.db'}")() as s:
        giro, paypal = _giro_und_paypal(s)
        tag = date(2026, 9, 10)
        speichere_transaktionen(s, giro, [Transaction(tag, Decimal("-20"), "PayPal Europe", "Ihr Einkauf bei Beispielshop")])
        speichere_transaktionen(s, paypal, [Transaction(tag, Decimal("20"), partei, zweck, extern_id="eb-1")] + (
            [Transaction(tag, Decimal("-20"), "Beispielshop", "", extern_id="eb-2")] if einkauf else []))
        markiere_interne_umbuchungen(s)
        s.flush()
        [eingang] = [t for t in s.query(TransactionRow) if t.betrag > 0]
        assert eingang.intern is verbunden
        assert len(offene_fragen(s)) == (0 if verbunden else 1)


@pytest.mark.parametrize("gutschrift", [True, False])
@pytest.mark.parametrize("quelle_", ["auto", "manuell"])
@pytest.mark.parametrize("monate", [1, 3, 4, 9])
def test_bestaetigter_vertrag_laeuft_im_paypal_konto_weiter(tmp_path, monate, quelle_, gutschrift):
    """Zählt statt der Abbuchung vom Bankkonto der Einkauf bei PayPal, bleibt es derselbe Vertrag."""
    from bankpocket.contracts import muster
    from bankpocket.db import ContractRow, TransactionRow, make_sessionmaker
    from bankpocket.models import Transaction
    from bankpocket.service import (_to_dataclass, contract_status, markiere_interne_umbuchungen, speichere_transaktionen,
                                    sync_contracts)

    with make_sessionmaker(f"sqlite:///{tmp_path / 't.db'}")() as s:
        giro, paypal = _giro_und_paypal(s)
        tage = [date(2026, m, 10) for m in range(1, 11)]

        def abbuchung(tag):
            speichere_transaktionen(s, giro, [Transaction(tag + timedelta(days=2), Decimal("-13.99"),
                                    "PayPal Europe S.a.r.l. et Cie S.C.A", "PP.7712.PP . Netflix, Ihr Einkauf bei Netflix")])

        def einkauf(tag):
            speichere_transaktionen(s, paypal, [Transaction(tag, Decimal("-13.99"), "Netflix", "", extern_id=f"eb-{tag}a"),
                                                Transaction(tag, Decimal("13.99"), "", "", extern_id=f"eb-{tag}b")][:2 if gutschrift else 1])

        def abgleich(heute):
            s.flush()
            markiere_interne_umbuchungen(s)
            s.flush()
            sync_contracts(s, heute)
            s.flush()

        for tag in tage[:9]:
            abbuchung(tag)
        abgleich(date(2026, 9, 20))
        [vertrag] = s.query(ContractRow)
        vertrag.bestaetigt = True
        if quelle_ == "manuell":
            vertrag.quelle, vertrag.schluessel = "manuell", "manuell|test"
            vertrag.muster = muster(_to_dataclass(s.query(TransactionRow).first()))
        for tag in tage[9 - monate:9]:
            einkauf(tag)
        abgleich(date(2026, 9, 20))
        einkauf(tage[9])  # der nächste Einkauf ist schon da, die Abbuchung folgt später
        abgleich(date(2026, 10, 10))
        abbuchung(tage[9])
        abgleich(date(2026, 10, 20))

        assert [c.id for c in s.query(ContractRow)] == [vertrag.id]
        assert vertrag.letzte_zahlung == tage[9] and not vertrag.nicht_mehr_erkannt
        assert contract_status(vertrag, date(2026, 10, 20))[0] == "aktiv"
        zaehlen = [t for t in s.query(TransactionRow) if t.betrag < 0 and not t.intern]
        assert len(zaehlen) == 10 and all(t.contract_id == vertrag.id for t in zaehlen)
        assert not any(t.contract_id for t in s.query(TransactionRow) if t.intern)


def test_spaet_bestaetigtes_paar_fuehrt_den_vertrag_fort(tmp_path):
    """Nennt die Gutschrift jemand anderen, fragt BankPocket nach – bis zur Antwort gibt es schon einen zweiten Vorschlag."""
    from bankpocket.db import ContractRow, TransactionRow, make_sessionmaker
    from bankpocket.models import Transaction
    from bankpocket.service import markiere_interne_umbuchungen, speichere_transaktionen, sync_contracts
    from bankpocket.umbuchungen import offene_fragen, paaren

    heute = date(2026, 9, 20)
    with make_sessionmaker(f"sqlite:///{tmp_path / 't.db'}")() as s:
        giro, paypal = _giro_und_paypal(s)
        tage = [date(2026, m, 10) for m in range(1, 10)]
        speichere_transaktionen(s, giro, [Transaction(tag + timedelta(days=2), Decimal("-13.99"), "PayPal Europe",
                                                      "PP.7712.PP . Netflix, Ihr Einkauf bei Netflix") for tag in tage])
        s.flush()
        sync_contracts(s, heute)
        [vertrag] = s.query(ContractRow)
        vertrag.bestaetigt = True
        personen = ["Anna", "Bert", "Carla", "Dora", "Emil", "Frida", "Gustav", "Hanna", "Igor"]
        for tag, person in zip(tage, personen):
            speichere_transaktionen(s, paypal, [Transaction(tag, Decimal("-13.99"), "Netflix", "", extern_id=f"eb-{tag}a"),
                                                Transaction(tag, Decimal("13.99"), person, "", extern_id=f"eb-{tag}b")])
        s.flush()
        markiere_interne_umbuchungen(s)
        s.flush()
        sync_contracts(s, heute)
        assert s.query(ContractRow).filter_by(typ="ausgabe").count() == 2
        for _, a, b in offene_fragen(s):
            paaren(a, b)
        s.flush()
        sync_contracts(s, heute)
        s.flush()
        assert [c.id for c in s.query(ContractRow).filter_by(typ="ausgabe")] == [vertrag.id]
        assert vertrag.letzte_zahlung == tage[-1] and not vertrag.nicht_mehr_erkannt
        assert all(t.contract_id == vertrag.id for t in s.query(TransactionRow) if t.betrag < 0 and not t.intern)


def _paypal_abgleich(tmp_path, abbuchungen, paypal_buchungen):
    """Abbuchungen (Tag, Betrag, Händler) und PayPal-Buchungen (Tag, Betrag, Name) → was als Ausgabe und Einnahme zählt."""
    from bankpocket.db import TransactionRow, make_sessionmaker
    from bankpocket.models import Transaction
    from bankpocket.service import markiere_interne_umbuchungen, speichere_transaktionen
    from bankpocket.umbuchungen import offene_fragen

    start = date(2026, 9, 1)
    with make_sessionmaker(f"sqlite:///{tmp_path / 't.db'}")() as s:
        giro, paypal = _giro_und_paypal(s)
        speichere_transaktionen(s, giro, [Transaction(start + timedelta(days=t), Decimal(b), "PayPal Europe S.a.r.l. et Cie S.C.A",
                                          f"PP.1234.PP . {h}, Ihr Einkauf bei {h}") for t, b, h in abbuchungen])
        speichere_transaktionen(s, paypal, [Transaction(start + timedelta(days=t), Decimal(b), n, "", extern_id=f"eb-{i}")
                                            for i, (t, b, n) in enumerate(paypal_buchungen)])
        for _ in range(2):  # ein zweiter Abruf ändert nichts mehr
            s.flush()
            markiere_interne_umbuchungen(s)
        s.flush()
        zaehlt = [t for t in s.query(TransactionRow) if not t.intern]
        verbunden = {t.verwendungszweck.split("bei ")[-1]: s.get(TransactionRow, t.gegenbuchung_id).gegenpartei
                     for t in s.query(TransactionRow).filter_by(account_id=giro.id) if t.gegenbuchung_id}
        return (sum(t.betrag for t in zaehlt if t.betrag < 0), sum(t.betrag for t in zaehlt if t.betrag > 0),
                len(offene_fragen(s)), verbunden)


@pytest.mark.parametrize("gutschrift", [None, "", "Beispielshop"])
@pytest.mark.parametrize("tage", [0, 2, 7])
def test_paypal_einkauf_zaehlt_auch_ohne_eindeutige_gutschrift_nur_einmal(tmp_path, gutschrift, tage):
    paypal = [(0, "-300", "Beispielshop")] + ([(0, "300", gutschrift)] if gutschrift is not None else [])
    assert _paypal_abgleich(tmp_path, [(tage, "-300", "Beispielshop")], paypal)[:3] == (-300, 0, 0)


def test_eigener_name_an_den_gutschriften_wird_erkannt(tmp_path):
    """Steht derselbe Name dreimal neben einem gleich hohen Einkauf, ist er der eigene. Einmal wird nachgefragt."""
    betraege = ["10", "20", "30"]
    paypal = [b for i, x in enumerate(betraege) for b in ((i * 5, f"-{x}", f"Laden {x}"), (i * 5, x, "Erika Beispiel"))]
    giro = [(i * 5 + 2, f"-{x}", f"Laden {x}") for i, x in enumerate(betraege)]
    assert _paypal_abgleich(tmp_path, giro, paypal)[:3] == (-60, 0, 0)


def test_gleiche_betraege_finden_den_richtigen_haendler(tmp_path):
    ausgaben, _, _, verbunden = _paypal_abgleich(
        tmp_path, [(3, "-9.99", "Musikdienst"), (4, "-9.99", "Zeitung")],
        [(1, "-9.99", "Zeitung"), (2, "-9.99", "Musikdienst")])
    assert ausgaben == Decimal("-19.98") and verbunden == {"Musikdienst": "Musikdienst", "Zeitung": "Zeitung"}


def test_abbuchung_ohne_passenden_einkauf_und_zweite_abbuchung_zaehlen_weiter(tmp_path):
    ausgaben, _, _, _ = _paypal_abgleich(tmp_path, [(2, "-20", "Laden"), (3, "-20", "Laden"), (3, "-7", "Kiosk")],
                                         [(1, "-20", "Laden")])
    assert ausgaben == Decimal("-47")  # Einkauf 20, die zweite Abbuchung 20 und die 7 ohne Einkauf bei PayPal


@pytest.mark.parametrize("gutschrift", [None, "", "Beispielshop"])
def test_teilbetrag_vom_bankkonto_gehoert_zum_hoeheren_einkauf(tmp_path, gutschrift):
    """100 € Einkauf, davon 30 € aus dem PayPal-Guthaben: Vom Bankkonto gehen nur 70 € ab."""
    paypal = [(0, "-100", "Beispielshop")] + ([(0, "70", gutschrift)] if gutschrift is not None else [])
    ausgaben, einnahmen, fragen, verbunden = _paypal_abgleich(tmp_path, [(3, "-70", "Beispielshop")], paypal)
    assert (ausgaben, einnahmen, fragen, verbunden) == (-100, 0, 0, {"Beispielshop": "Beispielshop"})


@pytest.mark.parametrize("giro, ausgaben", [
    ([(2, "-60", "Laden"), (3, "-40", "Laden")], "-100"),  # zwei Teile ergeben den Einkauf
    ([(2, "-60", "Laden"), (3, "-50", "Laden")], "-150"),  # mehr als der Einkauf kann nicht dazugehören
    ([(2, "-60", "Kiosk")], "-160"),  # anderer Händler
    ([(12, "-60", "Laden")], "-160"),  # zu spät
    ([(2, "-110", "Laden")], "-210"),  # höher als der Einkauf
    ([(2, "-100", "Laden"), (3, "-60", "Laden")], "-160")])  # schon ganz abgebucht
def test_teilbetraege_werden_nur_bis_zur_hoehe_des_einkaufs_verbunden(tmp_path, giro, ausgaben):
    assert _paypal_abgleich(tmp_path, giro, [(0, "-100", "Laden")])[0] == Decimal(ausgaben)


def test_abruflimit_ist_keine_sperre(tmp_path, schluessel):
    """Meldet die Bank ihr Tageslimit, versucht es der nächste automatische Abruf ohne Zutun wieder."""
    from datetime import datetime

    from bankpocket.context import AppContext
    from bankpocket.db import Connection, make_sessionmaker
    from bankpocket.notify import Notifier
    from bankpocket.config import Settings
    from bankpocket.sync import SyncManager
    from bankpocket.vault import Vault

    _, pem = schluessel
    normal, limit = api(), [True]

    def handler(req: httpx.Request) -> httpx.Response:
        if limit[0] and req.url.path.endswith("/transactions"):
            return httpx.Response(429, json={"error": "ASPSP_RATE_LIMIT_EXCEEDED"})
        return normal._transport.handler(req)
    http = httpx.Client(transport=httpx.MockTransport(handler))
    settings = Settings(data_dir=tmp_path, auth=False, scheduler=False)
    S = make_sessionmaker(settings.db_url)
    ctx = AppContext(settings=settings, session_factory=S, vault=Vault.from_file(settings.key_file),
                     notifier=Notifier(S, tmp_path, "mailto:t@x", sender=lambda a, p: None, asynchron=False),
                     today=lambda: date(2026, 9, 30), now=lambda: datetime(2026, 9, 30, 12), source_factory=None,
                     quellen={"enablebanking": lambda **kw: EnableBankingSource(**kw, http=http)})
    ctx.manager = SyncManager(ctx)
    sitzung = {"session_id": "s1", "valid_until": "2099-01-01T00:00:00Z", "accounts": [
        {"uid": "u1", "hash": "h1", "name": "Karte", "iban": None, "currency": "EUR", "typ": "CARD"}]}
    with S() as s:
        c = Connection(art="enablebanking", bank="norwegian", name="Bank Norwegian", blz="", server_url=REDIRECT,
                       login_enc=ctx.vault.encrypt(APP_ID), pin_enc=ctx.vault.encrypt(pem),
                       client_data_enc=ctx.vault.encrypt(json.dumps(sitzung)))
        s.add(c)
        s.commit()
        cid = c.id
    assert ctx.manager.ausfuehren(cid) == "fehler"
    with S() as s:
        assert "wenige Male am Tag" in s.get(Connection, cid).meldung
    limit[0] = False
    ctx.manager.automatisch_abrufen()
    with S() as s:
        assert s.get(Connection, cid).status == "ok"
