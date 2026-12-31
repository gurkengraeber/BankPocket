"""Bisherige Buchungen in eine gemeinsame Kasse umziehen und zurück – mit erfundenen Beispieldaten."""
import json
from dataclasses import replace
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from bankpocket import teilen as teilen_modul
from bankpocket import umzug
from bankpocket.db import Account, Balance, Bereich, ContractRow, KategorieRow, Notice, RegelRow, TransactionRow
from test_teilen import GEMEINSAM, GIRO, HEUTE, Bank, b, buchungen, haushalt, konten, kopf, teilen, wg  # noqa: F401


def abruf(app, kasse=1):
    assert app.state.kassen.finden(kasse).manager.ausfuehren(1) == "ok"


def zeilen(app, kasse, konto=None):
    with app.state.kassen.finden(kasse).session_factory() as s:
        q = select(TransactionRow).order_by(TransactionRow.buchungsdatum, TransactionRow.id)
        return list(s.scalars(q.where(TransactionRow.account_id == konto) if konto else q))


def texte(rows):
    return sorted((str(r.buchungsdatum), float(r.betrag), r.gegenpartei, r.verwendungszweck) for r in rows)


@pytest.fixture
def lange(wg):  # noqa: F811
    """Das Gemeinschaftskonto hat Miete über ein Jahr, zwei gleiche Einkäufe an einem Tag und eine Buchung mit ID der Quelle."""
    app, ich, anna = wg
    tx = Bank.konten[(1, 1)][1][3]
    tx += [b(30 * m + 2, -400, "Vermieter Muster", "DE02100100100000000099") for m in range(1, 12)]
    tx += [b(200, -3.5, "Beispielcafé"), b(200, -3.5, "Beispielcafé"), b(210, -30, "Tankstelle Muster")]
    tx.append(replace(b(150, -77, "Markt mit Kennung"), extern_id="eb-1"))
    Bank.konten[(1, 1)][1] = (*Bank.konten[(1, 1)][1][:3], tx)
    abruf(app)
    return app, ich, anna


def gemeinsames(app):
    return next(a.id for a in _konten(app, 1) if a.iban == GEMEINSAM)


def _konten(app, kasse):
    with app.state.kassen.finden(kasse).session_factory() as s:
        return list(s.scalars(select(Account)))


def test_buchungen_ziehen_mit_allem_um(lange):
    app, ich, anna = lange
    k = gemeinsames(app)
    ich.post("/api/kategorien", headers=kopf(1), json={"name": "Kaffeekasse", "emoji": "☕", "typ": "ausgabe"})
    with app.state.kassen.finden(1).session_factory() as s:
        s.add(RegelRow(stichwort="Tankstelle", kategorie="Auto", typ="ausgabe"))
        s.add(RegelRow(stichwort="Beispielladen", kategorie="Drogerie", typ="ausgabe"))  # trifft nur das private Konto
        for t in s.scalars(select(TransactionRow).where(TransactionRow.gegenpartei == "Beispielcafé")):
            t.kategorie, t.notiz, t.tags, t.gesehen = "Kaffeekasse", "mit Anna", "urlaub", True
        miete = s.scalar(select(ContractRow).where(ContractRow.name.like("%Vermieter%")))
        miete.bestaetigt, miete.notiz, miete.vertragsnummer = True, "Kaution hinterlegt", "M-1"
        s.add(Bereich(name="Wohnung", vertraege=json.dumps([miete.id, 999])))
        s.add(Notice(art="x", titel="Miete", link=f"#/vertrag/{miete.id}"))
        s.commit()
    vorher, staende = zeilen(app, 1, k), None
    with app.state.kassen.finden(1).session_factory() as s:
        staende = s.scalar(select(func.count()).select_from(Balance).where(Balance.account_id == k))
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, k, verlauf="mitnehmen")

    dort = zeilen(app, nr)
    assert texte(dort) == texte(vorher) and zeilen(app, 1, k) == []  # der Abruf danach hat nichts verdoppelt
    cafe = [t for t in dort if t.gegenpartei == "Beispielcafé"]
    assert [(t.kategorie, t.notiz, t.tags, t.gesehen) for t in cafe] == [("Kaffeekasse", "mit Anna", "urlaub", True)] * 2
    with app.state.kassen.finden(nr).session_factory() as s:
        assert s.get(KategorieRow, "Kaffeekasse").emoji == "☕"
        assert [r.stichwort for r in s.scalars(select(RegelRow))] == ["Tankstelle"]
        c = s.scalar(select(ContractRow).where(ContractRow.name.like("%Vermieter%")))
        assert (c.bestaetigt, c.notiz, c.vertragsnummer) == (True, "Kaution hinterlegt", "M-1")
        assert s.scalar(select(func.count()).select_from(TransactionRow).where(TransactionRow.contract_id == c.id)) >= 12
        assert s.scalar(select(func.count()).select_from(Balance)) == staende
    assert buchungen(anna, nr)[("Gemeinsam", "Tankstelle Muster")]["kategorie"] == "Auto"  # Regel gilt sofort
    with app.state.kassen.finden(1).session_factory() as s:
        assert not s.scalar(select(ContractRow).where(ContractRow.name.like("%Vermieter%")))
        assert json.loads(s.scalar(select(Bereich)).vertraege) == [999]
        assert not s.scalar(select(Notice).where(Notice.titel == "Miete"))
    # aus der Umbuchung zwischen eigenen Konten wird auf beiden Seiten ein Beitrag
    for seite in (buchungen(ich, 1)[("Giro", "Max und Anna")], buchungen(ich, nr)[("Gemeinsam", "Max")]):
        assert (seite["kategorie"], seite["intern"], seite["gegenbuchung_id"]) == ("Beitrag", False, None)
    abruf(app)
    assert len(zeilen(app, nr)) == len(vorher)


def test_regel_nicht_beruecksichtigen_zieht_mit(lange):
    app, ich, _ = lange
    k = gemeinsames(app)
    cafe = next(t for t in zeilen(app, 1, k) if t.gegenpartei == "Beispielcafé")
    ich.post("/api/ausschluesse", headers=kopf(1), json={"buchung_id": cafe.id})
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, k, verlauf="mitnehmen")
    Bank.konten[(1, 1)][1][3].append(b(0, -4, "Beispielcafé"))
    abruf(app)
    assert [t.ausgeschlossen for t in zeilen(app, nr) if t.gegenpartei == "Beispielcafé"] == [True] * 3
    regel = ich.get("/api/kategorien", headers=kopf(nr)).json()["ausschluesse"][0]
    # die von Hand gewählte bleibt, die beiden anderen fehlten nur wegen der Regel
    assert ich.delete(f"/api/ausschluesse/{regel['id']}", headers=kopf(nr)).json() == {"zaehlt_wieder": 2}


def test_quelle_aendert_umgezogene_buchung(lange):
    app, ich, _ = lange
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, gemeinsames(app), verlauf="mitnehmen")
    tx = Bank.konten[(1, 1)][1][3]
    tx[-1] = replace(tx[-1], betrag=-78)
    abruf(app)
    assert [float(t.betrag) for t in zeilen(app, nr) if t.gegenpartei == "Markt mit Kennung"] == [-78]


def test_nachtraeglich_mitnehmen(lange):
    app, ich, anna = lange
    k, nr = gemeinsames(app), haushalt(ich)
    alle = Bank.konten[(1, 1)][1]
    # wie nach der dritten Etappe: Die Bank lieferte nur die letzten 90 Tage nach
    Bank.konten[(1, 1)][1] = (*alle[:3], [t for t in alle[3] if t.buchungsdatum > HEUTE - timedelta(days=90)])
    teilen(app, ich, nr, 1, k)
    vorher = zeilen(app, 1, k)
    assert 0 < len(zeilen(app, nr)) < len(vorher)
    with app.state.kassen.finden(1).session_factory() as s:
        for t in s.scalars(select(TransactionRow).where(TransactionRow.account_id == k, TransactionRow.gegenpartei == "Vermieter Muster")):
            t.notiz = "privat notiert"
        s.commit()
    with app.state.kassen.finden(nr).session_factory() as s:
        t = s.scalar(select(TransactionRow).where(TransactionRow.gegenpartei == "Vermieter Muster"))
        t.notiz, erste = "gemeinsam notiert", t.id
        s.commit()
    dort = konten(ich, nr)["Gemeinsam"]["id"]
    pfad = f"/api/kassen/{nr}/konten/{dort}/verlauf"
    assert anna.get(pfad, headers=kopf(nr)).status_code == anna.post(pfad, headers=kopf(nr)).status_code == 422
    assert ich.get(pfad, headers=kopf(nr)).json() == {"buchungen": len(vorher)}
    assert ich.post(pfad, headers=kopf(nr)).json() == {"buchungen": len(vorher)}
    assert ich.get(pfad, headers=kopf(nr)).json() == {"buchungen": 0}
    rows = zeilen(app, nr)
    assert texte(rows) == texte(vorher)
    assert {t.notiz for t in rows if t.gegenpartei == "Vermieter Muster"} == {"privat notiert", "gemeinsam notiert\nprivat notiert"}
    assert next(t for t in rows if t.id == erste).notiz.startswith("gemeinsam")
    with app.state.kassen.finden(nr).session_factory() as s:
        assert s.scalar(select(func.count()).select_from(ContractRow).where(ContractRow.name.like("%Vermieter%"))) == 1
    Bank.konten[(1, 1)][1] = alle
    abruf(app)
    assert len(zeilen(app, nr)) == len(vorher)


@pytest.mark.parametrize("stelle", ["kopieren", "vollstaendig", "vertraege_entfernen", "_verlauf_loeschen"])
def test_abbruch_verliert_nichts(lange, monkeypatch, stelle):
    app, ich, _ = lange
    k, nr = gemeinsames(app), haushalt(ich)
    vorher = zeilen(app, 1, k)
    with monkeypatch.context() as m:
        ersatz = (lambda *a: False) if stelle == "vollstaendig" else (lambda *a, **kw: 1 / 0)
        m.setattr(teilen_modul if stelle.startswith("_") else umzug, stelle, ersatz)
        with pytest.raises((RuntimeError, ZeroDivisionError)):
            ich.post(f"/api/kassen/{nr}/konten", headers=kopf(1), json={"konto_id": k, "verlauf": "mitnehmen"})
    assert texte(zeilen(app, 1, k)) == texte(vorher)
    abruf(app)
    dort = konten(ich, nr)["Gemeinsam"]["id"]
    assert ich.post(f"/api/kassen/{nr}/konten/{dort}/verlauf", headers=kopf(nr)).status_code == 200
    assert texte(zeilen(app, nr)) == texte(vorher) and zeilen(app, 1, k) == []


def test_hin_und_zurueck_ohne_doppelte(lange):
    app, ich, anna = lange
    k, nr = gemeinsames(app), haushalt(ich)
    vorher = texte(zeilen(app, 1, k))
    for runde in range(3):
        teilen(app, ich, nr, 1, k, verlauf="mitnehmen")
        Bank.konten[(1, 1)][1][3].append(b(0, -10 - runde, f"Neuer Laden {runde}"))
        abruf(app)
        vorher = sorted([*vorher, (str(HEUTE), -10.0 - runde, f"Neuer Laden {runde}", "")])
        assert texte(zeilen(app, nr)) == vorher and zeilen(app, 1, k) == []
        dort = konten(ich, nr)["Gemeinsam"]["id"]
        assert ich.delete(f"/api/kassen/{nr}/konten/{dort}", headers=kopf(nr)).status_code == 204
        assert texte(zeilen(app, nr)) == texte(zeilen(app, 1, k)) == vorher  # beide behalten alles
        abruf(app)
        assert texte(zeilen(app, 1, k)) == vorher
    giro = buchungen(ich, 1)
    assert giro[("Giro", "Max und Anna")]["intern"] and giro[("Gemeinsam", "Max")]["intern"]  # wieder eine Umbuchung


def test_aufloesen_gibt_die_buchungen_zurueck(lange):
    app, ich, _ = lange
    k, nr = gemeinsames(app), haushalt(ich)
    vorher = zeilen(app, 1, k)
    teilen(app, ich, nr, 1, k, verlauf="mitnehmen")
    assert ich.delete(f"/api/kassen/{nr}", headers=kopf(1)).status_code == 204
    assert texte(zeilen(app, 1, k)) == texte(vorher)
    with app.state.kassen.finden(1).session_factory() as s:
        assert s.scalar(select(ContractRow).where(ContractRow.name.like("%Vermieter%")))


def test_entfernen_endet_auch_wenn_die_rueckgabe_scheitert(lange, monkeypatch):
    app, ich, anna = lange
    nr = haushalt(ich)
    teilen(app, anna, nr, 2, konten(anna, 2)["Annas Giro"]["id"], verlauf="mitnehmen")
    monkeypatch.setattr(umzug, "kopieren", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):  # selbst gehen: erst wenn die eigenen Buchungen da sind
        anna.delete(f"/api/kassen/{nr}/mitglieder/2", headers=kopf(2))
    assert anna.get("/api/accounts", headers=kopf(nr)).status_code == 200
    assert ich.delete(f"/api/kassen/{nr}/mitglieder/2", headers=kopf(1)).status_code == 204
    assert anna.get("/api/accounts", headers=kopf(nr)).status_code == 404 and len(zeilen(app, nr)) == 1


def test_abgelehnter_vertrag_kommt_nicht_wieder(lange):
    app, ich, _ = lange
    with app.state.kassen.finden(1).session_factory() as s:
        c = s.scalar(select(ContractRow).where(ContractRow.name.like("%Vermieter%"))).id
    assert ich.delete(f"/api/contracts/{c}", headers=kopf(1)).status_code == 204
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, gemeinsames(app), verlauf="mitnehmen")
    with app.state.kassen.finden(nr).session_factory() as s:
        assert [x.entfernt for x in s.scalars(select(ContractRow).where(ContractRow.name.like("%Vermieter%")))] == [True]


def test_vertrag_ueber_zwei_konten_bleibt_auch_privat(lange):
    app, ich, _ = lange
    Bank.konten[(1, 1)][0][3].extend(b(30 * m + 2, -400, "Vermieter Muster", "DE02100100100000000099") for m in range(12, 15))
    abruf(app)
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, gemeinsames(app), verlauf="mitnehmen")
    for kasse in (1, nr):
        with app.state.kassen.finden(kasse).session_factory() as s:
            assert s.scalar(select(ContractRow).where(ContractRow.name.like("%Vermieter%"))), kasse


def test_regelmaessige_rueckzahlung_zieht_mit(lange):
    app, ich, _ = lange
    tx = Bank.konten[(1, 1)][1][3]
    tx += [b(30 * m + 1, 200, "Mia Mitbewohnerin", "DE02100100100000000088") for m in range(1, 5)]
    abruf(app)
    k = gemeinsames(app)
    alle = ich.get("/api/contracts", headers=kopf(1)).json()
    miete = next(v for v in alle["vorschlaege"] if "Vermieter" in v["name"])
    eingang = next(t for t in zeilen(app, 1, k) if t.gegenpartei == "Mia Mitbewohnerin")
    r = ich.post(f"/api/contracts/{miete['id']}/rueckzahlungen", headers=kopf(1), json={"buchung_id": eingang.id})
    assert r.status_code == 201 and r.json()["anzahl"] == 4
    nr = haushalt(ich)
    teilen(app, ich, nr, 1, k, verlauf="mitnehmen")
    liste = [v for g in ich.get("/api/contracts", headers=kopf(nr)).json()["ausgaben"] for v in g["vertraege"]]
    v = ich.get(f"/api/contracts/{next(v['id'] for v in liste if 'Vermieter' in v['name'])}", headers=kopf(nr)).json()
    assert [x["betrag"] for x in v["rueckzahler"]] == [200] and v["mein_betrag"] == v["betrag"] + 200
    assert all(t.rueckzahlung_id for t in zeilen(app, nr) if t.gegenpartei == "Mia Mitbewohnerin")


def test_offene_frage_nach_doppelter_buchung_zieht_mit_um(tmp_path):
    from bankpocket.db import make_sessionmaker
    from bankpocket.service import doppelte_fragen
    sitzungen = [make_sessionmaker(f"sqlite:///{tmp_path / name}")() for name in ("a.db", "b.db")]
    konten_ = [Account(name="Giro", quelle="ing", typ="giro", gruppe="Tägliche Konten") for _ in sitzungen]
    for s, k in zip(sitzungen, konten_):
        s.add(k)
        s.flush()
    q, z = sitzungen
    gemeinsam = dict(account_id=konten_[0].id, buchungsdatum=HEUTE, betrag=-20)
    datei = TransactionRow(**gemeinsam, gegenpartei="Bäckerei", hash="d")
    q.add_all([TransactionRow(**{**gemeinsam, "betrag": -5}, gegenpartei="Kiosk", hash="k"), datei])
    q.flush()
    q.add(TransactionRow(**gemeinsam, gegenpartei="Apotheke", hash="a", doppelt_id=datei.id))
    q.flush()
    umzug.kopieren(q, konten_[0], z, konten_[1], HEUTE, regeln=False)
    assert [(t.gegenpartei, v.gegenpartei) for t, v in doppelte_fragen(z)] == [("Apotheke", "Bäckerei")]
    assert len(umzug.kopieren(q, konten_[0], z, konten_[1], HEUTE, regeln=False)) == 3  # ein zweiter Anlauf legt nichts doppelt an
    assert z.scalar(select(func.count()).select_from(TransactionRow)) == 3 and len(doppelte_fragen(z)) == 1
    for s in sitzungen:
        s.close()


def test_umzug_fragt_wenn_die_buchung_am_ziel_eine_andere_sein_kann(tmp_path):
    from bankpocket.db import make_sessionmaker
    from bankpocket.service import doppelte_fragen
    q, z = (make_sessionmaker(f"sqlite:///{tmp_path / name}")() for name in ("a.db", "b.db"))
    konten_ = [Account(name="Giro", quelle="ing", typ="giro", gruppe="Tägliche Konten") for _ in "qz"]
    for s, k in zip((q, z), konten_):
        s.add(k)
        s.flush()
    tag = dict(buchungsdatum=HEUTE, betrag=-20)
    q.add_all([TransactionRow(**tag, account_id=konten_[0].id, gegenpartei=wer, hash=wer, kennungen=mehr)
               for wer, mehr in (("Apotheke", ""), ("Bäckerei", "aus-csv"))])
    z.add_all([TransactionRow(**tag, account_id=konten_[1].id, gegenpartei=wer, hash=wer) for wer in ("BAECKEREI KARTE", "Kiosk")])
    for s in (q, z):
        s.flush()
    kennungen = umzug.kopieren(q, konten_[0], z, konten_[1], HEUTE, regeln=False)
    assert umzug.vollstaendig(z, konten_[1].id, kennungen)
    assert sorted(z.scalars(select(TransactionRow.gegenpartei))) == ["Apotheke", "BAECKEREI KARTE", "Kiosk"]
    assert [(t.gegenpartei, v.gegenpartei) for t, v in doppelte_fragen(z)] == [("Apotheke", "Kiosk")]
    baecker = z.scalar(select(TransactionRow).where(TransactionRow.gegenpartei == "BAECKEREI KARTE"))
    assert umzug.umzug_hash(konten_[1].id, "aus-csv") in baecker.kennungen  # auch die Datei bleibt bekannt
    q.close()
    z.close()
