import json

import pytest
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

from fastapi.testclient import TestClient

from bankpocket.api import create_app
from bankpocket.config import Settings
from bankpocket.db import Account, TransactionRow

HEUTE = date(2026, 10, 1)


class FakeMistral:
    """Antwortet wie die Mistral-API mit JSON und merkt sich die Anfragen."""

    def __init__(self, antworten: dict[str, str]):
        self.antworten, self.anfragen = antworten, []

    def chat(self, modell, system, frage):
        self.anfragen.append({"modell": modell, "system": system, "frage": frage})
        zuordnungen = []
        for zeile in frage.split("Buchungen:\n")[1].splitlines():
            nr, rest = zeile.split(". Name: ", 1)
            name = rest.split(" | ")[0]
            zuordnungen.append({"nr": int(nr), "kategorie": self.antworten.get(name, "Sonstiges")})
        zuordnungen.append({"nr": 99, "kategorie": "Erfundene Kategorie"})  # wird verworfen
        return json.dumps({"zuordnungen": zuordnungen})


def app_mit_buchungen(tmp_path, fake):
    settings = Settings(data_dir=tmp_path, auth=False, scheduler=False, fints_product_id="TEST")
    app = create_app(settings, today=lambda: HEUTE, ki_client=lambda key: fake)
    with app.state.ctx.session_factory() as s:
        acc = Account(quelle="ing", name="Giro", typ="giro", gruppe="Tägliche Konten")
        s.add(acc)
        s.flush()
        for i, (name, zweck, betrag, text, cid) in enumerate([
            ("Kaffeerösterei Bohnenglück GmbH", "Einkauf Filiale 4711 DE12500105170648489890", -12.5, "Kartenzahlung", ""),
            ("Kaffeerösterei Bohnenglück GmbH", "Einkauf", -8.9, "Kartenzahlung", ""),
            ("Klettermax Musterstadt", "Beitrag Oktober", -39, "Lastschrift", "DE11ZZZ00000012345"),
            ("REWE Markt GmbH", "Einkauf", -45.1, "Kartenzahlung", ""),  # erkennt schon die Händlerliste
            ("Anna Beispiel", "Pizza gestern", -15, "Überweisung", ""),  # Privatperson: wird nicht gesendet
        ]):
            s.add(TransactionRow(account_id=acc.id, buchungsdatum=date(2026, 9, 1 + i), betrag=D(str(betrag)),
                                 gegenpartei=name, verwendungszweck=zweck, buchungstext=text, glaeubiger_id=cid,
                                 hash=f"h{i}"))
        s.commit()
    return TestClient(app)


def test_ki_ordnet_nur_haendler_ein_und_merkt_sich_das(tmp_path):
    fake = FakeMistral({"Kaffeerösterei Bohnenglück GmbH": "Restaurants", "Klettermax Musterstadt": "Fitness"})
    client = app_mit_buchungen(tmp_path, fake)
    assert client.post("/api/ki/einordnen").status_code == 409  # ohne Schlüssel
    assert client.put("/api/ki", json={"schluessel": "zu kurz!"}).status_code == 422
    stand = client.put("/api/ki", json={"schluessel": "test-schluessel-0123456789abcdef", "aktiv": True}).json()
    assert stand["schluessel_gesetzt"] and stand["aktiv"] and stand["offen"] == 2

    r = client.post("/api/ki/einordnen").json()
    assert (r["neu_eingeordnet"], r["offen"], r["eingeordnet"]) == (2, 0, 2)
    [anfrage] = fake.anfragen
    gesendet = anfrage["frage"]
    assert "Bohnenglück" in gesendet and "Klettermax" in gesendet
    assert "Anna" not in gesendet and "REWE" not in gesendet  # Privatperson und Regeltreffer bleiben hier
    assert "DE12" not in gesendet and "4711" not in gesendet  # keine IBAN, keine Nummern
    assert anfrage["modell"] == "mistral-5-nano" and "- Restaurants" in gesendet and "JSON" in anfrage["system"]

    buchungen = {b["gegenpartei"]: b for b in client.get("/api/buchungen").json()["buchungen"]}
    assert buchungen["Klettermax Musterstadt"]["kategorie"] == "Fitness"
    assert buchungen["Klettermax Musterstadt"]["kategorie_quelle"] == "ki"
    assert buchungen["REWE Markt GmbH"]["kategorie_quelle"] == "regel"
    assert buchungen["Anna Beispiel"]["kategorie"] == "Sonstiges"

    # zweiter Lauf fragt niemanden erneut
    client.post("/api/ki/einordnen")
    assert len(fake.anfragen) == 1
    # Vergessen setzt zurück
    assert client.delete("/api/ki/ergebnisse").status_code == 204
    assert client.get("/api/ki").json()["offen"] == 2


def test_api_fehler_wird_verstaendlich(tmp_path):
    import httpx

    from bankpocket.ki import KiFehler, KiClient

    def antwort(status, json_daten=None):
        return httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status, json=json_daten or {})))

    gesehen = {}

    def ok(req):
        gesehen.update(json.loads(req.content), auth=req.headers["authorization"], url=str(req.url))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    c = KiClient("geheim", httpx.Client(transport=httpx.MockTransport(ok)))
    assert c.chat("mistral-5-nano", "System", "Frage") == "{}"
    assert gesehen["url"] == "https://api.mistral.ai/v1/chat/completions" and gesehen["auth"] == "Bearer geheim"
    assert gesehen["model"] == "mistral-5-nano" and gesehen["response_format"] == {"type": "json_object"}
    assert gesehen["reasoning_effort"] == "low"
    assert [m["role"] for m in gesehen["messages"]] == ["system", "user"]

    bloecke = [{"type": "thinking", "thinking": [{"type": "text", "text": "Hm …"}]}, {"type": "text", "text": '{"a": 1}'}]
    denkend = antwort(200, {"choices": [{"message": {"content": bloecke}}]})
    assert KiClient("geheim", denkend).chat("m", "s", "f") == '{"a": 1}'  # ohne die Denkblöcke

    for status, text in ((401, "abgelehnt"), (429, "Zu viele Anfragen"), (500, "Mistral-API-Fehler (500)")):
        try:
            KiClient("geheim", antwort(status)).chat("m", "s", "f")
            raise AssertionError("hätte scheitern müssen")
        except KiFehler as e:
            assert text in str(e)

    class Kaputt(FakeMistral):
        def chat(self, modell, system, frage):
            raise KiFehler("Der API-Schlüssel wurde abgelehnt.")

    client = app_mit_buchungen(tmp_path, Kaputt({}))
    client.put("/api/ki", json={"schluessel": "test-schluessel-0123456789abcdef"})
    r = client.post("/api/ki/einordnen")
    assert r.status_code == 502 and r.json()["detail"] == "Der API-Schlüssel wurde abgelehnt."


def test_einzelne_buchung_erkennen(tmp_path):
    fake = FakeMistral({"Anna Beispiel": "Restaurants"})
    client = app_mit_buchungen(tmp_path, fake)
    anna = next(b for b in client.get("/api/buchungen").json()["buchungen"] if b["gegenpartei"] == "Anna Beispiel")
    assert client.post(f"/api/buchungen/{anna['id']}/erkennen").status_code == 409  # ohne Schlüssel
    client.put("/api/ki", json={"schluessel": "test-schluessel-0123456789abcdef"})
    # auf ausdrücklichen Wunsch geht auch eine Überweisung an eine Privatperson raus – nur diese eine
    r = client.post(f"/api/buchungen/{anna['id']}/erkennen").json()
    assert (r["erkannt"], r["kategorie"], r["kategorie_quelle"]) == ("Restaurants", "Restaurants", "ki")
    assert "Anna Beispiel" in fake.anfragen[-1]["frage"] and "Bohnenglück" not in fake.anfragen[-1]["frage"]
    # nichts Passendes: die Buchung bleibt, wie sie ist
    rewe = next(b for b in client.get("/api/buchungen").json()["buchungen"] if b["gegenpartei"] == "Klettermax Musterstadt")
    assert client.post(f"/api/buchungen/{rewe['id']}/erkennen").json()["erkannt"] is None


def test_eigener_dienst_ersetzt_mistral(tmp_path):
    fake = FakeMistral({"Klettermax Musterstadt": "Fitness"})
    schluessel = []
    client = app_mit_buchungen(tmp_path, fake)
    client.app.state.ctx.ki_client = lambda key: schluessel.append(key) or fake
    client.put("/api/ki", json={"schluessel": "test-schluessel-0123456789abcdef"})
    for falsch in ({"adresse": "http://ki.test/v1"}, {"adresse": "ki.test/v1", "modell": "m"},
                   {"adresse": "http://a:b@ki.test/v1", "modell": "m"}, {"adresse": "file:///etc/passwd", "modell": "m"}):
        assert client.put("/api/ki", json=falsch).status_code == 422, falsch
    assert client.get("/api/ki").json()["schluessel_gesetzt"]  # abgelehnte Eingaben ändern nichts

    stand = client.put("/api/ki", json={"adresse": "http://ki.test:11434/v1/chat/completions/", "modell": "qwen:8b"}).json()
    assert (stand["adresse"], stand["modell"], stand["eingerichtet"]) == ("http://ki.test:11434/v1", "qwen:8b", True)
    assert not stand["schluessel_gesetzt"]  # der Mistral-Schlüssel geht nicht an den neuen Dienst
    assert client.post("/api/ki/einordnen").json()["neu_eingeordnet"] == 2
    assert schluessel == [None] and fake.anfragen[-1]["modell"] == "qwen:8b"

    client.put("/api/ki", json={"adresse": "http://ki.test:11434/v1", "modell": "qwen:8b", "schluessel": "kurz.1"})
    assert client.put("/api/ki", json={"aktiv": True}).json()["schluessel_gesetzt"]  # Umschalten behält alles
    stand = client.put("/api/ki", json={"adresse": "", "schluessel": "", "aktiv": False}).json()
    assert (stand["adresse"], stand["modell"], stand["eingerichtet"]) == (None, "mistral-5-nano", False)


def test_eigener_dienst_ohne_json_modus():
    import httpx

    from bankpocket.ki import KiClient, KiFehler
    anfragen = []

    def dienst(req):
        daten = json.loads(req.content)
        anfragen.append((str(req.url), "authorization" in req.headers, daten))
        if "response_format" in daten:
            return httpx.Response(400, json={"error": "response_format"})
        return httpx.Response(200, json={"choices": [{"message": {
            "content": '<think>Hm {x}</think>Gern:\n```json\n{"a": 1}\n```'}}]})

    c = KiClient(None, httpx.Client(transport=httpx.MockTransport(dienst)), "http://ki.test/v1")
    assert c.chat("m", "s", "f") == '{"a": 1}'
    assert len(anfragen) == 2 and anfragen[0][0] == "http://ki.test/v1/chat/completions"
    assert not any(auth or "reasoning_effort" in d for _, auth, d in anfragen)

    fehlt = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(404)))
    with pytest.raises(KiFehler, match="Modell nicht gefunden"):
        KiClient(None, fehlt, "http://ki.test/v1").chat("m", "s", "f")


class FakePlaner:
    """Übersetzt wie die KI eine Frage in einen Auftrag – und merkt sich, was ihr geschickt wurde."""

    def __init__(self, antwort):
        self.antwort, self.anfragen = antwort, []

    def chat(self, modell, system, frage):
        self.anfragen.append(system + "\n" + frage)
        return self.antwort if isinstance(self.antwort, str) else json.dumps(self.antwort)


def test_frage_sendet_keine_finanzdaten_und_rechnet_lokal(tmp_path):
    fake = FakePlaner({"art": "summe", "richtung": "ausgabe", "kategorie": "Lebensmittel", "suchtext": None,
                       "von": "2026-09-01", "bis": "2026-09-30"})
    client = app_mit_buchungen(tmp_path, fake)
    assert client.post("/api/ki/frage", json={"frage": "Wie viel für Lebensmittel im September?"}).status_code == 409
    client.put("/api/ki", json={"schluessel": "test-schluessel-0123456789abcdef"})
    r = client.post("/api/ki/frage", json={"frage": "Wie viel für Lebensmittel im September?"}).json()
    assert r["summe"] == 45.1 and r["anzahl"] == 1 and "45,10 €" in r["antwort"]
    assert r["verstanden"] == "Ausgaben für Lebensmittel · 01.09.2026 – 30.09.2026"
    # nach draußen gingen nur Frage, Datum und Kategorienamen – kein Betrag, kein Empfänger, kein Verwendungszweck
    [gesendet] = fake.anfragen
    assert "Wie viel für Lebensmittel im September?" in gesendet and "Lebensmittel" in gesendet
    for geheim in ("REWE", "Bohnenglück", "Klettermax", "Anna Beispiel", "45", "12,5", "12.5", "Pizza", "DE12"):
        assert geheim not in gesendet, geheim

    # Rangliste der Empfänger, Händler aus der Frage, erfundene Kategorie wird verworfen
    fake.antwort = {"art": "empfaenger", "richtung": "ausgabe", "kategorie": "Gibt es nicht", "von": "2026-09-01",
                    "bis": "2026-09-30", "anzahl": 2}
    r = client.post("/api/ki/frage", json={"frage": "Wo gebe ich am meisten aus?"}).json()
    assert [(z["label"], z["betrag"]) for z in r["zeilen"]] == [("REWE Markt GmbH", 45.1), ("Klettermax Musterstadt", 39)]
    fake.antwort = {"art": "kategorien", "richtung": "ausgabe", "von": "2026-09-01", "bis": "2026-09-30", "anzahl": 2}
    r = client.post("/api/ki/frage", json={"frage": "Wofür gebe ich am meisten aus?"}).json()
    assert [(z["label"], z["betrag"]) for z in r["zeilen"]] == [("Sonstiges", 75.4), ("Lebensmittel", 45.1)]
    fake.antwort = {"art": "vergleich", "richtung": "ausgabe", "suchtext": "bohnenglück", "von": "2026-09-01",
                    "bis": "2026-09-30", "vergleich_von": "2026-08-01", "vergleich_bis": "2026-08-31"}
    r = client.post("/api/ki/frage", json={"frage": "Bohnenglück September gegen August?"}).json()
    assert [z["betrag"] for z in r["zeilen"]] == [21.4, 0] and "21,40 € mehr" in r["antwort"]
    # unbrauchbare Antworten der KI führen zu einer Erklärung statt zu einem Fehler
    for kaputt in ("kein json", {"art": "unklar"}, {"art": "loeschen"}):
        fake.antwort = kaputt
        r = client.post("/api/ki/frage", json={"frage": "Was soll ich kaufen?"}).json()
        assert r["verstanden"] is None and r["zeilen"] == []


def test_kategorien_verlauf(tmp_path):
    client = app_mit_buchungen(tmp_path, FakePlaner("{}"))
    v = client.get("/api/analysen/kategorien-verlauf", params={"monate": 3}).json()
    assert v["monate"] == ["2026-08", "2026-09", "2026-10"]
    lebensmittel = next(k for k in v["kategorien"] if k["kategorie"] == "Lebensmittel")
    assert lebensmittel["werte"] == [0, 45.1, 0] and lebensmittel["schnitt"] == pytest.approx(22.55)


def test_privatpersonen_und_privates_bleiben_hier(tmp_path):
    from bankpocket.ki import bereinigen, haendlerartig

    def buchung(name, text, cid=""):
        return TransactionRow(account_id=1, buchungsdatum=HEUTE, betrag=D("-10"), gegenpartei=name, verwendungszweck="",
                              buchungstext=text, glaeubiger_id=cid, hash="x")

    for name, text in (("Erika Sa", "Überweisung"), ("ERIKA SA", "Überweisung"), ("Se Beispiel", "Überweisung"),
                       ("Co Beispiel", "Überweisung"), ("Ag Beispiel", ""), ("E. V. Beispiel", ""),
                       ("Erika Beispiel", "Dauerauftrag/Lastschrift"), ("Erika Beispiel", "Echtzeitüberweisung Kartenkonto"),
                       ("Erika Beispiel", "SEPA Credit Transfer"), ("erika@beispiel.de", ""), ("Erika Beispiel", "")):
        assert not haendlerartig(buchung(name, text)), (name, text)
    for name, text, cid in (("Beispielbau AG", "Überweisung", ""), ("Muster SE", "Überweisung", ""), ("Muster S.A.", "", ""),
                            ("Sportfreunde Musterstadt e.V.", "Dauerauftrag", ""), ("Muster & Co. KG", "", ""),
                            ("musterladen.de", "", ""), ("Musterbank eG", "", ""), ("MUSTER GMBH", "Überweisung", ""),
                            ("Klettermax", "Kartenzahlung", ""), ("Klettermax", "SEPA Direct Debit", ""),
                            ("SUMUP *Kiosk", "", ""), ("Klettermax", "Dauerauftrag", "DE11ZZZ00000012345")):
        assert haendlerartig(buchung(name, text, cid)), (name, text)

    for zweck, bleibt in (("Beitrag 49,90 EUR Oktober", "Beitrag Oktober"), ("Beitrag € 1.234,50", "Beitrag"), ("Strom 80 Euro", "Strom"), ("Abo 9,99EUR", "Abo"),
                          ("Beitrag EUR 50", "Beitrag"),
                          ("Miete Musterweg 12 a Wohnung", "Miete Wohnung"), ("Rechnung Patient Max Beispiel", "Rechnung"),
                          ("EREF+ABC-1 MREF+M1 ABWA+Erika Beispiel SVWZ+Kurs Yoga", "Kurs Yoga"),
                          ("Beitrag de12500105170648489890", "Beitrag"), ("Vertrag ERIKA Muster-Beispiel", "Vertrag Muster-")):
        assert bereinigen(zweck, {"erika", "beispiel", "de"}) == bleibt, zweck


def test_ueberweisung_an_firma_ohne_verwendungszweck_und_name_bereinigt(tmp_path):
    fake = FakeMistral({})
    client = app_mit_buchungen(tmp_path, fake)
    with client.app.state.ctx.session_factory() as s:
        for i, (name, zweck, text) in enumerate([
            ("Musterling GmbH", "Danke von Erika Beispiel Attest", "Dauerauftrag"),
            ("Kiosk Nord DE12500105170648489890 kiosk@beispiel.de 123456789", "Vertrag Erika Beispiel Snacks", "Kartenzahlung"),
        ]):
            s.add(TransactionRow(account_id=1, buchungsdatum=HEUTE, betrag=D("-20"), gegenpartei=name,
                                 verwendungszweck=zweck, buchungstext=text, hash=f"p{i}"))
        s.commit()
    client.put("/api/einstellungen/eigene-namen", json={"namen": "Erika Beispiel"})
    client.put("/api/ki", json={"schluessel": "test-schluessel-0123456789abcdef"})
    client.post("/api/ki/einordnen")
    zeilen = [z.split(". ", 1)[1] for z in fake.anfragen[-1]["frage"].split("Buchungen:\n")[1].splitlines()]
    assert "Name: Musterling GmbH" in zeilen
    assert "Name: Kiosk Nord | Zweck: Vertrag Snacks" in zeilen


def test_einstellungen_nachtraeglich_aendern(tmp_path):
    fake = FakeMistral({})
    client = app_mit_buchungen(tmp_path, fake)
    aendern = lambda **k: client.put("/api/ki", json=k).json()  # noqa: E731
    aendern(schluessel="test-schluessel-0123456789abcdef", aktiv=True)
    # anderes Modell bei Mistral: Schlüssel und Schalter bleiben
    stand = aendern(adresse="", modell="mistral-anders")
    assert (stand["modell"], stand["schluessel_gesetzt"], stand["aktiv"]) == ("mistral-anders", True, True)
    client.post("/api/ki/einordnen")
    assert fake.anfragen[-1]["modell"] == "mistral-anders"
    assert aendern(schluessel="neuer-schluessel-0123456789abcdef")["modell"] == "mistral-anders"
    assert aendern(modell="")["modell"] == "mistral-5-nano"
    # anderer Dienst: Der alte Schlüssel geht nicht mit, beim selben Dienst bleibt er
    assert not aendern(adresse="http://ki.test/v1", modell="a")["schluessel_gesetzt"]
    aendern(schluessel="kurz.1")
    stand = aendern(adresse="http://ki.test/v1", modell="b")
    assert (stand["modell"], stand["schluessel_gesetzt"]) == ("b", True)
    assert client.put("/api/ki", json={"modell": " "}).status_code == 422
    # zurück zu Mistral: Das Modell des anderen Dienstes gilt dort nicht
    stand = aendern(adresse="", schluessel="test-schluessel-0123456789abcdef")
    assert (stand["modell"], stand["eingerichtet"]) == ("mistral-5-nano", True)


def test_mistral_modell_ohne_denkaufwand():
    import httpx

    from bankpocket.ki import KiClient, KiFehler
    gesendet = []

    def dienst(req):
        daten = json.loads(req.content)
        gesendet.append(daten)
        if "reasoning_effort" in daten or daten["model"] == "falsch":
            return httpx.Response(400)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    c = KiClient("geheim", httpx.Client(transport=httpx.MockTransport(dienst)))
    assert c.chat("ohne-denken", "s", "f") == "{}" and "response_format" in gesendet[-1]
    with pytest.raises(KiFehler, match="falsch"):
        c.chat("falsch", "s", "f")
