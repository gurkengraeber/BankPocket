"""Verschlüsselte Datenbank (SQLCipher): Öffnen, Umstellen, Sicherung, Aufräumen – mit erfundenen Beispieldaten."""
import tarfile
from datetime import date

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("sqlcipher3.dbapi2")

from bankpocket import backup, bankliste, datenbank
from bankpocket.api import create_app
from bankpocket.config import DbSchluesselFehler, Settings
from bankpocket.db import Account, Connection, ist_klartext, make_sessionmaker


def _plain(tmp_path, **kw) -> Settings:
    """Eine unverschlüsselte Datenbank mit einem Konto, noch ohne Schlüssel."""
    settings = Settings(data_dir=tmp_path / "data", **kw)
    settings.data_dir.mkdir()
    with make_sessionmaker(settings.db_url)() as s:
        s.add(Account(name="Girokonto", quelle="ing", typ="giro", gruppe="Tägliche Konten"))
        s.commit()
    settings.key_file.write_text("geheim")
    return settings


def test_verschluesselte_datenbank_ist_ohne_schluessel_nicht_lesbar(tmp_path):
    schluessel = datenbank.neuer_schluessel(tmp_path / "schluessel" / "db.key")
    assert (tmp_path / "schluessel" / "db.key").stat().st_mode & 0o077 == 0
    url = f"sqlite:///{tmp_path}/v.db"
    with make_sessionmaker(url, schluessel)() as s:
        s.add(Account(name="Girokonto", quelle="ing", typ="giro", gruppe="Tägliche Konten"))
        s.commit()
    assert not ist_klartext(tmp_path / "v.db") and b"Girokonto" not in (tmp_path / "v.db").read_bytes()
    with make_sessionmaker(url, schluessel)() as s:
        assert s.get(Account, 1).name == "Girokonto"
    with pytest.raises(DbSchluesselFehler, match="kein Schlüssel"):
        make_sessionmaker(url)
    with pytest.raises(DbSchluesselFehler, match="passt nicht"):
        make_sessionmaker(url, "0" * 64)


def test_unverschluesselte_datenbank_mit_schluessel_verweist_auf_die_umstellung(tmp_path):
    settings = _plain(tmp_path)
    with pytest.raises(DbSchluesselFehler, match="noch nicht verschlüsselt"):
        make_sessionmaker(settings.db_url, "ab" * 32)


def test_schluessel_muss_aus_64_hexzeichen_bestehen(tmp_path):
    assert Settings(data_dir=tmp_path, db_key="zu kurz").db_key_file is None
    with pytest.raises(DbSchluesselFehler, match="64 Hexzeichen"):
        Settings(data_dir=tmp_path, db_key="zu kurz").db_schluessel()
    with pytest.raises(DbSchluesselFehler, match="fehlt"):
        Settings(data_dir=tmp_path, db_key_file=tmp_path / "gibt-es-nicht").db_schluessel()
    assert Settings(data_dir=tmp_path).db_schluessel() is None


def test_umstellen_prueft_und_laesst_das_original_als_klartext_liegen(tmp_path):
    settings = _plain(tmp_path, db_key_file=tmp_path / "schluessel" / "db.key")
    erg = datenbank.verschluesseln(settings, trotzdem=True)
    assert not erg["schon"] and erg["tabellen"] > 5 and erg["zeilen"] >= 1
    datei = settings.data_dir / "bankpocket.db"
    assert not ist_klartext(datei) and b"Girokonto" not in datei.read_bytes()
    assert ist_klartext(erg["klartext"][0]) and b"Girokonto" in erg["klartext"][0].read_bytes()
    assert (tmp_path / "schluessel" / "db.key").exists() and datei.stat().st_mode & 0o077 == 0
    # die App öffnet sie mit dem Schlüssel, ein zweiter Lauf ändert nichts
    with make_sessionmaker(settings.db_url, settings.db_schluessel())() as s:
        assert s.get(Account, 1).name == "Girokonto"
    assert datenbank.verschluesseln(settings, trotzdem=True) == {"schon": True}
    assert datenbank.pruefen(settings)["zeilen"] == erg["zeilen"]
    # die Reste werden gefunden, überschrieben und gelöscht – die verschlüsselte Datenbank bleibt
    (settings.data_dir / "bankpocket.db.vor-test").write_bytes(b"irgendwas")
    assert {p.name for p in datenbank.klartext_reste(settings)} == {erg["klartext"][0].name, "bankpocket.db.vor-test"}
    datenbank.klartext_loeschen(settings, ja=True)
    assert datenbank.klartext_reste(settings) == [] and datei.exists()
    assert datenbank.pruefen(settings)["zeilen"] == erg["zeilen"]


def test_laufende_abrufe_werden_aus_der_verschluesselten_datenbank_gezaehlt(tmp_path):
    settings = _plain(tmp_path, db_key_file=tmp_path / "db.key")
    datenbank.verschluesseln(settings, trotzdem=True)
    assert datenbank.abrufe_laufen(settings) == 0
    with make_sessionmaker(settings.db_url, settings.db_schluessel())() as s:
        s.add(Connection(art="fints", bank="ing", name="ING", blz="", server_url="", status="laeuft", login_enc="x", pin_enc="y"))
        s.commit()
    assert datenbank.abrufe_laufen(settings) == 1


def test_sicherung_der_verschluesselten_datenbank_enthaelt_den_schluessel(tmp_path):
    settings = _plain(tmp_path, db_key_file=tmp_path / "schluessel" / "db.key", backup_passwort="sehr geheim")
    datenbank.verschluesseln(settings, trotzdem=True)
    erg = backup.sichern(settings, date(2026, 10, 9))
    assert b"SQLite format" not in erg.datei.read_bytes()
    archiv = tmp_path / "zurueck.tar.gz"
    archiv.write_bytes(backup.entschluesseln(erg.datei.read_bytes(), "sehr geheim"))
    with tarfile.open(archiv) as tar:
        assert set(tar.getnames()) == {"bankpocket.db", "bankpocket.db-wal", "bankpocket.db-shm", "secret.key", "db.key"}
        tar.extractall(tmp_path / "zurueck", filter="data")
    kopie, schluessel = tmp_path / "zurueck" / "bankpocket.db", (tmp_path / "zurueck" / "db.key").read_text().strip()
    assert not ist_klartext(kopie)
    with make_sessionmaker(f"sqlite:///{kopie}", schluessel)() as s:
        assert s.get(Account, 1).name == "Girokonto"


def test_ohne_sicherungspasswort_bleibt_der_schluessel_draussen(tmp_path, capsys):
    settings = _plain(tmp_path, db_key_file=tmp_path / "schluessel" / "db.key")
    datenbank.verschluesseln(settings, trotzdem=True)
    erg = backup.sichern(settings, date(2026, 10, 9))
    with tarfile.open(erg.datei) as tar:
        assert "db.key" not in tar.getnames()
    assert erg.ohne_db_schluessel
    datenbank.klartext_loeschen(settings, ja=True)
    assert "Sicherungen in data/backups: 1." in capsys.readouterr().out and erg.datei.exists()


def test_wiederherstellen_auf_neuem_server_mit_getrennt_verwahrtem_schluessel(tmp_path):
    """Sicherung ohne Passwort, der Schlüssel liegt woanders: Beides zusammen bringt auch die letzte Buchung zurück."""
    def app(settings):
        return TestClient(create_app(settings, today=lambda: date(2026, 10, 9)))
    alt = Settings(data_dir=tmp_path / "alt", auth=False, scheduler=False, db_key_file=tmp_path / "alt-schluessel" / "db.key")
    verwahrt = datenbank.neuer_schluessel(alt.db_key_file)
    client = app(alt)  # läuft während der Sicherung weiter
    konto = client.post("/api/accounts", json={"name": "Bargeld", "quelle": "manuell", "typ": "giro", "gruppe": "Tägliche Konten"}).json()["id"]
    for tag, name in ((8, "Beispielladen"), (9, "Letzter Einkauf")):
        r = client.post(f"/api/accounts/{konto}/transactions", json={"datum": f"2026-10-0{tag}", "betrag": "-12.50", "gegenpartei": name})
        assert r.status_code in (200, 201), r.text
    erg = backup.sichern(alt, date(2026, 10, 9))
    assert erg.ohne_db_schluessel

    neu = Settings(data_dir=tmp_path / "neu", auth=False, scheduler=False, db_key_file=tmp_path / "neu-schluessel" / "db.key")
    with tarfile.open(erg.datei) as tar:
        assert "db.key" not in tar.getnames()
        tar.extractall(neu.data_dir, filter="data")
    neu.db_key_file.parent.mkdir()
    neu.db_key_file.write_text("0" * 64)
    with pytest.raises(DbSchluesselFehler, match="passt nicht"):
        create_app(neu)
    neu.db_key_file.write_text(verwahrt)
    zurueck = app(neu).get("/api/buchungen").json()["buchungen"]
    assert [(b["gegenpartei"], b["betrag"]) for b in zurueck] == [("Letzter Einkauf", -12.5), ("Beispielladen", -12.5)]


def test_app_warnt_wenn_der_schluessel_in_der_sicherung_fehlt(tmp_path):
    datenbank.neuer_schluessel(tmp_path / "db.key")
    settings = Settings(data_dir=tmp_path / "data", auth=False, scheduler=False, db_key_file=tmp_path / "db.key")
    client = TestClient(create_app(settings))
    for _ in range(2):
        assert client.post("/api/sicherung").json()["ohne_db_schluessel"] is True
    assert [h["titel"] for h in client.get("/api/hinweise").json()] == ["Schlüssel fehlt in der Sicherung"]
    settings.backup_passwort = "sehr geheim"
    assert client.post("/api/sicherung").json()["ohne_db_schluessel"] is False


def test_app_laeuft_mit_verschluesselter_datenbank(tmp_path):
    schluessel_datei = tmp_path / "schluessel" / "db.key"
    datenbank.neuer_schluessel(schluessel_datei)
    settings = Settings(data_dir=tmp_path / "data", auth=False, scheduler=False, db_key_file=schluessel_datei)
    client = TestClient(create_app(settings))
    r = client.post("/api/accounts", json={"name": "Girokonto", "quelle": "manuell", "typ": "giro", "gruppe": "Tägliche Konten"})
    assert r.status_code == 201
    assert [k["name"] for g in client.get("/api/accounts").json()["gruppen"] for k in g["konten"]] == ["Girokonto"]
    assert b"Girokonto" not in (settings.data_dir / "bankpocket.db").read_bytes()


def test_verbindungsdiagnose_zeigt_nur_anmeldezustand(tmp_path):
    from bankpocket.db import Notice
    settings = _plain(tmp_path, db_key_file=tmp_path / "db.key")
    datenbank.verschluesseln(settings, trotzdem=True)
    with make_sessionmaker(settings.db_url, settings.db_schluessel())() as s:
        s.add(Connection(art="trade_republic", bank="trade_republic", name="Trade Republic", blz="", server_url="",
                         status="freigabe_noetig", meldung="Die Anmeldung ist abgelaufen", login_enc="x", pin_enc="y"))
        s.add(Notice(art="freigabe_noetig", titel="Trade Republic: Abruf pausiert"))
        s.add(Notice(art="neuer_vertrag", titel="Ist Streamflix ein Vertrag?"))
        s.commit()
    text = "\n".join(datenbank.verbindungen(settings))
    assert "trade_republic/trade_republic" in text and "freigabe_noetig" in text and "Abruf pausiert" in text
    assert "Streamflix" not in text and "Girokonto" not in text


def test_dkb_verbindung_zieht_auf_den_neuen_fints_server_um(tmp_path):
    alt, neu = "https://banking-dkb.s-fints-pt-dkb.de/fints30", "https://fints.dkb.de/fints"
    url = f"sqlite:///{tmp_path / 'alt.db'}"
    with make_sessionmaker(url)() as s:
        for bank, adresse in (("dkb", alt), ("ing", "https://fints.ing.de/fints/")):
            s.add(Connection(bank=bank, name=bank, blz="", server_url=adresse, login_enc="x", pin_enc="y",
                             client_data_enc="sitzung", status="pin_falsch"))
        s.commit()
    with make_sessionmaker(url)() as s:  # Neustart nach dem Update
        dkb, ing = s.query(Connection).order_by(Connection.id)
        assert (dkb.server_url, dkb.client_data_enc) == (neu, None)
        assert (dkb.login_enc, dkb.pin_enc, dkb.status) == ("x", "y", "pin_falsch")  # PIN-Sperre bleibt
        assert (ing.server_url, ing.client_data_enc) == ("https://fints.ing.de/fints/", "sitzung")
    assert bankliste.nach_blz("12030000")["url"] == neu


def test_fruehere_abruflimits_gelten_nicht_mehr_als_sperre(tmp_path):
    url = f"sqlite:///{tmp_path / 'alt.db'}"
    with make_sessionmaker(url)() as s:
        for art in ("enablebanking", "trade_republic", "fints"):
            s.add(Connection(art=art, bank="x", name=art, blz="", server_url="", login_enc="x", pin_enc="y", status="gesperrt"))
        s.commit()
    with make_sessionmaker(url)() as s:  # Neustart nach dem Update; bei FinTS bleibt die Sperre
        assert [c.status for c in s.query(Connection).order_by(Connection.id)] == ["fehler", "freigabe_noetig", "gesperrt"]
