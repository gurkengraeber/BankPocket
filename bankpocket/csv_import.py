"""CSV-Import für Bank-Exporte (Standard: ING-Girokonto-Export).

Neben ING (und ähnlichen Exporten) erkennt er N26 und Revolut: Komma als Trenner, Datum und Betrag
englisch ("2026-09-15", "-12.50"), bei Revolut mit Uhrzeit, Gebühr und Status je Zeile.

Das ING-Format hat einen Metadaten-Block vor der Kopfzeile, Semikolon als
Trenner, deutsche Zahlen ("-1.234,56") und Datumsangaben (TT.MM.JJJJ).
Spaltennamen werden über Aliase erkannt, damit auch ähnliche Exporte
(z. B. Consorsbank) mit `--delimiter`/Aliasen laufen.
"""
from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import waehrung
from .models import Transaction

ALIASES = {
    "datum": ["buchung", "buchungstag", "buchungsdatum", "datum", "booking date", "completed date", "abschlussdatum", "date"],
    "datum_alt": ["started date", "startdatum"],  # Revolut: noch nicht abgeschlossene Zeilen haben nur dieses Datum
    "gegenpartei": ["auftraggeber/empfänger", "auftraggeber/empfaenger", "empfänger", "sender / empfänger",
                    "sender/empfänger", "sender / empfaenger", "empfänger/auftraggeber", "zahlungsempfänger",
                    "name zahlungsbeteiligter", "beguenstigter/zahlungspflichtiger",
                    "begünstigter/zahlungspflichtiger", "gegenpartei", "partner name", "partnername", "payee name",
                    "payer name", "name", "merchant", "description", "beschreibung"],
    "zweck": ["verwendungszweck", "payment reference", "zahlungsreferenz", "description"],
    "buchungstext": ["buchungstext", "umsatzart", "buchungsart", "type", "typ", "transaktionstyp"],
    "betrag": [*waehrung.BETRAG_IN_EURO, "betrag", "umsatz", "amount"],
    "iban": ["iban", "iban zahlungsbeteiligter", "kontonummer/iban", "partner iban", "counterparty", "payee account number"],
    "glaeubiger": ["gläubiger-id", "glaeubiger-id", "gläubigeridentifikationsnummer"],
    "mandat": ["mandatsreferenz", "mandat"],
    "saldo": ["saldo", "kontostand", "balance", "running balance"],
    "gebuehr": ["fee", "gebühr", "gebuehr"],  # Revolut: wird vom Betrag abgezogen
    "status": ["state", "status"],
}
# Zeilen in diesen Zuständen sind keine echten Buchungen (Revolut: PENDING, REVERTED, DECLINED, FAILED)
NICHT_GEBUCHT = {"pending", "reverted", "declined", "failed", "ausstehend", "storniert", "abgelehnt", "fehlgeschlagen",
                 "zurückgebucht", "zurueckgebucht"}

_RE_GEGENPARTEI_IM_TEXT = re.compile(r"(?:Auftraggeber|Empf[aä]nger):\s*(.+?)\s+Buchungstext:\s*(.*)", re.I | re.S)
_RE_CID = re.compile(r"\b([A-Z]{2}\d{2}[A-Z0-9]{3}\d{8,})\b")
_RE_MREF = re.compile(r"Mandats?-?ref(?:erenz)?\.?:?\s*([A-Za-z0-9\-_/.]{3,})", re.I)
_RE_CID_LABEL = re.compile(r"Gl[aä]ubiger-?ID:?\s*([A-Z]{2}\d{2}[A-Z0-9]{3}\d{8,})", re.I)
_RE_IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}\s?[A-Z0-9]{0,4})\b")


def parse_amount(text: str) -> Decimal:
    t = text.strip().replace("€", "").replace(" ", "")
    if "," in t and "." in t:  # beides: das letzte Zeichen ist das Dezimalzeichen ("1.234,56" bzw. "1,234.56")
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    try:
        return Decimal(t)
    except InvalidOperation as e:
        raise ValueError(f"Ungültiger Betrag: {text!r}") from e


def parse_date(text: str) -> date:
    t = text.strip().replace("T", " ").split(" ")[0]  # Uhrzeit abschneiden ("2026-09-15 10:23:45")
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Ungültiges Datum: {text!r}")


def extract_sepa_ids(zweck: str) -> tuple[str, str]:
    """Gläubiger-ID und Mandatsreferenz aus dem Verwendungszweck ziehen."""
    cid = _RE_CID_LABEL.search(zweck) or _RE_CID.search(zweck)
    mref = _RE_MREF.search(zweck)
    return (cid.group(1).upper() if cid else "", mref.group(1) if mref else "")


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _find_header(lines: list[str], delimiter: str) -> int:
    for i, line in enumerate(lines):
        cells = [c.strip().strip('"').lower() for c in line.split(delimiter)]
        if any(c in ALIASES["datum"] + ALIASES["datum_alt"] for c in cells) and any(c in ALIASES["betrag"] for c in cells):
            return i
    raise ValueError("Keine Kopfzeile mit Datum- und Betrag-Spalte gefunden")


def _kopfzeile(lines: list[str], delimiter: str) -> tuple[str, int]:
    """Gewünschtes Trennzeichen zuerst; passt es nicht (N26 und Revolut trennen mit Komma), das andere probieren."""
    for d in dict.fromkeys((delimiter, ",", ";")):
        try:
            return d, _find_header(lines, d)
        except ValueError:
            continue
    raise ValueError("Keine Kopfzeile mit Datum- und Betrag-Spalte gefunden")


def load_transactions(path: str | Path, delimiter: str = ";") -> list[Transaction]:
    return parse_transactions(Path(path).read_bytes(), delimiter)


def parse_transactions(raw: bytes, delimiter: str = ";") -> list[Transaction]:
    text = _decode(raw)
    lines = text.splitlines()
    delimiter, start = _kopfzeile(lines, delimiter)
    reader = csv.reader(io.StringIO("\n".join(lines[start:])), delimiter=delimiter)
    raw_header = [h.strip() for h in next(reader)]
    header = [h.lower() for h in raw_header]

    def spalten(key: str) -> list[int]:
        # Passende Spalten in der Reihenfolge der Aliase; bei doppelten Spaltennamen (ING: "Währung" 2x) zählt das
        # erste Vorkommen. Ist die erste Spalte in einer Zeile leer, zählt die nächste (Wise: Zahler oder Empfänger).
        return list(dict.fromkeys(header.index(alias) for alias in ALIASES[key] if alias in header))

    idx = {k: spalten(k) for k in ALIASES}
    out: list[Transaction] = []
    for row in reader:
        if not row or all(not c.strip() for c in row):
            continue

        def get(key: str) -> str:
            for i in idx[key]:
                if i < len(row) and row[i].strip():
                    return row[i].strip()
            return ""

        if get("status").lower() in NICHT_GEBUCHT:
            continue
        zweck, gegenpartei = get("zweck"), get("gegenpartei")
        if not idx["zweck"]:  # Commerzbank: alles in einer Spalte („Auftraggeber: … Buchungstext: … Ref. …“)
            zweck = get("buchungstext")
            m = _RE_GEGENPARTEI_IM_TEXT.search(zweck)
            if m and not gegenpartei:
                gegenpartei, zweck = m.group(1).strip(), (m.group(2) or "").strip() or zweck
        cid, mref = get("glaeubiger"), get("mandat")
        if not (cid and mref):
            cid2, mref2 = extract_sepa_ids(zweck)
            cid, mref = cid or cid2, mref or mref2
        iban = get("iban")
        if not iban:
            m = _RE_IBAN.search(zweck)
            iban = m.group(1).replace(" ", "") if m else ""
        out.append(Transaction(
            buchungsdatum=parse_date(get("datum") or get("datum_alt")),
            betrag=parse_amount(get("betrag")) - (parse_amount(get("gebuehr")) if get("gebuehr") else 0),
            gegenpartei=gegenpartei,
            verwendungszweck=zweck,
            iban_gegenpartei=iban.replace(" ", ""),
            glaeubiger_id=cid,
            mandatsreferenz=mref,
            saldo=parse_amount(get("saldo")) if get("saldo") else None,
            buchungstext=get("buchungstext")[:80],
            waehrung=waehrung.aus_csv({h: row[i] for i, h in reversed(list(enumerate(header))) if i < len(row)}) or "",
            rohdaten=json.dumps(list(zip(raw_header, row)), ensure_ascii=False),
        ))
    return out


# ---------- Depotübersicht (z. B. Consorsbank „Depotübersicht … Kompakt“) ----------
DEPOT_SPALTEN = {
    "name": ["name", "bezeichnung", "wertpapier"],
    "symbol": ["isin", "wkn"],
    "menge": ["stück/nominal", "stueck/nominal", "stück", "anzahl", "bestand"],
    "einstand": ["einstandskurs inkl. nk", "einstandskurs", "kaufkurs"],
    "kurs": ["kurs", "aktueller kurs"],
    "wert": ["gesamtwert", "kurswert", "wert"],
}
_RE_WERTPAPIER = re.compile(r"[A-Z0-9]{6}|[A-Z]{2}[A-Z0-9]{9}\d")  # WKN oder ISIN
_RE_SUMME = re.compile(r"(?:gesamt|(?:zwischen)?summe|depotwert|depotvolumen).*|total:?", re.I)
_RE_EXPORTDATUM = re.compile(r"\b(\d{2}\.\d{2}\.\d{4})\b")


def parse_depot(raw: bytes, delimiter: str = ";", bisher: str | None = None) -> dict | None:
    """Eine Depotübersicht lesen: {"datum", "positionen": [{name, symbol, menge, kurs, einstand, wert}], "unlesbar"}.
    „unlesbar“ nennt Wertpapiere, bei denen Stückzahl oder Wert fehlen: Der Import ersetzt den Bestand, sie dürfen
    darum nicht still wegfallen. „bisher“ ist die Währung, in der das Depot schon geführt wird.
    None, wenn die Datei keine Positionsliste ist (dann ist es ein normaler Kontoauszug)."""
    lines = _decode(raw).splitlines()
    kopf = None
    for i, line in enumerate(lines):
        zellen = [c.strip().strip('"').lower() for c in line.split(delimiter)]
        if (any(c in DEPOT_SPALTEN["menge"] for c in zellen) and any(c in DEPOT_SPALTEN["wert"] for c in zellen)
                and any(c in DEPOT_SPALTEN["symbol"] for c in zellen)):
            kopf = i
            break
    if kopf is None:
        return None
    reader = csv.reader(io.StringIO("\n".join(lines[kopf:])), delimiter=delimiter)
    header = [h.strip().lower() for h in next(reader)]

    def spalte(key: str) -> int | None:
        return next((header.index(a) for a in DEPOT_SPALTEN[key] if a in header), None)

    idx = {k: spalte(k) for k in DEPOT_SPALTEN}

    def in_waehrung(row: list[str], key: str) -> str | None:
        """Inhalt der Währungsspalte dahinter („Gesamtwert“ → „Gesamtwert Währung“). None ohne solche Spalte."""
        i = idx[key]
        j = next((j for j, h in enumerate(header) if i is not None and h.startswith(header[i] + " währung")), None)
        return None if j is None or j >= len(row) or not row[j].strip() else waehrung.kuerzel(row[j]) or row[j].strip()

    positionen, unlesbar = [], []
    for row in reader:
        def get(key: str) -> str:
            i = idx[key]
            return row[i].strip() if i is not None and i < len(row) else ""
        if not get("menge") and not _RE_WERTPAPIER.fullmatch(get("symbol")):
            wert = get("wert")
            if get("name") and wert and wert.lower() != header[idx["wert"]] and not any(
                    _RE_SUMME.fullmatch(get(k)) for k in ("name", "symbol")):
                unlesbar.append(get("name"))
            continue  # sonst Leerzeilen, Überschriften und Summen
        try:
            menge, wert = parse_amount(get("menge")), parse_amount(get("wert"))
            kurs = parse_amount(get("kurs")) if get("kurs") else None
            einstand = parse_amount(get("einstand")) if get("einstand") else None
            art = in_waehrung(row, "wert") or waehrung.EURO
            # Kurs und Kaufkurs in einer anderen Währung (oder in Prozent bei Anleihen) passen nicht zum Wert
            if in_waehrung(row, "kurs") not in (None, art):
                kurs = (wert / menge).quantize(Decimal("0.0001")) if menge else None
            if in_waehrung(row, "einstand") not in (None, art):
                einstand = None
        except ValueError:
            menge = None
        if menge is None or not get("symbol"):
            unlesbar.append(get("name") or get("symbol") or "Ohne Namen")
            continue
        positionen.append({"name": get("name") or get("symbol"), "symbol": get("symbol"), "menge": menge, "kurs": kurs,
                           "einstand": einstand, "wert": wert, "waehrung": art})
    if not positionen and not unlesbar:
        return None
    # Ein Depot hat eine Währung. Positionen in einer anderen lassen sich nicht dazuzählen.
    arten = Counter(p["waehrung"] for p in positionen)
    fuehrend = bisher if bisher in arten else waehrung.EURO if waehrung.EURO in arten or not arten else arten.most_common(1)[0][0]
    unlesbar += [f"{p['name']} ({p['waehrung']})" for p in positionen if p["waehrung"] != fuehrend]
    positionen = [p for p in positionen if p["waehrung"] == fuehrend]
    # Das Exportdatum steht im Kopf der Datei (z. B. „03.10.2026, 19:25:34“)
    datum = None
    for line in lines[:kopf]:
        m = _RE_EXPORTDATUM.search(line)
        if m:
            datum = parse_date(m.group(1))
            break
    return {"datum": datum, "positionen": positionen, "unlesbar": unlesbar, "waehrung": fuehrend}
