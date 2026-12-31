"""Verträge, die im Alltag nicht glatt durchlaufen: neues Mandat, neuer Preis, andere Schreibweise, neuer Buchungstag –
und Einkäufe, die nur so aussehen wie ein Vertrag."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from bankpocket.contracts import add_months, detect_contracts
from bankpocket.db import Account, ContractRow, TransactionRow, make_sessionmaker
from bankpocket.models import Transaction
from bankpocket.service import contract_status, sync_contracts

HEUTE = date(2026, 9, 20)


def reihe(start, betraege, name, abstand=1, cid="", mandat="", iban="", text=""):
    """Eine Zahlung je `abstand` Monate; `name` und `mandat` dürfen Listen sein."""
    n = len(betraege)
    namen = name if isinstance(name, list) else [name] * n
    mandate = mandat if isinstance(mandat, list) else [mandat] * n
    return [Transaction(add_months(start, i * abstand), D(str(betraege[i])), namen[i], "", iban, cid, mandate[i],
                        buchungstext=text) for i in range(n)]


def test_neues_mandat_fuehrt_den_vertrag_fort():
    txs = (reihe(date(2026, 1, 5), [-30] * 4, "Stromio", cid="DE1", mandat="A")
           + reihe(date(2026, 5, 5), [-32] * 5, "Stromio", cid="DE1", mandat="B"))
    [c] = detect_contracts(txs, HEUTE)
    assert (c.vorkommen, c.status, c.erwarteter_betrag, c.schluessel) == (9, "aktiv", D("-32"), "sepa|-|DE1|B")
    # laufen beide Mandate nebeneinander, sind es zwei Verträge
    neben = (reihe(date(2026, 1, 5), [-30] * 9, "Stromio", cid="DE1", mandat="A")
             + reihe(date(2026, 1, 9), [-32] * 9, "Stromio", cid="DE1", mandat="B"))
    assert len(detect_contracts(neben, HEUTE)) == 2


def test_neues_mandat_je_abbuchung():
    [c] = detect_contracts(reihe(date(2026, 1, 5), [-30] * 9, "Tanzstudio", cid="DE1", mandat=list("ABCDEFGHI")), HEUTE)
    assert (c.turnus, c.vorkommen) == ("monatlich", 9)


def test_kartenzahlungen_mit_wechselnder_kennung():
    namen = [f"SPOTIFY P{i}F{i}A1" for i in range(1, 10)]
    [c] = detect_contracts(reihe(date(2026, 1, 5), [-10.99] * 9, namen), HEUTE)
    assert (c.turnus, c.vorkommen, c.kategorie) == ("monatlich", 9, "Streaming")


def test_andere_schreibweise_derselben_marke():
    namen = ["Netflix.com"] * 4 + ["NETFLIX INTERNATIONAL B.V."] * 5
    [c] = detect_contracts(reihe(date(2026, 1, 5), [-10.99] * 9, namen), HEUTE)
    assert (c.vorkommen, c.status) == (9, "aktiv")


def test_ein_mandat_mit_zwei_vertraegen():
    for tag in (5, 20):  # am selben Tag und an verschiedenen
        txs = (reihe(date(2026, 1, 5), [-30] * 9, "Telekom", cid="DE1", mandat="A")
               + reihe(date(2026, 1, tag), [-12] * 9, "Telekom", cid="DE1", mandat="A"))
        cs = detect_contracts(txs, HEUTE)
        assert sorted((c.erwarteter_betrag, c.turnus, c.vorkommen) for c in cs) == [
            (D("-30"), "monatlich", 9), (D("-12"), "monatlich", 9)]
    # nacheinander ist es eine Preiserhöhung, kein zweiter Vertrag
    [c] = detect_contracts(reihe(date(2026, 1, 5), [-12] * 5 + [-30] * 4, "Telekom", cid="DE1", mandat="A"), HEUTE)
    assert c.vorkommen == 9


def test_deutliche_preiserhoehung_bei_kartenzahlung():
    def netflix(neue):
        [c] = detect_contracts(reihe(date(2026, 1, 5), [-12.99] * (9 - neue) + [-19.99] * neue, "Netflix"), HEUTE)
        return c.erwarteter_betrag, c.betrag_gestiegen, c.vorheriger_betrag, c.vorkommen, c.status
    # eine einzelne andere Zahlung kann einmalig sein, ab der zweiten gilt der neue Preis
    assert netflix(1) == (D("-12.99"), False, None, 9, "aktiv")
    assert netflix(2) == (D("-19.99"), True, D("-12.99"), 9, "aktiv")
    assert netflix(4) == (D("-19.99"), False, None, 9, "aktiv")


def test_buchungstag_wechselt():
    txs = reihe(date(2026, 1, 5), [-20] * 5, "Musikschule") + reihe(date(2026, 6, 20), [-20] * 4, "Musikschule")
    [c] = detect_contracts(txs, HEUTE)
    assert (c.vorkommen, c.naechste_faelligkeit) == (9, date(2026, 10, 20))


def test_neues_abo_schon_nach_zwei_zahlungen():
    zwei = date(2026, 8, 5)
    for txs in (reihe(zwei, [-13.99] * 2, "Netflix"), reihe(zwei, [-25] * 2, "Tanzstudio", cid="DE1", mandat="A")):
        [c] = detect_contracts(txs, HEUTE)
        assert (c.turnus, c.vorkommen) == ("monatlich", 2) and c.sicherheit <= 70
    for txs in (reihe(zwei, [-25] * 2, "Tanzstudio"),  # unbekannt, ohne Mandat
                reihe(zwei, [-25, -31], "Tanzstudio", cid="DE1", mandat="A"),  # verschiedene Beträge
                reihe(zwei, [-25] * 2, "Zalando", cid="DE1", mandat="A"),  # Einkauf
                reihe(zwei, [-25] * 2, "PayPal Europe", cid="LU1", mandat="A")):  # ein Mandat für alles
        assert detect_contracts(txs, HEUTE) == []


def test_alle_zwei_monate():
    [c] = detect_contracts(reihe(date(2026, 1, 5), [-40] * 5, "Wasserwerk", 2, cid="DE1", mandat="A"), HEUTE)
    assert (c.turnus, c.monatlich, c.naechste_faelligkeit) == ("zweimonatlich", D("20"), date(2026, 11, 5))


def test_einkaeufe_sind_keine_vertraege():
    baecker = [Transaction(date(2026, 5, 4) + timedelta(7 * i), D("-5"), "Backwerk") for i in range(20)]
    tanken = reihe(date(2026, 1, 5), [-31, -38, -33, -39, -35, -30, -37, -32, -36], "Shell Tankstelle")
    assert detect_contracts(baecker + tanken, HEUTE) == []
    # drei ähnliche Fahrkarten im Quartalsabstand zwischen vielen anderen
    fahrten = [(1, 7, 21.5), (1, 29, 48), (2, 17, 12), (3, 30, 35), (4, 9, 22.4), (5, 20, 58), (6, 3, 15), (7, 8, 21.9), (8, 2, 41)]
    assert detect_contracts([Transaction(date(2026, m, t), D(str(-b)), "DB Vertrieb GmbH") for m, t, b in fahrten], HEUTE) == []
    # was der Nutzer schon bestätigt hat, bleibt erkannt
    [c] = detect_contracts(tanken, HEUTE, bestaetigt={"gegenpartei|-|shell tankstelle"})
    assert c.vorkommen == 9
    # die Kochbox kommt wöchentlich und ist ein Abo
    box = [Transaction(date(2026, 7, 6) + timedelta(7 * i), D("-49.99"), "HelloFresh") for i in range(11)]
    assert detect_contracts(box, HEUTE)[0].turnus == "woechentlich"


# --- Abgleich mit der Datenbank ---------------------------------------------------------------------------------

@pytest.fixture
def db():
    s = make_sessionmaker("sqlite://")()
    s.add(Account(name="Giro", quelle="ing", typ="giro", gruppe="Tägliche Konten"))
    s.flush()
    return s


def buchen(s, txs):
    acc = s.scalar(select(Account.id))
    for t in txs:
        s.add(TransactionRow(account_id=acc, buchungsdatum=t.buchungsdatum, betrag=t.betrag, gegenpartei=t.gegenpartei,
                             glaeubiger_id=t.glaeubiger_id, mandatsreferenz=t.mandatsreferenz,
                             hash=f"{t.buchungsdatum}{t.betrag}{t.gegenpartei}{t.mandatsreferenz}"))
    s.flush()


def vertraege(s):
    return [c for c in s.scalars(select(ContractRow)) if not c.entfernt and not c.nicht_mehr_erkannt]


@pytest.mark.parametrize("bestaetigen_nach", range(2, 9))
def test_neuer_preis_monat_fuer_monat(db, bestaetigen_nach):
    """Egal, wann man bestätigt: Es bleibt bei einem Vertrag, der alle Zahlungen kennt und nie überfällig wird."""
    for i, t in enumerate(reihe(date(2026, 1, 5), [-12.99] * 5 + [-19.99] * 4, "Netflix"), 1):
        buchen(db, [t])
        sync_contracts(db, t.buchungsdatum + timedelta(days=2))
        if i >= 2:
            [c] = vertraege(db)
            assert (c.vorkommen, contract_status(c, t.buchungsdatum + timedelta(days=2))[0]) == (i, "aktiv")
            c.bestaetigt = c.bestaetigt or i == bestaetigen_nach
    assert c.bestaetigt and c.erwarteter_betrag == D("-19.99")


@pytest.mark.parametrize("bestaetigen_nach", range(2, 9))
def test_neues_mandat_monat_fuer_monat(db, bestaetigen_nach):
    for i, t in enumerate(reihe(date(2026, 1, 5), [-30] * 9, "Stromio", cid="DE1", mandat=["A"] * 5 + ["B"] * 4), 1):
        buchen(db, [t])
        sync_contracts(db, t.buchungsdatum + timedelta(days=2))
        if i >= 2:
            sichtbar = vertraege(db)
            for c in sichtbar:
                c.bestaetigt = c.bestaetigt or i == bestaetigen_nach
    # Vor dem Wechsel bestätigt: BankPocket fragt nach, statt still umzuhängen. Der bestätigte Vertrag bleibt.
    bestaetigt = [c for c in vertraege(db) if c.bestaetigt]
    assert len(bestaetigt) == 1
    if bestaetigen_nach >= 6:
        assert len(vertraege(db)) == 1 and bestaetigt[0].vorkommen == 9


def test_zwei_bestaetigte_vertraege_bleiben_zwei(db):
    """Vor dieser Fassung konnten alter und neuer Teil einzeln bestätigt sein – daran ändert der Abgleich nichts."""
    teil = [reihe(date(2026, 1, 5), [-30] * 4, "Stromio", cid="DE1", mandat="A"),
            reihe(date(2026, 5, 5), [-32] * 5, "Stromio", cid="DE1", mandat="B")]
    for m, betrag in (("A", -30), ("B", -32)):
        db.add(ContractRow(schluessel=f"sepa|-|DE1|{m}", name="Stromio", kategorie="Strom", turnus="monatlich", typ="ausgabe",
                           erwarteter_betrag=betrag, naechste_faelligkeit=HEUTE, bestaetigt=True))
    buchen(db, teil[0] + teil[1])
    sync_contracts(db, HEUTE)
    assert sorted(c.vorkommen for c in vertraege(db)) == [4, 5]


def test_abgelehnter_teil_verdeckt_den_neuen_nicht(db):
    db.add(ContractRow(schluessel="sepa|-|DE1|A", name="Stromio", kategorie="Strom", turnus="monatlich", typ="ausgabe",
                       erwarteter_betrag=-30, naechste_faelligkeit=HEUTE, entfernt=True))
    buchen(db, reihe(date(2026, 1, 5), [-30] * 4, "Stromio", cid="DE1", mandat="A")
           + reihe(date(2026, 5, 5), [-32] * 5, "Stromio", cid="DE1", mandat="B"))
    sync_contracts(db, HEUTE)
    [c] = vertraege(db)
    assert (c.schluessel, c.vorkommen) == ("sepa|-|DE1|B", 5)


def test_bestaetigtes_mandat_wird_in_zwei_vertraege_getrennt(db):
    """Früher ein Vertrag „alle zwei Wochen“: Der bestätigte behält den näheren Betrag, der andere wird vorgeschlagen."""
    alt = ContractRow(schluessel="sepa|-|DE1|A", name="Telekom", kategorie="Internet & Telefon", turnus="zweiwoechentlich",
                      typ="ausgabe", erwarteter_betrag=-12, naechste_faelligkeit=HEUTE, bestaetigt=True)
    db.add(alt)
    buchen(db, reihe(date(2026, 1, 5), [-30] * 9, "Telekom", cid="DE1", mandat="A")
           + reihe(date(2026, 1, 20), [-12] * 9, "Telekom", cid="DE1", mandat="A"))
    db.flush()
    for r in db.scalars(select(TransactionRow)):
        r.contract_id = alt.id
    for _ in range(2):  # auch beim nächsten Abgleich dasselbe Ergebnis
        sync_contracts(db, HEUTE)
        neu = next(c for c in vertraege(db) if c is not alt)
        assert (alt.erwarteter_betrag, alt.vorkommen, alt.turnus_vorschlag) == (D("-12"), 9, "monatlich")
        assert (neu.erwarteter_betrag, neu.vorkommen, neu.bestaetigt) == (D("-30"), 9, False)
