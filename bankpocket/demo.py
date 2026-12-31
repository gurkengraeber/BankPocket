"""Demo-Datenbank mit synthetischen Daten – zum Ausprobieren der Oberfläche ohne Bankzugang.

    BANKPOCKET_DATA_DIR=demo-daten python -m bankpocket.demo
    BANKPOCKET_DATA_DIR=demo-daten BANKPOCKET_AUTH=aus BANKPOCKET_SCHEDULER=aus uvicorn bankpocket.main:app

Alle Namen, IBANs und Beträge sind erfunden.
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, update

from .config import Settings
from .contracts import add_months
from .db import Account, Budget, Connection, Notice, TransactionRow, make_sessionmaker
from .fetchers.base import FetchedHolding
from .models import Transaction
from .service import (holdings_setzen, markiere_interne_umbuchungen, saldo_setzen, speichere_transaktionen,
                      sync_contracts)
from .vault import Vault

# Prüfziffer 00 gibt es bei echten IBANs nicht
GIRO, SPAR, ZWEITGIRO, TAGESGELD, N26 = ("DE00500500000000000001", "DE00500500000000000002", "DE00120300000000000003",
                                         "DE00120300000000000004", "DE00100110010000000005")


def d(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"))


def _buchungen(heute: date, rnd: random.Random) -> dict[str, list[Transaction]]:
    start = add_months(heute.replace(day=1), -14)
    giro, spar, zweit, tg, n26 = [], [], [], [], []

    def monatlich(liste, tag, betrag, name, zweck="", iban="", cid="", mref="", ab=start, bis=heute, text=""):
        m = ab
        while m <= bis:
            datum = m.replace(day=min(tag, 28))
            if start <= datum <= heute and datum <= bis:
                wert = betrag(datum) if callable(betrag) else betrag
                liste.append(Transaction(datum, d(wert), name, zweck, iban, cid, mref, buchungstext=text))
            m = add_months(m, 1)

    monatlich(giro, 15, 3240, "Musterwerk GmbH", "Gehalt", "DE00200400600000000099", text="Gehalt/Rente")
    monatlich(giro, 3, -935, "Wohnbau Beispiel eG", "Miete", "DE00100700000000000001", text="Dauerauftrag")
    monatlich(giro, 20, lambda t: -72 if t < add_months(heute, -3) else -79, "Stadtwerke Musterstadt", "Abschlag Strom",
              "DE00300500000000000002", "DE00ZZZ00000123456", "SW-10001", text="Lastschrift")
    monatlich(giro, 8, lambda t: -34.95 if t < add_months(heute, -1) else -39.95, "Telekom Deutschland GmbH",
              "Festnetz", "DE00200400000000000003", "DE00ZZZ00000234567", "TK-10002", text="Lastschrift")
    monatlich(giro, 1, -24, "FitX", "Mitgliedsbeitrag", "DE00500500000000000004", "DE00ZZZ00000345678",
              "FX-10003", text="Lastschrift")
    monatlich(giro, 11, -12.99, "YouTube Premium", "Abo", text="Kartenzahlung")
    monatlich(giro, 5, -45, "Lena Beispiel", "Gartenhilfe", "DE00700500000000000005", text="Dauerauftrag")
    monatlich(giro, 22, -11.99, "Deezer", "Abo", text="Kartenzahlung")
    monatlich(giro, 17, -150, "comdirect", "Sparplan", "DE00200411000000000006", text="Überweisung")
    monatlich(giro, 16, -250, "Max Mustermann", "Sparen", SPAR, text="Dauerauftrag")
    monatlich(spar, 16, 250, "Max Mustermann", "Sparen", GIRO, text="Gutschrift")
    monatlich(giro, 18, -120, "Max Mustermann", "Taschengeld", N26, text="Dauerauftrag")
    monatlich(n26, 18, 120, "Max Mustermann", "Taschengeld", GIRO, text="Gutschrift")
    monatlich(giro, 24, 40, "Tom Beispiel", "Fahrgemeinschaft", "DE00700100800000000007",
              bis=add_months(heute, -2), text="Gutschrift")
    # Kfz-Versicherung vierteljährlich
    q = start
    while q <= heute:
        giro.append(Transaction(q.replace(day=6), d(-96.50), "HUK-COBURG", "Kfz-Versicherung",
                                "DE00700500000000000008", "DE00ZZZ00000456789", "HK-10004", buchungstext="Lastschrift"))
        q = add_months(q, 3)
    # Alltag
    laeden = [("Kaufland", 14, 72, 0.16), ("LIDL", 8, 46, 0.16), ("PENNY", 5, 32, 0.14), ("ROSSMANN", 4, 28, 0.07),
              ("Restaurant Beispiel", 15, 42, 0.07), ("Starbucks", 4, 13, 0.06), ("ZALANDO", 19, 85, 0.05),
              ("Shell", 38, 74, 0.08)]
    tag = start
    while tag <= heute:
        for name, lo, hi, chance in laeden:
            if rnd.random() < chance:
                giro.append(Transaction(tag, d(-rnd.uniform(lo, hi)), name, f"Kartenzahlung {tag:%d.%m.}",
                                        buchungstext="Kartenzahlung"))
        if rnd.random() < 0.04:
            giro.append(Transaction(tag, d(-rnd.choice([50, 100])), "Geldautomat", "Bargeldauszahlung",
                                    buchungstext="Auszahlung"))
        tag += timedelta(days=1)
    # Zweitbank: Tagesgeld-Zinsen und eine einzelne Buchung
    monatlich(tg, 28, lambda t: 14 + (t.month % 3), "DKB", "Zinsgutschrift", text="Zinsen")
    monatlich(zweit, 14, -30, "Volkshochschule", "Kursgebühr", ab=add_months(start, 2), bis=add_months(start, 2))
    n26 += [Transaction(heute - timedelta(days=n), d(-v), name, "Kartenzahlung", buchungstext="Kartenzahlung")
            for n, v, name in [(2, 21.30, "Thalia"), (6, 13.50, "Eventim"), (13, 9.80, "Starbucks"),
                               (41, 54.0, "IKEA")]]
    return {"giro": giro, "spar": spar, "zweit": zweit, "tg": tg, "n26": n26}


def erzeugen(settings: Settings, heute: date | None = None) -> None:
    heute = heute or date.today()
    rnd = random.Random(42)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    S = make_sessionmaker(settings.db_url, settings.db_schluessel())
    vault = Vault.from_file(settings.key_file)
    jetzt = datetime.now()
    with S() as s:
        if s.scalar(select(Account).limit(1)):
            raise SystemExit("Die Datenbank enthält schon Daten – bitte ein leeres Verzeichnis verwenden.")
        dummy = vault.encrypt("demo")
        sparkasse = Connection(bank="sparkasse", name="Sparkasse Musterstadt", blz="50050000",
                               server_url="https://fints.example.org/", login_enc=dummy, pin_enc=dummy, status="ok",
                               tan_verfahren_name="pushTAN", letzter_erfolg=jetzt - timedelta(minutes=37),
                               letzte_freigabe=jetzt - timedelta(days=24))
        dkb = Connection(bank="dkb", name="DKB", blz="12030000", server_url="https://fints.example.org/",
                         login_enc=dummy, pin_enc=dummy, status="freigabe_noetig", tan_verfahren_name="DKB-App",
                         meldung="Die Freigabe ist nicht rechtzeitig erfolgt.",
                         letzter_erfolg=jetzt - timedelta(days=2, hours=3), letzte_freigabe=jetzt - timedelta(days=91))
        comdirect = Connection(bank="comdirect", name="comdirect", blz="20041100",
                               server_url="https://fints.example.org/", login_enc=dummy, pin_enc=dummy, status="ok",
                               tan_verfahren_name="photoTAN", letzter_erfolg=jetzt - timedelta(minutes=37), letzte_freigabe=jetzt - timedelta(days=51))
        n26 = Connection(art="enablebanking", bank="n26", name="N26", blz="", server_url="", login_enc=dummy,
                         pin_enc=dummy, status="ok", letzter_erfolg=jetzt - timedelta(minutes=36))
        s.add_all([sparkasse, dkb, comdirect, n26])
        s.flush()

        def konto(name, quelle, typ, gruppe, iban=None, conn=None, stand=None):
            a = Account(name=name, quelle=quelle, typ=typ, gruppe=gruppe, iban=iban,
                        connection_id=conn.id if conn else None, zuletzt_aktualisiert=stand)
            s.add(a)
            s.flush()
            return a

        giro = konto("Girokonto", "sparkasse", "giro", "Tägliche Konten", GIRO, sparkasse, sparkasse.letzter_erfolg)
        zweitgiro = konto("Girokonto", "dkb", "giro", "Tägliche Konten", ZWEITGIRO, dkb, dkb.letzter_erfolg)
        n26_konto = konto("Hauptkonto", "n26", "giro", "Tägliche Konten", N26, n26, n26.letzter_erfolg)
        bargeld = konto("Bargeld", "manuell", "giro", "Tägliche Konten")
        santander = konto("Santander Visa", "csv", "kreditkarte", "Tägliche Konten")
        santander.aktiv = False
        spar = konto("Sparkonto", "sparkasse", "spar", "Sparkonten", SPAR, sparkasse, sparkasse.letzter_erfolg)
        tg = konto("Tagesgeld", "dkb", "spar", "Sparkonten", TAGESGELD, dkb, dkb.letzter_erfolg)
        depot = konto("Depot", "comdirect", "depot", "Sparkonten", None, comdirect, comdirect.letzter_erfolg)
        kaution = konto("Mietkaution", "manuell", "virtuell", "Virtuell")

        b = _buchungen(heute, rnd)
        for acc, liste in ((giro, b["giro"]), (spar, b["spar"]), (zweitgiro, b["zweit"]), (tg, b["tg"]),
                           (n26_konto, b["n26"])):
            speichere_transaktionen(s, acc, liste)
        speichere_transaktionen(s, bargeld, [Transaction(heute - timedelta(days=9), d(150), "Geldautomat", ""),
                                             Transaction(heute - timedelta(days=4), d(-23.40), "Wochenmarkt", ""),
                                             Transaction(heute - timedelta(days=1), d(-8.90), "Bäckerei", "")], True)
        speichere_transaktionen(s, kaution, [Transaction(heute - timedelta(days=400), d(2100), "Mietkaution", "")], True)

        saldo_setzen(s, giro, heute, d(2874.36))
        saldo_setzen(s, spar, heute, d(8650))
        saldo_setzen(s, zweitgiro, heute - timedelta(days=2), d(418.90))
        saldo_setzen(s, tg, heute - timedelta(days=2), d(6930.25))
        saldo_setzen(s, n26_konto, heute, d(163.70))
        # Depot: monatliche Snapshots mit Wertentwicklung
        for i in range(14, -1, -1):
            tag = add_months(heute, -i)
            saldo_setzen(s, depot, tag, d(11199.94 + 215 * (14 - i) + (rnd.uniform(-280, 280) if i else 0)))
        holdings_setzen(s, depot, heute, [
            FetchedHolding("IE00B3RBWM25", "Vanguard FTSE All-World", Decimal("82"), Decimal("121.50"), d(9963),
                           heute),
            FetchedHolding("LU0908500753", "Amundi Stoxx Europe 600", Decimal("17"), Decimal("249.82"), d(4246.94),
                           heute),
        ])
        s.add_all([Budget(kategorie="Lebensmittel", limit=d(450)), Budget(kategorie="Restaurants", limit=d(120)),
                   Budget(kategorie="Shopping", limit=d(150))])
        markiere_interne_umbuchungen(s)
        s.flush()
        for c in sync_contracts(s, heute).neu:
            c.bestaetigt = c.name not in ("Deezer", "HUK-COBURG")  # zwei Vorschläge bleiben zum Ausprobieren offen
        s.add_all([
            Notice(art="neuer_vertrag", titel="Neuer Vertrag erkannt: YouTube Premium", text="12,99 € monatlich",
                   erstellt_am=jetzt - timedelta(days=5)),
            Notice(art="betrag_gestiegen", titel="Telekom ist teurer geworden", text="34,95 € → 39,95 €",
                   erstellt_am=jetzt - timedelta(days=2)),
            Notice(art="freigabe_noetig", titel="DKB: Abruf pausiert",
                   text="Die Bank verlangt eine Freigabe. Tippe hier und starte den Abruf, wenn du deine Banking-App zur Hand hast.",
                   link=f"#/verbindung/{dkb.id}", erstellt_am=jetzt - timedelta(hours=20)),
        ])
        # Als neu markiert bleiben nur die letzten Buchungen eines Kontos
        s.execute(update(TransactionRow).where((TransactionRow.account_id != n26_konto.id)
                                               | (TransactionRow.buchungsdatum < heute - timedelta(days=7)))
                  .values(gesehen=True))
        s.commit()
    print(f"Demo-Daten angelegt in {settings.data_dir}")


if __name__ == "__main__":
    erzeugen(Settings.from_env())
