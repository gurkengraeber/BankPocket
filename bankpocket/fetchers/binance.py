"""Binance: Guthaben über einen read-only API-Schlüssel, bewertet in Euro.

Schlüssel in Binance anlegen: Profil → API-Verwaltung → „System generated“, nur „Lesen“ erlauben
(kein Handel, keine Auszahlung), optional auf die IP deines Heimanschlusses beschränken.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlencode

import httpx

from .base import FetchedAccount, FetchedHolding, FetchError, FetchResult, Interaktion, PinFalsch

log = logging.getLogger(__name__)

BASIS = "https://api.binance.com"
BRUECKEN = ("USDT", "BTC", "USDC", "FDUSD", "BNB", "ETH")
SCHLUESSEL_UNGUELTIG = {-2008, -2014, -2015, -1022}
NAMEN = {"BTC": "Bitcoin", "ETH": "Ethereum", "BNB": "BNB", "SOL": "Solana", "XRP": "XRP", "ADA": "Cardano",
         "DOT": "Polkadot", "DOGE": "Dogecoin", "USDT": "Tether", "USDC": "USD Coin", "EUR": "Euro",
         "LINK": "Chainlink", "AVAX": "Avalanche", "MATIC": "Polygon", "POL": "Polygon", "LTC": "Litecoin"}
CENT = Decimal("0.01")
RUECKBLICK_TAGE = 29  # Binance gibt Tagesstände nur für weniger als 30 Tage heraus


def kursweg(asset: str, preise: dict[str, Decimal], _tief: bool = False) -> list[tuple[str, bool]] | None:
    """Handelspaare, die von einem Asset zum Euro führen, je mit „umgekehrt?“: direkt, invers (EURUSDT) oder über
    eine Brücke (z. B. SOL→USDT→EUR). None = kein Weg."""
    if asset == "EUR":
        return []
    if f"{asset}EUR" in preise:
        return [(f"{asset}EUR", False)]
    if preise.get(f"EUR{asset}"):
        return [(f"EUR{asset}", True)]
    if _tief:
        return None
    for b in BRUECKEN:
        if b != asset and f"{asset}{b}" in preise:
            rest = kursweg(b, preise, _tief=True)
            if rest is not None:
                return [(f"{asset}{b}", False), *rest]
    return None


def eur_kurs(asset: str, preise: dict[str, Decimal]) -> Decimal | None:
    """Euro-Preis eines Assets."""
    weg = kursweg(asset, preise)
    return None if weg is None else _kurs_auf_weg(weg, preise)


def _kurs_auf_weg(weg: list[tuple[str, bool]], preise: dict[str, Decimal]) -> Decimal | None:
    kurs = Decimal(1)
    for paar, umgekehrt in weg:
        if not preise.get(paar):
            return None
        kurs = kurs / preise[paar] if umgekehrt else kurs * preise[paar]
    return kurs


def _code(r: httpx.Response):
    try:
        daten = r.json()
    except ValueError:
        return None
    return daten.get("code") if isinstance(daten, dict) else None


class BinanceSource:
    def __init__(self, *, login: str, pin: str, interaktion: Interaktion, heute: date | None = None,
                 http: httpx.Client | None = None, uhr=time.time, verlauf_nachladen: bool = False, **_andere):
        self.key, self.secret = login, pin
        self.ia = interaktion
        self.heute = heute or date.today()
        self.http = http or httpx.Client(timeout=20)
        self.uhr = uhr
        self.verlauf_nachladen = verlauf_nachladen
        self._versatz = 0

    def _antwort(self, r: httpx.Response):
        if r.status_code == 401 or _code(r) in SCHLUESSEL_UNGUELTIG:
            raise PinFalsch("Binance lehnt den API-Schlüssel ab – bitte Schlüssel, Secret und Leserecht prüfen. "
                            "Automatische Abrufe sind gestoppt.")
        if r.status_code >= 400:
            try:
                meldung = r.json().get("msg")
            except ValueError:
                meldung = None
            raise FetchError(f"Binance: {meldung or f'Fehler {r.status_code}'}")
        return r.json()

    def _signiert(self, methode: str, pfad: str, params: dict | None = None, nochmal: bool = True):
        mit_zeit = {**(params or {}), "timestamp": int(self.uhr() * 1000) + self._versatz, "recvWindow": 10000}
        query = urlencode(mit_zeit)
        signatur = hmac.new(self.secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        r = self.http.request(methode, f"{BASIS}{pfad}?{query}&signature={signatur}",
                              headers={"X-MBX-APIKEY": self.key})
        if nochmal and _code(r) == -1021:  # Serveruhr weicht ab → Versatz übernehmen und einmal wiederholen
            server = self.http.get(f"{BASIS}/api/v3/time").json()["serverTime"]
            self._versatz = server - int(self.uhr() * 1000)
            return self._signiert(methode, pfad, params, nochmal=False)
        return self._antwort(r)

    def _optional(self, methode: str, pfad: str, params: dict | None = None) -> object | None:
        """Zusatzguthaben (Funding, Earn): fehlende Berechtigung ist kein Grund, den Abruf abzubrechen."""
        try:
            return self._signiert(methode, pfad, params)
        except PinFalsch:
            raise
        except FetchError as e:
            log.info("Binance %s nicht verfügbar: %s", pfad, e)
            return None

    def _seiten(self, pfad: str) -> dict | None:
        """Alle Zeilen einer Simple-Earn-Liste (Binance liefert sonst nur 10 pro Seite)."""
        zeilen: list = []
        for seite in range(1, 51):
            antwort = self._optional("GET", pfad, {"current": seite, "size": 100})
            if antwort is None:
                return None if seite == 1 else {"rows": zeilen}
            neu = antwort.get("rows", [])
            zeilen += neu
            if not neu or len(zeilen) >= int(antwort.get("total") or 0):
                break
        return {"rows": zeilen}

    def _tageskurse(self, paar: str) -> dict[date, Decimal]:
        """Schlusskurse der letzten Tage (öffentlich); Binance rechnet Tage in UTC."""
        kerzen = self._antwort(self.http.get(f"{BASIS}/api/v3/klines", params={
            "symbol": paar, "interval": "1d", "limit": RUECKBLICK_TAGE + 2}))
        return {datetime.fromtimestamp(k[0] / 1000, timezone.utc).date(): Decimal(k[4]) for k in kerzen}

    def _verlauf(self, preise: dict[str, Decimal], ausserhalb: dict[str, Decimal],
                 flexibel: dict[str, Decimal]) -> dict[date, Decimal]:
        """Wert in Euro an den letzten Tagen: Bestand im Spot-Konto laut Binance × Schlusskurs des Tages.

        Für Funding und Earn kennt Binance keine früheren Tagesstände; dort gilt die heutige Menge (Näherung).
        Flexible Earn steckt je nach Konto als LD-Token schon im Spot-Bestand und zählt dann nicht noch einmal."""
        jetzt = int(self.uhr() * 1000) + self._versatz
        antwort = self._signiert("GET", "/sapi/v1/accountSnapshot", {
            "type": "SPOT", "limit": 30, "endTime": jetzt,
            "startTime": jetzt - int(timedelta(days=RUECKBLICK_TAGE).total_seconds() * 1000)})
        spot: dict[date, dict[str, Decimal]] = {}
        for stand in antwort.get("snapshotVos") or []:
            tag = datetime.fromtimestamp(stand["updateTime"] / 1000, timezone.utc).date()
            spot[tag] = {b["asset"]: Decimal(b["free"]) + Decimal(b["locked"]) for b in stand["data"]["balances"]}
        ld_im_spot = any(self._ist_ld(a, preise) for bestand in spot.values() for a in bestand)

        mengen: dict[date, dict[str, Decimal]] = {}
        for tag, bestand in spot.items():
            menge = mengen[tag] = defaultdict(Decimal, ausserhalb)
            for asset, anzahl in bestand.items():
                menge[asset[2:] if self._ist_ld(asset, preise) else asset] += anzahl
            if not ld_im_spot:
                for asset, anzahl in flexibel.items():
                    menge[asset] += anzahl

        wege = {a: kursweg(a, preise) for menge in mengen.values() for a, anzahl in menge.items() if anzahl > 0}
        kurse = {paar: self._tageskurse(paar) for paar in sorted({p for weg in wege.values() for p, _ in weg or []})}
        verlauf = {}
        for tag, menge in mengen.items():
            am_tag = {paar: k[tag] for paar, k in kurse.items() if tag in k}
            summe = Decimal(0)
            for asset, anzahl in menge.items():
                if anzahl <= 0 or wege[asset] is None:  # ohne Euro-Kurs zählt es auch im heutigen Stand nicht
                    continue
                kurs = _kurs_auf_weg(wege[asset], am_tag)
                if kurs is None:
                    break  # Kurs fehlt an diesem Tag: lieber kein Stand als ein zu niedriger
                summe += anzahl * kurs
            else:
                verlauf[tag] = summe.quantize(CENT)
        return verlauf

    @staticmethod
    def _ist_ld(asset: str, preise: dict[str, Decimal]) -> bool:
        """Alte Spar-Token (LDBTC) – nicht aber Coins, die zufällig so anfangen (LDO)."""
        return asset.startswith("LD") and kursweg(asset, preise) is None and kursweg(asset[2:], preise) is not None

    def abrufen(self) -> FetchResult:
        try:
            self.ia.melden("abruf", "Lade Guthaben von Binance …")
            preise = {p["symbol"]: Decimal(p["price"])
                      for p in self._antwort(self.http.get(f"{BASIS}/api/v3/ticker/price"))}
            menge: dict[str, Decimal] = defaultdict(Decimal)
            for b in self._signiert("GET", "/api/v3/account", {"omitZeroBalances": "true"}).get("balances", []):
                menge[b["asset"]] += Decimal(b["free"]) + Decimal(b["locked"])
            ausserhalb: dict[str, Decimal] = defaultdict(Decimal)  # nicht im Spot-Konto: Funding und gebundenes Earn
            for b in self._optional("POST", "/sapi/v1/asset/get-funding-asset") or []:
                ausserhalb[b["asset"]] += sum(Decimal(b.get(k) or 0) for k in ("free", "locked", "freeze", "withdrawing"))
            flexibel = self._seiten("/sapi/v1/simple-earn/flexible/position")
            flexibel_menge: dict[str, Decimal] = defaultdict(Decimal)
            for r in (flexibel or {}).get("rows", []):
                flexibel_menge[r["asset"]] += Decimal(r["totalAmount"])
            for r in (self._seiten("/sapi/v1/simple-earn/locked/position") or {}).get("rows", []):
                ausserhalb[r["asset"]] += Decimal(r["amount"])
            for teil in (ausserhalb, flexibel_menge):
                for asset, anzahl in teil.items():
                    menge[asset] += anzahl
        except httpx.HTTPError as e:
            raise FetchError(f"Binance nicht erreichbar: {e}") from e

        holdings = []
        for asset, anzahl in sorted(menge.items()):
            if self._ist_ld(asset, preise):  # alte Spar-Token im Spot-Konto
                if flexibel is not None:
                    continue  # schon über Simple Earn gezählt
                asset = asset[2:]
            kurs = eur_kurs(asset, preise)
            if anzahl <= 0 or kurs is None:
                if anzahl > 0:
                    log.info("Kein Euro-Kurs für %s – übersprungen", asset)
                continue
            wert = (anzahl * kurs).quantize(CENT)
            if wert >= CENT:
                holdings.append(FetchedHolding(symbol=asset, name=NAMEN.get(asset, asset), menge=anzahl,
                                               kurs=kurs.quantize(Decimal("0.0001")), wert=wert, datum=self.heute))
        holdings.sort(key=lambda h: -h.wert)
        verlauf = None
        if self.verlauf_nachladen:
            try:
                self.ia.melden("abruf", "Lade den Verlauf der letzten Wochen von Binance …")
                verlauf = self._verlauf(preise, ausserhalb, flexibel_menge)
            except (FetchError, httpx.HTTPError) as e:  # nur eine Zugabe – der heutige Stand ist schon da
                log.info("Binance-Verlauf nicht verfügbar: %s", e)
        konto = FetchedAccount(kontonummer="binance", name="Binance", typ="krypto", saldo_datum=self.heute,
                               saldo=sum((h.wert for h in holdings), Decimal(0)), holdings=holdings, saldo_verlauf=verlauf)
        return FetchResult(konten=[konto])
