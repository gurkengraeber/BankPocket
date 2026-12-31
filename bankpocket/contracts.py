"""Vertrags-/Abo-Erkennung auf einer Transaktionsliste.

Stufen (siehe Brief):
 1. SEPA-Lastschriften: Gruppierung über Gläubiger-ID + Mandatsreferenz
 2. Sonstige Zahlungen: Gegenpartei/IBAN, Betrag ±10 %, regelmäßiger Abstand
 3. PayPal: Händler aus dem Verwendungszweck
 4. Kategorisierung per Regelliste (LLM-Fallback später)
 5. Einnahmen gleich behandelt
"""
from __future__ import annotations

import calendar
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence, Set
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING

from .logos import domain_fuer
from .models import MONATE, WOCHEN_TAGE, Contract, Transaction

if TYPE_CHECKING:
    from .lernen import Gelernt

AMOUNT_TOLERANCE = Decimal("0.10")
PRICE_CHANGE_THRESHOLD = Decimal("0.02")
DICHTE_MAX = 3.0  # Buchungen pro Monat – darüber ist es ein Laden (Supermarkt, Lieferdienst), kein Vertrag
SCHWANKUNG_MAX = Decimal("0.35")  # bis hierhin gilt eine Gruppe als ein Vertrag mit variablem Betrag
TAG_TOLERANZ = 6  # monatliche Verträge werden an ähnlichen Tagen gebucht (± Tage)
GLEICH_TOLERANZ = Decimal("0.02")  # „gleicher Betrag“: Abos kosten jedes Mal dasselbe
# Hier kauft man ein – zwei ähnliche Käufe im Halbjahres- oder Jahresabstand sind Zufall, kein Vertrag
ALLTAG = {"Lebensmittel", "Drogerie", "Restaurants", "Shopping", "Tanken", "Reisen", "Bargeld", "Freizeit",
          "Gesundheit", "Haustier", "Auto", "Friseur & Pflege", "Haushalt & Möbel", "Geschenke"}
# Buchungstexte, an denen man eine regelmäßige Abbuchung erkennt
# So weist der Broker eine Sparplan-Ausführung aus – das ist per Definition ein Vertrag, auch 14-tägig oder wöchentlich
SPARPLAN_TEXTE = {"TRADING_SAVINGSPLAN_EXECUTED", "SAVINGS_PLAN_EXECUTED", "SAVINGS_PLAN_INVOICE_CREATED"}
# Erträge, deren Höhe sich jeden Monat ändert (Zinsen aufs Guthaben) – der Betrag sagt hier nichts über den Vertrag
SCHWANKENDE_ERTRAEGE = {"Zinsen", "Dividenden"}
# Kategorien, in denen auch eine Kartenzahlung fast immer ein laufender Vertrag ist
ABO_KATEGORIEN = {"Streaming", "Software/KI", "Internet & Telefon", "Versicherung", "Strom", "Fitness",
                  "Mitgliedschaft"}
_RE_ABO = re.compile(r"\babo\b|abonnement|subscription|membership|mitglied|hellofresh|\bprime\b", re.I)
WECHSEL_MAX = Decimal("0.35")  # anderes Mandat oder andere Schreibweise: so weit darf der Betrag abweichen
TARIF_MAX = Decimal("1.0")  # derselbe Empfänger, genau zum erwarteten Termin: bis zum Doppelten ist es ein neuer Tarif
# Hier laufen viele verschiedene Dienste unter einer Marke – die Marke allein sagt nicht, dass es derselbe Vertrag ist
SAMMELMARKEN = {"amazon.de", "apple.com", "google.com", "microsoft.com", "paypal.com", "klarna.com", "telekom.de"}
KEINE_IBAN = {"", "n/a", "na", "-"}  # so füllen manche Banken das IBAN-Feld bei Kartenzahlungen
_RE_DAUER = re.compile(r"lastschrift|dauerauftrag|gehalt|rente|folgelastschrift", re.I)

# turnus -> (Monate, Soll-Abstand in Tagen, Toleranz in Tagen, Mindestvorkommen)
TURNI = {
    "woechentlich": (0, 7, 2, 4),
    "zweiwoechentlich": (0, 14, 3, 4),
    "halbmonatlich": (0, 15, 4, 4),  # zweimal im Monat an festen Tagen (z. B. am 2. und 16.) – nur bei Sparplänen
    "vierwoechentlich": (0, 28, 3, 5),  # Prepaid-Aufladung, Vier-Wochen-Tarif: der Tag wandert durch den Monat
    "monatlich": (1, 30, 5, 3),
    "zweimonatlich": (2, 61, 7, 3),
    # von Hand überwiesen oder zum Quartalsende mit Feiertagen: der Abstand streut, zwei Zahlungen können reichen
    "quartalsweise": (3, 91, 18, 2),
    "halbjaehrlich": (6, 182, 12, 2),
    "jaehrlich": (12, 365, 14, 2),
}

# Reihenfolge zählt: der erste Treffer gewinnt. Stichworte werden im Namen, Verwendungszweck und Buchungstext gesucht.
AUSGABEN_REGELN: dict[str, list[str]] = {
    "Sparen": ["sparplan", "sparrate", "wertpapier", "trade republic", "scalable capital", "dow jones", "bauspar",
               "vermögenswirksam", "vermoegenswirksam", "flatex", "smartbroker", "justtrade", "finanzen.net zero",
               "bitpanda", "coinbase", "kraken", "binance"],
    "Miete": ["miete", "hausverwaltung", "wohnungsbau", "wohnungsgesellschaft", "wohnungsgenossenschaft", "vermietung",
              "nebenkosten", "hausgeld", "vonovia", "deutsche wohnen", "leg wohnen", "grand city", "lwb"],
    "Kredit & Raten": ["kreditrate", "darlehen", "ratenkredit", "ratenzahlung", "ratenkauf", "tilgung", "studienkredit",
                       "autokredit", "privatkredit", "immobilienkredit", "baufinanzierung", "bafög-rückzahlung", "kfw",
                       "consors finanz", "santander consumer", "easycredit", "teambank", "auxmoney", "smava",
                       "creditplus"],
    "Strom": ["immergrün", "immergruen", "stadtwerke", "vattenfall", "e.on", "enbw", "naturstrom", "envia", "eprimo",
              "yello", "lichtblick", "ostrom", "tibber", "polarstern", "grünwelt", "rheinenergie", "mainova", "gasag",
              "energieversorgung", "fernwärme", "fernwaerme"],
    "Internet & Telefon": ["telekom", "vodafone", "o2", "1&1", "congstar", "telefonica", "pyur", "netcologne", "m-net",
                           "deutsche glasfaser", "lebara", "aldi talk", "fraenk", "blau.de", "simyo", "winsim",
                           "drillisch", "freenet", "mobilcom"],
    "Streaming": ["netflix", "spotify", "disney", "dazn", "amazon prime", "youtube", "apple.com/bill", "audible",
                  "deezer", "apple music", "paramount", "sky deutschland", "joyn", "rtl+", "crunchyroll", "twitch",
                  "patreon"],
    "Software/KI": ["anthropic", "openai", "chatgpt", "claude.ai", "github", "google one", "google cloud",
                    "google workspace", "proton", "mailbox.org", "microsoft", "adobe", "dropbox", "icloud",
                    "1password", "bitwarden", "nordvpn", "mullvad", "jetbrains", "notion", "canva", "hetzner",
                    "netcup", "strato", "ionos", "all-inkl", "namecheap", "cloudflare", "digitalocean",
                    "amazon web services"],
    "Versicherung": ["versicherung", "allianz", "huk", "axa", "ergo", "haftpflicht", "debeka", "signal iduna", "r+v",
                     "hansemerkur", "hanse merkur", "devk", "lvm", "gothaer", "barmenia", "wgv", "cosmosdirekt",
                     "cosmos direkt", "getsafe", "krankenkasse", "aok", "barmer", "dak-gesundheit", "ikk",
                     "knappschaft"],
    "Spenden": ["spende", "unicef", "greenpeace", "ärzte ohne grenzen", "aerzte ohne grenzen", "wikimedia",
                "sea-watch", "nabu", "amnesty", "caritas", "diakonie", "betterplace", "wwf"],
    # vor allem, was sonst zufällig mit im Text steht („Arztpraxis am Theater“); Tierarzt vor Arzt
    "Haustier": ["fressnapf", "zooplus", "tierarzt", "tierärzt", "tieraerzt", "tierklinik", "tierpraxis", "tiermedizin",
                 "tierheilprakti", "tierphysio", "futterhaus", "tierfutter", "hundefutter", "katzenfutter",
                 "hundeschule", "tierbedarf"],
    "Gesundheit": ["arzt", "apotheke", "therapie", "praxis", "krankenhaus", "zahnarzt", "ärzt", "aerzt", "therapeut",
                   "psycholog", "physio", "osteopath", "heilprakti", "logopäd", "logopaed", "klinik", "klinikum",
                   "dr. med", "medizin", "gesundheit", "orthopäd", "orthopaed", "kieferorthop", "dermatolog",
                   "gynäkolog", "gynaekolog", "kardiolog", "urolog", "radiolog", "hno", "mvz", "labor", "hebamme",
                   "pflegedienst", "impfung", "medikament", "massage", "zahnreinigung", "zahnersatz", "fielmann",
                   "apollo optik", "optik", "brille", "kontaktlinsen", "hörgerät", "hoergeraet", "sanitätshaus",
                   "docmorris", "shop apotheke", "medpex"],
    "Kinder": ["kindergarten", "kita", "kitabeitrag", "kitagebühr", "kinderbetreuung", "kindertages", "tagesmutter",
               "babysitter", "hort", "schulessen", "klassenfahrt", "klassenkasse", "musikschule", "windeln",
               "spielzeug", "babymarkt", "baby walz", "jako-o", "smyths", "mytoys"],
    "Mitgliedschaft": ["ver.di", "verdi", "mitgliedsbeitrag", "verein", "e.v.", "adac", "gewerkschaft"],
    "Coworking": ["coworking", "co-working"],
    "Fitness": ["fitness", "mcfit", "urban sports", "gym", "clever fit", "john reed", "kletterhalle", "boulder"],
    "Mobilität": ["blablacar", "flix se", "flixtrain", "db vertrieb", "deutschlandticket", "bvg", "mvg", "hvv", "rmv", "flixbus", "deutsche bahn",
                  "db fernverkehr", "bahncard", "leipziger verkehrsbetriebe", "lvb", "mdv", "vbb", "kvb", "üstra",
                  "nextbike", "tier mobility", "bolt", "uber *trip", "uber trip", "free now", "freenow", "miles mobility",
                  "share now", "teilauto", "cambio", "parkhaus", "easypark", "parkster", "apcoa", "contipark", "taxi", "jobrad", "fahrrad"],
    "Bildung": ["udemy", "coursera", "volkshochschule", "hochschule", "universität", "universitaet",
                "studentenwerk", "semesterbeitrag", "duolingo", "babbel", "sprachkurs", "nachhilfe"],
    "Zeitungen & Bücher": ["zeitung", "zeitschrift", "buchhandlung", "thalia", "hugendubel", "osiander", "bücher",
                           "buecher", "zeitverlag", "spiegel-verlag", "der spiegel", "faz", "taz", "süddeutsche",
                           "sueddeutsche", "readly"],
    "Gebühren & Steuern": ["rundfunk", "beitragsservice", "finanzamt", "bundeskasse", "stadtkasse",
                           "hauptzollamt", "kfz-steuer", "kontoführung", "kontofuehrung", "entgelt", "gebühr",
                           "gebuehr"],
    # nach den Steuern: die Kfz-Steuer bleibt dort
    "Auto": ["werkstatt", "autohaus", "tüv", "reifenwechsel", "autowäsche", "leasing", "kfz", "a.t.u", "atu", "dekra",
             "reifen", "winterreifen", "sommerreifen", "reifenservice", "autoteile", "autoreparatur", "waschanlage",
             "waschstraße", "waschstrasse", "carglass", "euromaster", "pitstop", "vergölst", "fahrschule",
             "führerschein", "zulassungsstelle"],
    "Friseur & Pflege": ["friseur", "frisör", "frisoer", "barbershop", "barber", "coiffeur", "haarstudio",
                         "haarschnitt", "kosmetikstudio", "nagelstudio", "maniküre", "pediküre", "fußpflege",
                         "fusspflege", "waxing"],
    "Haushalt & Möbel": ["ikea", "obi", "hornbach", "bauhaus", "möbel", "baumarkt", "moebel", "toom", "hagebau",
                         "hellweg", "jysk", "xxxlutz", "home24", "westwing", "höffner", "segmüller", "matratze",
                         "dehner", "gartencenter", "schlüsseldienst", "handwerker", "haushaltshilfe", "putzhilfe",
                         "putzfrau", "reinigung", "textilreinigung", "waschsalon", "umzug"],
    # Alltagsausgaben – vor allem für Analysen, selten Verträge
    "Lebensmittel": ["rewe", "edeka", "aldi", "lidl", "netto", "penny", "kaufland", "alnatura", "denns",
                     "tegut", "globus", "norma", "nahkauf", "konsum", "marktkauf", "famila", "bio company", "biomarkt",
                     "flink", "knuspr", "picnic", "bofrost", "hellofresh", "supermarkt", "getränkemarkt", "getraenkemarkt",
                     "bäckerei", "baeckerei", "backwerk",
                     "fleischerei", "metzgerei"],
    "Drogerie": ["dm-drogerie", "dm drogerie", "rossmann", "budni", "douglas"],
    "Restaurants": ["lieferando", "wolt", "uber eats", "foodora", "restaurant", "mcdonald", "burger king", "starbucks",
                    "cafe", "café", "pizzeria", "imbiss", "domino", "subway", "kfc", "vapiano", "osteria", "nordsee",
                    "dean&david", "dean & david", "bistro", "döner", "doener", "sushi", "too good to go",
                    "eisdiele", "eiscafé", "gaststätte", "gasthaus", "biergarten", "mensa"],
    "Freizeit": ["kino", "cinemaxx", "cineplex", "eventim", "ticketmaster", "museum", "konzert", "theater", "steam",
                 "playstation", "nintendo", "xbox", "schwimmbad", "bowling", "ticketswap"],
    "Geschenke": ["geschenk", "blumen", "blumenladen", "blumenstrauß", "florist", "fleurop", "blume2000",
                  "geburtstag", "hochzeit"],
    "Shopping": ["amazon", "zalando", "otto", "ebay", "mediamarkt", "saturn", "decathlon", "h&m",
                 "about you", "galeria", "tk maxx", "primark", "c&a", "deichmann", "snipes", "zara", "uniqlo",
                 "tchibo", "tedi", "woolworth",
                 "temu", "shein", "aliexpress", "etsy", "vinted", "kleinanzeigen", "conrad", "cyberport",
                 "notebooksbilliger", "alternate", "galaxus"],
    "Tanken": ["aral", "shell", "esso", "tankstelle", "totalenergies", "jet tankstelle", "orlen", "avia", "star tank",
               "tamoil", "agip"],
    "Reisen": ["booking.com", "airbnb", "lufthansa", "ryanair", "eurowings", "hotel", "bahn.de", "easyjet",
               "condor", "wizz air", "hostel", "expedia", "ferienwohnung", "check24 reise"],
    "Bargeld": ["geldautomat", "bargeldauszahlung", "auszahlung atm", "bargeld"],
}
EINNAHMEN_REGELN: dict[str, list[str]] = {
    "Lohn / Gehalt": ["gehalt", "lohn", "bezüge", "bezuege", "rente"],
    "Zinsen": ["zinsen", "zinsgutschrift"],
    "Dividenden": ["dividende", "ausschüttung", "ausschuettung", "ertragsgutschrift", "kupon"],
    "Staatliche Leistungen": ["familienkasse", "kindergeld", "elterngeld", "bafög", "bafoeg", "arbeitsagentur",
                              "bundesagentur für arbeit", "jobcenter", "wohngeld", "krankengeld"],
    "Erstattung": ["erstattung", "rückerstattung", "rueckerstattung", "refund", "retoure", "storno", "rückzahlung",
                   "rueckzahlung", "finanzamt"],
    "Verkäufe": ["vinted", "kleinanzeigen", "ebay", "momox", "rebuy"],
}
# Kurze Namen, die auch in anderen Wörtern stecken („ergo“ in Ergotherapie, „huk“ in Schuhkauf, „esso“ in Espresso):
# Sie zählen nur als eigenes Wort; Ziffern und Zeichen daneben stören nicht („HUK24“).
GANZE_WORTE = {"ergo", "huk", "axa", "aok", "ikk", "lvm", "wgv", "o2", "gym", "canva", "nabu", "wwf", "verdi", "lwb",
               "bvg", "mvg", "hvv", "rmv", "lvb", "mdv", "vbb", "kvb", "bolt", "yello", "aldi", "norma", "netto", "flink",
               "wolt", "kfc", "otto", "obi", "toom", "zara", "tedi", "temu", "aral", "shell", "esso", "avia", "agip",
               "hno", "mvz", "labor", "mensa", "kita", "hort", "faz", "taz", "atu", "kfw", "reifen", "barber", "reinigung",
               "blumen", "taxi"}
# Stichworte, die auch Teil längerer Wörter sein dürfen (Sportverein, Hautarzt), aber nicht von diesen
STICHWORT_MUSTER = {
    "verein": re.compile(r"verein(?!bar|fach|zelt|heit|nahm|t)"),  # nicht: laut Vereinbarung
    "arzt": re.compile(r"(?<!schw)(?<!h)arzt"),  # nicht: Schwarztee, Harztherme
}
BEITRAG = "Beitrag"  # Geld zwischen der eigenen und einer gemeinsamen Kasse
FALLBACK = {"ausgabe": "Sonstiges", "einnahme": "Sonstige Einnahmen"}
# Kreditkarten nennen die Art des Händlers (englisch, vom Kartennetz). Gilt nur für den Buchungstext und erst,
# wenn der Händlername nichts hergibt.
HAENDLERART_REGELN: dict[str, list[str]] = {
    "Auto": ["auto service", "automotive", "car wash", "auto parts", "tire store", "motor vehicle", "towing",
             "auto dealer"],
    "Mobilität": ["transportation", "passenger railway", "bus line", "taxicab", "limousine", "commuter", "toll",
                  "automobile rental", "car rental", "parking", "ferries", "bicycle"],
    "Bargeld": ["auto cash", "automated cash", "cash disburse", "manual cash"],
    "Reisen": ["airline", "air carrier", "lodging", "hotel", "motel", "travel agenc", "tour operator", "cruise",
               "campground"],
    "Lebensmittel": ["grocery", "supermarket", "bakeries", "food store", "convenience store", "dairy", "candy",
                     "pkg stores", "package store", "beer", "wine", "liquor"],
    "Restaurants": ["eating place", "restaurant", "fast food", "drinking place", "caterer"],
    "Tanken": ["service station", "fuel dealer", "automated fuel"],
    "Gesundheit": ["drug store", "pharmac", "doctor", "dentist", "medical", "hospital", "optician", "optometrist",
                   "chiropract"],
    "Drogerie": ["cosmetic store"],
    "Friseur & Pflege": ["barber", "beauty shop"],
    "Haustier": ["veterinary", "pet shop", "pet store"],
    "Kinder": ["child care"],
    "Software/KI": ["digital goods", "computer software", "computer network", "information retrieval",
                    "data processing"],
    "Internet & Telefon": ["telecommunication", "telephone service"],
    "Freizeit": ["motion picture", "amusement", "theatrical", "recreation", "tourist attraction", "video game",
                 "bowling", "sporting and recreational", "ticket agenc"],
    "Bildung": ["school", "college", "universit", "educational"],
    "Zeitungen & Bücher": ["book store", "news dealer"],
    "Versicherung": ["insurance"],
    "Haushalt & Möbel": ["furniture", "hardware store", "home supply"],
    "Geschenke": ["gift", "florist"],
    "Shopping": ["clothing", "apparel", "department store", "electronics", "shoe store", "sporting goods",
                 "variety store", "discount store", "jewelry", "hobby", "toy", "record store", "music store", "mail order", "direct marketing"],
    "Gebühren & Steuern": ["government service", "tax payment", "postal service", "courier service"],
}
# Sparen ist Vermögensaufbau, keine Ausgabe -> zählt nicht in Ø Ausgaben/Monat.
NICHT_AUSGABEN = {"Sparen"}

_RE_PAYPAL_EINKAUF = re.compile(r"Ihr Einkauf bei\s+(.+?)(?:\s*[,.;]|\s{2,}|$)", re.I)
_RE_PAYPAL_PREFIX = re.compile(r"PP\.\d+\.PP\s*\.\s*(.+?)\s*[,.;]", re.I)
_RE_NOISE = re.compile(r"\d+|[^\w\s]|\b(gmbh|ag|kg|se|ug|e\s?k|co|sagt danke)\b", re.I)


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def naechster_termin(d: date, turnus: str, k: int = 1) -> date:
    """Der k-te Termin nach d im Rhythmus des Vertrags."""
    if turnus in WOCHEN_TAGE:
        return d + timedelta(days=k * WOCHEN_TAGE[turnus])
    return add_months(d, k * MONATE[turnus])


def normalize(name: str) -> str:
    return " ".join(_RE_NOISE.sub(" ", name.lower()).split())


def _paypal_haendler(name: str, zweck: str) -> str | None:
    if "paypal" not in name.lower():
        return None
    for rx in (_RE_PAYPAL_EINKAUF, _RE_PAYPAL_PREFIX):
        m = rx.search(zweck)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return None


def paypal_merchant(t: Transaction) -> str | None:
    return _paypal_haendler(t.gegenpartei, t.verwendungszweck)


def haendler_schluessel(name: str, zweck: str = "") -> str:
    """Normalisierter Händlername – bei PayPal der eigentliche Händler. Schlüssel für die KI-Einordnung."""
    return normalize(_paypal_haendler(name, zweck) or name)


@dataclass(frozen=True)
class Teilung:
    """Was eine Kasse über andere weiß, mit denen sie ein Mitglied teilt (teilen.py). Leer ohne gemeinsame Kassen."""
    name: str | None = None  # Name der gemeinsamen Kasse, None bei einer privaten
    beitrag_ibans: Set[str] = frozenset()  # Konten der anderen Kassen: Überweisungen dorthin sind Beiträge
    abgegeben: Mapping[int, str] = field(default_factory=dict)  # eigenes Konto → Kasse, in die es liefert
    geliefert: Mapping[int, tuple[int, str]] = field(default_factory=dict)  # Konto → (Person, Name), deren Zugang es füllt


@dataclass
class Zuordnung:
    """Was eine Kasse über die eingebauten Regeln hinaus weiß. Jede Kasse hat ihre eigene (AppContext.zuordnung);
    welche gerade gilt, legt AppContext.aktiv() fest."""
    # Vom Nutzer angelegte Regeln: (stichwort, kategorie, typ). Aus der DB geladen (regeln_laden).
    regeln: Sequence[tuple[str, str, str]] = ()
    # Von der KI eingeordnete Händler: (typ, händlerschlüssel) → Kategorie. Aus der DB geladen (ki.laden).
    ki: Mapping[tuple[str, str], str] = field(default_factory=dict)
    gelernt: Gelernt | None = None  # aus den Korrekturen der Kasse gelernt (lernen.laden), None = abgeschaltet
    teilung: Teilung = field(default_factory=Teilung)
    eingeordnet_mit: Set[str] = frozenset()  # beitrag_ibans, nach denen die vorhandenen Buchungen eingeordnet sind


_OHNE_KASSE = Zuordnung()  # nur eingebaute Regeln, z. B. für detect.py – wird nie beschrieben
_aktive_zuordnung: ContextVar[Zuordnung | None] = ContextVar("aktive_zuordnung", default=None)


def zuordnung() -> Zuordnung:
    return _aktive_zuordnung.get() or _OHNE_KASSE


@contextmanager
def zuordnung_aktiv(z: Zuordnung):
    """z gilt für alles, was in diesem Block läuft. Eigene Threads erben das nicht und brauchen einen eigenen Block."""
    marke = _aktive_zuordnung.set(z)
    try:
        yield
    finally:
        _aktive_zuordnung.reset(marke)


def kasse_aktiv() -> bool:
    return _aktive_zuordnung.get() is not None


def _beschreibbar() -> Zuordnung:
    z = _aktive_zuordnung.get()
    if z is None:
        raise RuntimeError("Regeln lassen sich nur innerhalb einer Kasse setzen (AppContext.aktiv).")
    return z


# Beide ersetzen den Inhalt in einem Schritt: Ein gleichzeitig laufender Abruf sieht nie eine halb gefüllte Liste.
def regeln_setzen(regeln: list[tuple[str, str, str]]) -> None:
    _beschreibbar().regeln = tuple(sorted(((w.lower(), k, t) for w, k, t in regeln), key=lambda r: -len(r[0])))


def ki_kategorien_setzen(kategorien: dict[tuple[str, str], str]) -> None:
    _beschreibbar().ki = dict(kategorien)


def gelernt_setzen(gelernt: Gelernt | None) -> None:
    _beschreibbar().gelernt = gelernt


def gelernte_kategorie(name: str, purpose: str, typ: str) -> str | None:
    gelernt = zuordnung().gelernt
    return gelernt.kategorie(name, purpose, typ) if gelernt else None


def _trifft(stichwort: str, text: str) -> bool:
    if stichwort not in text:
        return False
    if muster := STICHWORT_MUSTER.get(stichwort):
        return bool(muster.search(text))
    return stichwort not in GANZE_WORTE or bool(
        re.search(rf"(?<![a-zäöüß]){re.escape(stichwort)}(?![a-zäöüß])", text))


_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_RE_BEZAHLT = re.compile(r"karte|visa|mastercard|lastschrift|debit|apple pay|google pay", re.I)
# Marken, die auch gewöhnliche Wörter oder Namen sind („Star Imbiss“, „Max …“): Sie zählen nur, wenn sonst nichts im Namen steht
_MARKE_NUR_GANZ = set("""alex alexianer alliance alpine avec best bene bonjour budget cap capi casino change champion christ classic clever
    closed coach coco colins combi curves cos defender discovery diesel dollar emma eva expert falke fossil friday gabor genesis giant glo
    gulf hammer happ hay hesse hoerl home humana indigo jacks jokers junge kaisers keim kind kolls kult lap legoland leos lew logo loop lyf
    macs mango max mega mer metro mini mobil mobile monta mustang neuhaus new next nobis office oil olymp only orchestra outfit
    persona picture pink porta prestige quickly rainbow ram relay replay roots rubis sas schaefers schaper seat selected sky smart
    sonic sonder sprint stadium star stella storck subaru teo tiger tods tous tribe trademark triumph universa vila wash weekday yours zero
    zoo zenith""".split())
_RE_RECHTSFORM = re.compile(r"\b(?:gmbh|mbh|ag|kg|ohg|ug|se|co|ek|ev|eg|ltd|deutschland|germany)\b")


def marken_schluessel(name: str) -> str:
    """Schreibweise zum Vergleichen: klein, ohne Akzente, Zeichen und Rechtsform."""
    name = unicodedata.normalize("NFKD", name.lower().translate(_UMLAUTE)).encode("ascii", "ignore").decode()
    name = re.sub(r"['’`]", "", name)
    return " ".join(_RE_RECHTSFORM.sub(" ", re.sub(r"[^a-z0-9]+", " ", name)).split())


@lru_cache(maxsize=1)
def _marken() -> dict[str, str]:
    """Bekannte Marken aus dem Name Suggestion Index von OpenStreetMap (scripts/marken_aktualisieren.py)."""
    daten = json.loads(Path(__file__).with_name("marken.json").read_text(encoding="utf-8"))
    return {name: kategorie for kategorie, namen in daten.items() for name in namen}


@lru_cache(maxsize=20_000)
def _markenkategorie(name: str, bezahlt: bool) -> str | None:
    """Kategorie der Marke, mit der der Name beginnt. Marken aus einem Wort heißen oft wie Menschen („Müller“): Steht
    noch mehr im Namen, zählen sie nur bei Karte oder Lastschrift (bezahlt)."""
    worte = [w for w in marken_schluessel(name).split() if not w.isdigit()]  # Filialnummern
    for n in range(min(len(worte), 6), 0, -1):
        if kategorie := _marken().get(" ".join(worte[:n])):
            return kategorie if n > 1 or len(worte) == 1 or bezahlt and worte[0] not in _MARKE_NUR_GANZ else None
    return None


def regelkategorie(name: str, purpose: str = "", typ: str = "ausgabe", buchungstext: str = "",
                   rules: dict[str, list[str]] | None = None) -> str | None:
    """Kategorie nach Nutzer- und eingebauten Regeln – None, wenn keine Regel passt."""
    haystack = f"{name} {purpose} {buchungstext}".lower()
    if rules is None:
        for stichwort, kategorie, regeltyp in zuordnung().regeln:  # längstes Stichwort zuerst
            if regeltyp == typ and stichwort in haystack:
                return kategorie
    eingebaut = rules is None
    rules = rules or (EINNAHMEN_REGELN if typ == "einnahme" else AUSGABEN_REGELN)
    for kategorie, keywords in rules.items():
        if any(_trifft(k, haystack) for k in keywords):
            return kategorie
    if eingebaut and typ == "ausgabe" and buchungstext:
        art = buchungstext.lower()
        for kategorie, keywords in HAENDLERART_REGELN.items():
            if any(k in art for k in keywords):
                return kategorie
    return None


def bekannte_marke(name: str, purpose: str, typ: str, buchungstext: str) -> str | None:
    """Kategorie aus dem Markenverzeichnis. Es zählt zuletzt, damit eigene Korrekturen Vorrang haben."""
    if typ != "ausgabe":
        return None
    return _markenkategorie(_paypal_haendler(name, purpose) or name, bool(_RE_BEZAHLT.search(buchungstext or "")))


def categorize(name: str, purpose: str = "", typ: str = "ausgabe",
               rules: dict[str, list[str]] | None = None, buchungstext: str = "", gelernt: bool = True) -> str:
    """gelernt=False lässt weg, was die Kasse aus Korrekturen gelernt hat."""
    return (regelkategorie(name, purpose, typ, buchungstext, rules)
            or (zuordnung().ki.get((typ, haendler_schluessel(name, purpose))) if rules is None else None)
            or (gelernte_kategorie(name, purpose, typ) if rules is None and gelernt else None)
            or (bekannte_marke(name, purpose, typ, buchungstext) if rules is None else None)
            or FALLBACK[typ])


def _group_key(t: Transaction) -> tuple[str, str] | None:
    """(Methode, Schlüssel) oder None, wenn keine Gruppierung möglich ist."""
    sign = "+" if t.betrag > 0 else "-"
    if (t.buchungstext or "").upper() in SPARPLAN_TEXTE and t.gegenpartei:
        return "sparplan", f"{sign}|{normalize(t.gegenpartei)}"
    # PayPal zuerst: alle PayPal-Lastschriften laufen über dasselbe Mandat, der Händler steht im Verwendungszweck
    merchant = paypal_merchant(t)
    if merchant:
        return "paypal", f"{sign}|{normalize(merchant)}"
    if t.glaeubiger_id:
        return "sepa", f"{sign}|{t.glaeubiger_id}|{t.mandatsreferenz}"
    iban = t.iban_gegenpartei if t.iban_gegenpartei.strip().lower() not in KEINE_IBAN else ""
    key = iban or normalize(t.gegenpartei)
    return ("gegenpartei", f"{sign}|{key}") if key else None


def _cluster_by_amount(txs: list[Transaction], toleranz: Decimal = AMOUNT_TOLERANCE) -> list[list[Transaction]]:
    """Betrag ±10 % relativ zum jeweils letzten Betrag des Clusters (verträgt schleichende Erhöhungen)."""
    clusters: list[list[Transaction]] = []
    for t in sorted(txs, key=lambda x: x.buchungsdatum):
        for c in clusters:
            ref = abs(c[-1].betrag)
            if abs(abs(t.betrag) - ref) <= ref * toleranz:
                c.append(t)
                break
        else:
            clusters.append([t])
    return clusters


def _dichte(txs: list[Transaction]) -> float:
    """Buchungen pro Monat über die aktive Zeitspanne der Gruppe."""
    daten = [t.buchungsdatum for t in txs]
    monate = max((max(daten) - min(daten)).days / 30.44, 1.0)
    return len(txs) / monate


def _schwankung(txs: list[Transaction]) -> Decimal:
    betraege = sorted(abs(t.betrag) for t in txs)
    mitte = betraege[len(betraege) // 2]
    return (betraege[-1] - betraege[0]) / mitte if mitte else Decimal(1)


def _tage_aehnlich(dates: list[date], anteil: float = 0.75) -> bool:
    """Monatliche Zahlungen kommen an ähnlichen Tagen – zufällige Einkäufe nicht.
    Kreisförmig gerechnet, damit 30., 31., 1. und 2. als nah beieinander gelten."""
    winkel = [2 * math.pi * (d.day - 1) / 31 for d in dates]
    mittel = math.atan2(sum(map(math.sin, winkel)), sum(map(math.cos, winkel))) * 31 / (2 * math.pi)
    nah = sum(1 for d in dates if abs((d.day - 1 - mittel + 15.5) % 31 - 15.5) <= TAG_TOLERANZ)
    return nah / len(dates) >= anteil


def _tage_passen(dates: list[date], turnus: str, gleicher_betrag: bool = False) -> bool:
    """Liegen monatliche Zahlungen an ähnlichen Tagen? Bei gleichbleibendem Betrag darf der Buchungstag einmal
    wechseln (Umstellung vom 5. auf den 20.), oder die Zahlung kommt stur alle 30 Tage und wandert dadurch."""
    if turnus not in ("monatlich", "zweimonatlich") or _tage_aehnlich(dates):
        return True
    if not gleicher_betrag or len(dates) < 4:
        return False
    if turnus == "monatlich" and all(29 <= (b - a).days <= 31 for a, b in zip(dates, dates[1:])):
        return True
    return any(_tage_aehnlich(dates[:i], 1) and _tage_aehnlich(dates[i:], 1) for i in range(3, len(dates)))


def detect_turnus(dates: list[date]) -> str | None:
    if len(dates) < 2:
        return None
    gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
    med = median(gaps)
    for name, (_, soll, tol, min_n) in TURNI.items():
        if abs(med - soll) > tol:
            continue
        # ein doppelter Abstand heißt: eine Zahlung ausgefallen (pausiert, Guthaben reichte) – kein Bruch
        ok = sum(1 for g in gaps if abs(g - soll) <= tol or abs(g - 2 * soll) <= 2 * tol)
        passt = len(dates) >= min_n and ok / len(gaps) >= 0.75
        if name == "vierwoechentlich":
            # Vier Wochen und ein Monat liegen dicht beieinander. Vier Wochen sind es nur, wenn der übliche
            # Abstand wirklich 28 Tage ist und der Tag durch den Monat wandert – sonst weiter mit „monatlich“.
            if passt and abs(med - soll) <= 1 and not _tage_passen(dates, "monatlich"):
                return name
            continue
        return name if passt else None
    return None


# Rhythmen, die man an wenigen Abständen sicher unterscheiden kann – „alle 4 Wochen“ und „2× im Monat“ liegen zu dicht
# an „alle 2 Wochen“ bzw. „monatlich“
RHYTHMUS_EINDEUTIG = ("woechentlich", "zweiwoechentlich", "monatlich", "zweimonatlich", "quartalsweise", "halbjaehrlich", "jaehrlich")


def juengster_rhythmus(dates: list[date], anzahl: int = 4) -> str | None:
    """Rhythmus der jüngsten Zahlungen: Alle Abstände zwischen den letzten `anzahl` Terminen passen zum selben
    Turnus. Der Median über die ganze Reihe hinkt nach einer Umstellung wochenlang hinterher – das hier nicht."""
    tage = sorted(set(dates))[-anzahl:]
    if len(tage) < anzahl:
        return None
    abstaende = [(b - a).days for a, b in zip(tage, tage[1:])]
    for name in RHYTHMUS_EINDEUTIG:
        _, soll, tol, _ = TURNI[name]
        if all(abs(g - soll) <= tol for g in abstaende):
            return name
    return None


def aehnlichkeit(a: str, b: str) -> float:
    """0–1, wie ähnlich sich zwei Namen sind – unempfindlich für Bindestriche, Leerzeichen, Zahlen und Rechtsform
    („Fitness-First GmbH“ ≈ „Fitness First“)."""
    a, b = normalize(a), normalize(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ta, tb = set(a.split()), set(b.split())
    wortmenge = len(ta & tb) / len(ta | tb)
    ka, kb = a.replace(" ", ""), b.replace(" ", "")
    return max(wortmenge, SequenceMatcher(None, ka, kb).ratio())


def _neues_gehalt(txs: list[Transaction], dates: list[date]) -> str | None:
    """Ausgewiesenes Gehalt (Buchungstext oder Verwendungszweck) gilt schon nach zwei Monaten als monatlich –
    sonst fehlt nach einem Jobwechsel lange die Gehaltsanzeige."""
    if len(dates) != 2 or not 25 <= (dates[1] - dates[0]).days <= 35 or any(t.betrag <= 0 for t in txs):
        return None
    ist_gehalt = all(regelkategorie("", t.verwendungszweck, "einnahme", t.buchungstext,
                                    rules={"g": EINNAHMEN_REGELN["Lohn / Gehalt"]}) for t in txs)
    return "monatlich" if ist_gehalt else None


def _neues_abo(txs: list[Transaction], dates: list[date], methode: str) -> str | None:
    """Zwei gleiche Beträge im Monatsabstand reichen, wenn alles andere für einen Vertrag spricht: dasselbe
    SEPA-Mandat oder ein bekannter Abo-Anbieter. Sonst dauert es drei Monate, bis ein neues Abo auffällt."""
    if len(txs) != 2 or len(dates) != 2 or not 27 <= (dates[1] - dates[0]).days <= 34 or txs[0].betrag >= 0 \
            or _schwankung(txs) > GLEICH_TOLERANZ or not _tage_aehnlich(dates, 1):
        return None
    t = txs[-1]
    if "paypal" in t.gegenpartei.lower() and methode != "paypal":
        return None  # ein PayPal-Mandat gilt für alle Einkäufe
    kategorie = t.kategorie or categorize(paypal_merchant(t) or t.gegenpartei, t.verwendungszweck,
                                          buchungstext=t.buchungstext)
    mandat = methode == "sepa" and bool(t.mandatsreferenz) and kategorie not in ALLTAG
    return "monatlich" if mandat or kategorie in ABO_KATEGORIEN else None


def _regelmaessig_ausgewiesen(txs: list[Transaction]) -> bool:
    """Die Bank weist die jüngste und mindestens die Hälfte der Zahlungen als Lastschrift oder Dauerauftrag aus –
    auch wenn die ersten noch von Hand überwiesen wurden."""
    ausgewiesen = [bool(_RE_DAUER.search(t.buchungstext or "")) for t in sorted(txs, key=lambda t: t.buchungsdatum)]
    return ausgewiesen[-1] and sum(ausgewiesen) * 2 >= len(ausgewiesen)


def _ein_vertrag(c: Contract | None) -> Contract | None:
    """Wechselnde Beträge sind nur dann EIN Vertrag, wenn je Zeitraum eine Zahlung kommt (Beitrag wurde erhöht).
    Zwei Zahlungen im selben Zeitraum sind zwei Verträge beim selben Anbieter (zwei Abos, Beitrag plus Spende)."""
    if c is None:
        return None
    tage = sorted({t.buchungsdatum for t in c.transaktionen})
    eng = sum(1 for a, b in zip(tage, tage[1:]) if (b - a).days < TURNI[c.turnus][1] / 2)
    return c if len(tage) == len(c.transaktionen) and eng == 0 else None


def _dauerbuchung(txs: list[Transaction], methode: str) -> bool:
    """Lastschrift mit Mandat, Dauerauftrag oder Gehalt – die Bank weist die Zahlung selbst als regelmäßig aus."""
    return methode == "sepa" or all(_RE_DAUER.search(t.buchungstext or "") for t in txs)


def _seltener_vertrag_glaubwuerdig(txs: list[Transaction], methode: str, kategorie: str) -> bool:
    """Halbjährlich/jährlich reichen zwei Zahlungen – aber nur, wenn sie wirklich nach Vertrag aussehen.
    Zwei ähnliche Kartenkäufe im Abstand von sechs Monaten (Fernbus, Flug, Laden) sind sonst Zufall."""
    if len({t.buchungsdatum for t in txs}) >= 3 or _dauerbuchung(txs, methode):
        return True
    # Jahresbeiträge steigen gern: bei bekannten Abo-Anbietern darf der zweite Betrag abweichen
    grenze = WECHSEL_MAX if kategorie in ABO_KATEGORIEN else GLEICH_TOLERANZ
    return kategorie not in ALLTAG and _schwankung(txs) <= grenze


def _sicherheit(txs: list[Transaction], methode: str, turnus: str, kategorie: str, vorkommen: int) -> int:
    """Wie sicher ist das ein Vertrag? 0–100, damit die sichersten Vorschläge oben stehen."""
    punkte = 40
    if _dauerbuchung(txs, methode):
        punkte += 20
    lang, mittel = (6, 4) if turnus == "monatlich" else (4, 3)
    punkte += 15 if vorkommen >= lang else 8 if vorkommen >= mittel else -15 if vorkommen <= 2 else 0
    schwankung = _schwankung(txs)
    punkte += 15 if schwankung <= GLEICH_TOLERANZ else 5 if schwankung <= AMOUNT_TOLERANCE else 0
    if kategorie in ALLTAG:
        punkte -= 25
    elif kategorie not in FALLBACK.values():
        punkte += 10  # bekannter Vertragsanbieter (Streaming, Versicherung, Miete …)
    return max(5, min(99, punkte))


def _betragsaenderung(betraege: list[Decimal]) -> tuple[bool, bool]:
    """(gestiegen, gesunken): Die letzte Zahlung weicht um mehr als 2 % von der vorherigen ab – und davor war der
    Betrag stabil. Bei Verträgen, die ohnehin jeden Monat schwanken (Handyrechnung, Zinsen), wäre das nur Rauschen."""
    if len(betraege) < 2 or betraege[-1] * betraege[-2] <= 0:
        return False, False
    letzter, vorher = abs(betraege[-1]), abs(betraege[-2])
    if len(betraege) >= 3 and abs(vorher - abs(betraege[-3])) > abs(betraege[-3]) * PRICE_CHANGE_THRESHOLD:
        return False, False
    return letzter > vorher * (1 + PRICE_CHANGE_THRESHOLD), letzter < vorher * (1 - PRICE_CHANGE_THRESHOLD)


def _ist_gehalt(txs: list[Transaction]) -> bool:
    """Eingänge eines Absenders, von denen die Bank oder der Verwendungszweck mindestens drei als
    Lohn/Gehalt/Rente ausweist. Daneben dürfen vom selben Absender viele andere Zahlungen kommen (Spesen)."""
    if len(txs) < 3 or any(t.betrag <= 0 for t in txs):
        return False
    gehalt = sum(1 for t in txs if t.kategorie == "Lohn / Gehalt" or t.kategorie != BEITRAG and regelkategorie(
        "", t.verwendungszweck, "einnahme", t.buchungstext, rules={"g": EINNAHMEN_REGELN["Lohn / Gehalt"]}))
    return gehalt >= 3 and gehalt / len(txs) >= 0.3


def _hauptzahlungen(txs: list[Transaction]) -> list[Transaction]:
    """Je Kalendermonat die größte Zahlung – ohne Monate, in denen nur Kleinbeträge (Spesen) kamen."""
    je_monat: dict[tuple[int, int], Transaction] = {}
    for t in txs:
        monat = (t.buchungsdatum.year, t.buchungsdatum.month)
        if monat not in je_monat or t.betrag > je_monat[monat].betrag:
            je_monat[monat] = t
    mitte = median(t.betrag for t in je_monat.values())
    return sorted((t for t in je_monat.values() if t.betrag >= mitte * Decimal("0.4")), key=lambda t: t.buchungsdatum)


def compute_status(turnus: str, last: date, today: date) -> tuple[date, str, int]:
    """(nächste Fälligkeit, Status, Tage überfällig)."""
    months, _, tol, _ = TURNI[turnus]
    due = naechster_termin(last, turnus)
    if today <= due + timedelta(days=tol):
        return due, "aktiv", 0
    if turnus in WOCHEN_TAGE:  # nach gut einem Monat ohne Zahlung gilt der Vertrag als beendet
        return due, "inaktiv" if today > due + timedelta(days=35) else "ueberfaellig", (today - due).days
    # lange genug ausgeblieben (mind. 2 Monate bzw. ein ganzer Zyklus) -> inaktiv, vorher „überfällig“
    status = "inaktiv" if today > add_months(due, max(months, 2)) else "ueberfaellig"
    return due, status, (today - due).days


def _build(txs: list[Transaction], methode: str, schluessel: str, today: date) -> Contract | None:
    txs = sorted(txs, key=lambda t: t.buchungsdatum)
    # Mehrere Buchungen am selben Tag zählen als eine Zahlung.
    dates = sorted({t.buchungsdatum for t in txs})
    turnus = detect_turnus(dates) or _neues_gehalt(txs, dates) or _neues_abo(txs, dates, methode)
    if not turnus or not _tage_passen(dates, turnus, _schwankung(txs) <= GLEICH_TOLERANZ):
        return None
    last = txs[-1]
    names = Counter(
        (paypal_merchant(t) or t.gegenpartei).strip() for t in txs if (paypal_merchant(t) or t.gegenpartei)
    )
    name = names.most_common(1)[0][0] if names else (last.glaeubiger_id or "Unbekannt")
    due, status, ueberfaellig = compute_status(turnus, last.buchungsdatum, today)
    typ = "einnahme" if last.betrag > 0 else "ausgabe"
    kategorie = last.kategorie or categorize(name, last.verwendungszweck, typ, buchungstext=last.buchungstext)
    if turnus in ("halbjaehrlich", "jaehrlich") and not _seltener_vertrag_glaubwuerdig(txs, methode, kategorie):
        return None
    if turnus == "quartalsweise" and len(dates) < 3 and not (
            kategorie not in ALLTAG and _schwankung(txs) <= GLEICH_TOLERANZ
            and (_regelmaessig_ausgewiesen(txs) or kategorie not in FALLBACK.values())):
        return None  # zwei Zahlungen im Quartalsabstand: nur bei gleichem Betrag und Dauerauftrag/Lastschrift
        # oder bekanntem Anbieter – zwei ähnliche Einkäufe im Abstand von drei Monaten sind Zufall
    # Wöchentlich oder alle zwei Wochen geht man auch einkaufen – ein Vertrag kostet dabei jedes Mal dasselbe
    # (auch alle zwei Monate: der Abstand allein sagt bei Einkäufen wenig)
    if (turnus in WOCHEN_TAGE or turnus == "zweimonatlich") and not (_dauerbuchung(txs, methode) or _schwankung(txs) <= GLEICH_TOLERANZ):
        return None
    prev = txs[-2].betrag if len(txs) > 1 else None
    gestiegen, gesunken = _betragsaenderung([x.betrag for x in txs])
    return Contract(
        name=name,
        kategorie=kategorie,
        turnus=turnus,
        erwarteter_betrag=last.betrag,
        naechste_faelligkeit=due,
        typ=typ,
        status=status,
        methode=methode,
        schluessel=schluessel,
        tage_ueberfaellig=ueberfaellig,
        vorkommen=len(dates),
        sicherheit=_sicherheit(txs, methode, turnus, kategorie, len(dates)),
        betrag_gestiegen=gestiegen,
        vorheriger_betrag=prev if gestiegen or gesunken else None,  # gesetzt, aber nicht gestiegen = gesunken
        transaktionen=txs,
    )


def _feste_monatstage(tage: list[int]) -> int:
    """In wie viele Gruppen fallen die Tage im Monat? Zweimal monatlich ergibt zwei, echter 14-Tage-Takt wandert."""
    sortiert = sorted(set(tage))
    gruppen = [[sortiert[0]]]
    for tag in sortiert[1:]:
        if tag - gruppen[-1][-1] > 4:
            gruppen.append([tag])
        else:
            gruppen[-1].append(tag)
    # Ein fester Tag verschiebt sich höchstens ums Wochenende – eine breite Gruppe heißt: die Tage wandern
    if any(g[-1] - g[0] > 5 for g in gruppen):
        return 99
    return len(gruppen)


def _build_sparplan(txs: list[Transaction], schluessel: str, today: date) -> Contract | None:
    """Sparplan je Wertpapier, im Rhythmus der letzten Ausführungen (wöchentlich, alle zwei Wochen, monatlich …)."""
    txs = sorted(txs, key=lambda t: t.buchungsdatum)
    dates = sorted({t.buchungsdatum for t in txs})
    if len(dates) < 2:
        return None
    abstand = median([(b - a).days for a, b in zip(dates, dates[1:])][-6:])  # der Rhythmus kann gewechselt haben
    if abstand > 35:  # vierteljährlich oder seltener: normale Erkennung
        c = _build(txs, "sparplan", schluessel, today)
        if c:
            c.sicherheit = max(c.sicherheit, 90)
        return c
    turnus = "woechentlich" if abstand <= 9 else "zweiwoechentlich" if abstand <= 20 else "monatlich"
    # Nach einer Umstellung zählen die letzten drei Ausführungen (zwei Abstände), nicht der Median über Monate
    jung = juengster_rhythmus(dates, 3)
    if jung in ("woechentlich", "zweiwoechentlich", "monatlich"):
        turnus = jung
    if turnus == "zweiwoechentlich" and _feste_monatstage([d.day for d in dates[-8:]]) <= 2:
        turnus = "halbmonatlich"  # 24 statt 26 Ausführungen im Jahr
    last, prev = txs[-1], txs[-2].betrag
    gestiegen, gesunken = _betragsaenderung([x.betrag for x in txs])  # Rate erhöht oder gesenkt
    due, status, ueberfaellig = compute_status(turnus, last.buchungsdatum, today)
    return Contract(
        name=last.gegenpartei.strip(), kategorie="Sparen", turnus=turnus, erwarteter_betrag=last.betrag,
        naechste_faelligkeit=due, typ="ausgabe", status=status, methode="sparplan", schluessel=schluessel,
        tage_ueberfaellig=ueberfaellig, vorkommen=len(dates), sicherheit=95 if len(dates) >= 3 else 85,
        betrag_gestiegen=gestiegen, vorheriger_betrag=prev if gestiegen or gesunken else None, transaktionen=txs)


def muster(t: Transaction) -> str | None:
    """Woran weitere Zahlungen desselben Vertrags zu erkennen sind (Mandat, PayPal-Händler, Empfänger …)."""
    key = _group_key(t)
    return f"{key[0]}|{key[1]}" if key else None


def muster_aus_name(name: str, einnahme: bool) -> str | None:
    """Für von Hand angelegte Verträge: Zahlungen an bzw. von jemandem mit diesem Namen."""
    n = normalize(name)
    return f"gegenpartei|{'+' if einnahme else '-'}|{n}" if n else None


def _mandat_aufteilen(txs: list[Transaction], schluessel: str, today: date) -> list[Contract]:
    """Zwei Verträge über ein Mandat (Festnetz und Mobilfunk, zwei Policen): mehrere feste Beträge laufen
    nebeneinander her, jeder in seinem eigenen Rhythmus. Leere Liste, wenn das Mandat ein Vertrag ist."""
    teile = [p for p in _cluster_by_amount(txs, GLEICH_TOLERANZ) if len(p) >= 3]
    vertraege = [c for p in teile if (c := _ein_vertrag(_build(p, "sepa", f"{schluessel}|{abs(p[0].betrag)}", today)))]
    if len(vertraege) < 2 or sum(len(c.transaktionen) for c in vertraege) < len(txs) * 0.8:
        return []
    beginn = max(c.transaktionen[0].buchungsdatum for c in vertraege)
    ende = min(c.transaktionen[-1].buchungsdatum for c in vertraege)
    if beginn >= ende:  # nacheinander statt nebeneinander: ein Vertrag mit neuem Betrag
        return []
    for c in vertraege:
        c.abgespalten = True
    return vertraege


def _kernname(t: Transaction) -> str:
    """Name ohne Kennungen, die sich bei jeder Kartenzahlung ändern („SPOTIFY P2F3A1“ → „spotify“)."""
    name = paypal_merchant(t) or t.gegenpartei
    return normalize(" ".join(w for w in name.split() if not (len(w) >= 5 and re.search(r"\d", w))))


def _gleiche_gegenpartei(a: Transaction, b: Transaction) -> bool:
    """Dieselbe Firma trotz neuem Mandat, neuer IBAN oder anderer Schreibweise?"""
    ka, kb = _kernname(a), _kernname(b)
    if len(ka) >= 3 and ka == kb:
        return True
    if paypal_merchant(a) or paypal_merchant(b) or "paypal" in f"{ka} {kb}":
        return False  # Mandat und IBAN gehören hier PayPal, nicht dem Händler
    if a.glaeubiger_id and a.glaeubiger_id == b.glaeubiger_id:
        return True
    iban = a.iban_gegenpartei.strip().lower()
    if iban not in KEINE_IBAN and iban == b.iban_gegenpartei.strip().lower():
        return True
    marke = domain_fuer(a.gegenpartei)
    return bool(marke) and marke not in SAMMELMARKEN and marke == domain_fuer(b.gegenpartei)


def _abweichung(alt: Decimal, neu: Decimal) -> Decimal:
    """Wie weit liegen zwei Beträge auseinander, gemessen am kleineren (1 = doppelt so viel)."""
    klein, gross = sorted((abs(alt), abs(neu)))
    return (gross - klein) / klein if klein else Decimal(99)


def _fortsetzbar(c: Contract) -> bool:
    """Gehalt, Zinsen und Sparpläne haben ihre eigene Erkennung."""
    return c.methode != "sparplan" and c.kategorie not in SCHWANKENDE_ERTRAEGE and c.kategorie != "Lohn / Gehalt"


def _verlaengert(alt: Contract, txs: list[Transaction], schluessel: str, today: date) -> Contract:
    """Derselbe Vertrag mit weiteren Zahlungen."""
    alle = sorted(alt.transaktionen + txs, key=lambda t: t.buchungsdatum)
    letzte, vorher = alle[-1], alle[-2]
    due, status, ueberfaellig = compute_status(alt.turnus, letzte.buchungsdatum, today)
    betraege = [t.betrag for t in alle]
    gestiegen, gesunken = _betragsaenderung(betraege)
    erwartet, vorheriger = letzte.betrag, vorher.betrag if gestiegen or gesunken else None
    if _abweichung(vorher.betrag, letzte.betrag) > WECHSEL_MAX:
        # Eine einzelne, deutlich andere Zahlung kann einmalig sein – der neue Betrag gilt erst ab der zweiten
        erwartet, gestiegen, vorheriger = vorher.betrag, False, None
    elif len(alle) >= 3 and _abweichung(vorher.betrag, letzte.betrag) <= GLEICH_TOLERANZ \
            and _abweichung(alle[-3].betrag, vorher.betrag) > WECHSEL_MAX:
        gestiegen, vorheriger = abs(letzte.betrag) > abs(alle[-3].betrag), alle[-3].betrag
    dates = {t.buchungsdatum for t in alle}
    return replace(alt, transaktionen=alle, schluessel=schluessel, erwarteter_betrag=erwartet, naechste_faelligkeit=due,
                   status=status, tage_ueberfaellig=ueberfaellig, vorkommen=len(dates), betrag_gestiegen=gestiegen,
                   vorheriger_betrag=vorheriger,
                   sicherheit=max(alt.sicherheit, _sicherheit(alle, alt.methode, alt.turnus, alt.kategorie, len(dates))))


def _setzt_fort(a: Contract, b: Contract) -> bool:
    """Beginnt b dort, wo a aufhört – gleiche Firma, gleicher Rhythmus, ähnlicher Betrag?"""
    if a is b or a.typ != b.typ or a.turnus != b.turnus or not (_fortsetzbar(a) and _fortsetzbar(b)):
        return False
    _, soll, tol, _ = TURNI[a.turnus]
    luecke = (b.transaktionen[0].buchungsdatum - a.transaktionen[-1].buchungsdatum).days
    if not (soll / 2 <= luecke <= 2 * (soll + tol) if soll <= 31 else abs(luecke - soll) <= 2 * tol):
        return False
    letzte, erste = a.transaktionen[-1], b.transaktionen[0]
    grenze = TARIF_MAX if _group_key(letzte) == _group_key(erste) else WECHSEL_MAX
    return _abweichung(letzte.betrag, erste.betrag) <= grenze and _gleiche_gegenpartei(letzte, erste)


def _entschieden(schluessel: str, menge: Set[str]) -> bool:
    """Hat der Nutzer über diesen Vertrag schon entschieden? Die Kennung einer Gruppe bekommt den Betrag angehängt,
    sobald ein zweiter Betrag auftaucht („…|DE02“ → „…|DE02|38.5“) – das ist weiterhin derselbe Vertrag."""
    return any(schluessel == k or schluessel.startswith(k + "|") or k.startswith(schluessel + "|") for k in menge)


def _verbinden(vertraege: list[Contract], today: date, bestaetigt: Set[str], entfernt: Set[str]) -> list[Contract]:
    """Verträge zusammenfügen, die nur wegen eines neuen Mandats, Namens oder Preises in zwei Teile zerfallen.
    Bestätigte Verträge gehen dabei nie verloren: Zwei bestätigte bleiben zwei, und ob ein neues Mandat zu einem
    bestätigten Vertrag gehört, fragt BankPocket weiterhin nach („Ist das derselbe Vertrag?“)."""
    offen = list(vertraege)
    while True:
        paare = []
        for a in offen:
            for b in offen:
                if not _setzt_fort(a, b) or _entschieden(a.schluessel, entfernt) or _entschieden(b.schluessel, entfernt):
                    continue
                gleiche_gruppe = _group_key(a.transaktionen[-1]) == _group_key(b.transaktionen[0])
                if _entschieden(a.schluessel, bestaetigt) and (not gleiche_gruppe or _entschieden(b.schluessel, bestaetigt)):
                    continue
                paare.append((_abweichung(a.transaktionen[-1].betrag, b.transaktionen[0].betrag),
                              b.transaktionen[0].buchungsdatum, a.schluessel, b.schluessel, gleiche_gruppe, a, b))
        if not paare:
            return offen
        *_, gleiche_gruppe, a, b = min(paare, key=lambda p: p[:4])
        # In derselben Gruppe bleibt die ältere Kennung, sonst gilt die aktuelle (dort kommen neue Zahlungen an)
        schluessel = a.schluessel if gleiche_gruppe and not _entschieden(b.schluessel, bestaetigt) else b.schluessel
        neu = _verlaengert(a, b.transaktionen, schluessel, today)
        neu.name, neu.methode = b.name, b.methode
        offen = [c for c in offen if c is not a and c is not b] + [neu]


def _nachzuegler(vertraege: list[Contract], frei: list[Transaction], today: date,
                 bestaetigt: Set[str], entfernt: Set[str]) -> list[Contract]:
    """Einzelne Zahlungen nach einem Wechsel (neues Mandat, neuer Preis) reichen allein nicht für einen Vertrag.
    Kommen sie genau zum erwarteten Termin, führen sie den bisherigen fort. Bei bestätigten Verträgen übernimmt das
    der Abgleich (service._zahlungen_nachfuehren)."""
    frei = sorted(frei, key=lambda t: t.buchungsdatum)
    fertig = []
    for c in sorted(vertraege, key=lambda c: c.transaktionen[-1].buchungsdatum):
        while _fortsetzbar(c) and c.kategorie not in ALLTAG and not _entschieden(c.schluessel, bestaetigt | entfernt):
            letzte = c.transaktionen[-1]
            tol = timedelta(days=TURNI[c.turnus][2])
            faellig = naechster_termin(letzte.buchungsdatum, c.turnus)
            im_fenster = [t for t in frei if abs(t.buchungsdatum - faellig) <= tol and t.betrag * letzte.betrag > 0
                          and _gleiche_gegenpartei(letzte, t)]
            passend = [t for t in im_fenster if _abweichung(c.erwarteter_betrag, t.betrag) <= (
                TARIF_MAX if len(im_fenster) == 1 and _group_key(t) == _group_key(letzte) else WECHSEL_MAX)]
            if not passend:
                break
            t = min(passend, key=lambda t: (_abweichung(c.erwarteter_betrag, t.betrag), abs(t.buchungsdatum - faellig)))
            frei = [x for x in frei if x is not t]
            c = _verlaengert(c, [t], c.schluessel, today)
        fertig.append(c)
    return fertig


def _lose_gruppen(frei: list[Transaction], today: date) -> list[Contract]:
    """Zweiter Durchgang über alles, was noch zu keinem Vertrag gehört: Manche Anbieter vergeben je Abbuchung ein neues
    Mandat oder hängen dem Namen jedes Mal eine andere Kennung an. Strenger als der erste Durchgang, weil hier Zahlungen
    zusammenkommen, die die Bank nicht als zusammengehörig ausweist."""
    gruppen: dict[str, list[Transaction]] = defaultdict(list)
    for t in frei:
        vorzeichen, kern = "+" if t.betrag > 0 else "-", _kernname(t)
        if t.glaeubiger_id and "paypal" not in t.gegenpartei.lower():
            gruppen[f"{vorzeichen}|{t.glaeubiger_id}"].append(t)
        elif len(kern) >= 3 and "paypal" not in kern:
            gruppen[f"{vorzeichen}|{kern}"].append(t)
    vertraege = []
    for key, txs in gruppen.items():
        if len({_group_key(t) for t in txs}) < 2 or _dichte(txs) > DICHTE_MAX:
            continue
        for teil in _cluster_by_amount(txs):
            c = _build(teil, "gegenpartei", f"lose|{key}|{abs(teil[0].betrag)}", today) if len(teil) >= 3 else None
            if c and c.kategorie not in ALLTAG:
                vertraege.append(c)
    return vertraege


def _zufall_im_alltag(c: Contract) -> bool:
    """Wer jede Woche beim selben Bäcker dasselbe kauft oder einmal im Monat ähnlich viel tankt, hat keinen Vertrag."""
    if c.typ != "ausgabe" or c.kategorie not in ALLTAG or c.methode == "sepa":
        return False
    if _regelmaessig_ausgewiesen(c.transaktionen) or _RE_ABO.search(
            f"{c.name} {c.transaktionen[-1].verwendungszweck}"):
        return False
    return c.turnus in WOCHEN_TAGE or _schwankung(c.transaktionen) > AMOUNT_TOLERANCE


def detect_contracts(transactions: list[Transaction], today: date | None = None, bestaetigt: Set[str] = frozenset(),
                     entfernt: Set[str] = frozenset()) -> list[Contract]:
    """Verträge erkennen. `bestaetigt` und `entfernt` sind Kennungen, über die der Nutzer schon entschieden hat."""
    today = today or date.today()

    def uebrig(vertraege: list[Contract]) -> list[Transaction]:
        vergeben = {id(t) for c in vertraege for t in c.transaktionen}
        return [t for t in transactions if t.betrag != 0 and id(t) not in vergeben]

    contracts = _erkenne_gruppen(transactions, today, bestaetigt)
    contracts = _verbinden(contracts, today, bestaetigt, entfernt)
    contracts = _nachzuegler(contracts, uebrig(contracts), today, bestaetigt, entfernt)
    contracts += _lose_gruppen(uebrig(contracts), today)
    contracts = [c for c in contracts if _entschieden(c.schluessel, bestaetigt) or not _zufall_im_alltag(c)]
    # Jede Kennung gibt es genau einmal – sie ist der Schlüssel, unter dem der Nutzer bestätigt oder ablehnt
    gesehen: dict[str, int] = {}
    for c in contracts:
        gesehen[c.schluessel] = gesehen.get(c.schluessel, 0) + 1
        if gesehen[c.schluessel] > 1:
            c.schluessel = f"{c.schluessel}|{abs(c.erwarteter_betrag)}#{gesehen[c.schluessel]}"
    return sorted(contracts, key=lambda c: (c.typ, c.naechste_faelligkeit))


def _erkenne_gruppen(transactions: list[Transaction], today: date, bestaetigt: Set[str]) -> list[Contract]:
    """Erster Durchgang: je Mandat, PayPal-Händler oder Empfänger für sich."""
    groups: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    for t in transactions:
        if t.betrag == 0:
            continue
        key = _group_key(t)
        if key:
            groups[key].append(t)

    contracts: list[Contract] = []
    for (methode, key), txs in groups.items():
        if methode == "sparplan":
            c = _build_sparplan(txs, f"{methode}|{key}", today)
            if c:
                contracts.append(c)
            continue
        # Zinsen und Dividenden: Unter demselben Namen laufen beim Broker auch Verkäufe – die gehören nicht dazu
        ertraege = [t for t in txs if t.betrag > 0 and t.kategorie in SCHWANKENDE_ERTRAEGE]
        if len(ertraege) >= 2 and len(ertraege) * 2 >= len(txs):
            c = _build(ertraege, methode, f"{methode}|{key}", today)
            if c:
                # erwartet wird die Mitte der letzten Zahlungen, nicht zufällig die letzte (Ausreißer zählen nicht)
                c.erwarteter_betrag = Decimal(median(t.betrag for t in c.transaktionen[-6:])).quantize(Decimal("0.01"))
                c.betrag_gestiegen, c.vorheriger_betrag = False, None
                contracts.append(c)
            continue
        if _ist_gehalt(txs):
            # Gehalt schwankt (Zuschläge, Sonderzahlungen) und kommt mit Spesen vom selben Absender: Es zählt die
            # Hauptzahlung jedes Monats, unabhängig von ihrer genauen Höhe.
            haupt = _hauptzahlungen(txs)
            c = _build(haupt, methode, f"{methode}|{key}", today)
            if c:
                c.kategorie = "Lohn / Gehalt"
                c.erwarteter_betrag = Decimal(median(t.betrag for t in haupt[-3:])).quantize(Decimal("0.01"))
                c.betrag_gestiegen, c.vorheriger_betrag = False, None
                contracts.append(c)
                continue
        if methode == "sepa":  # ein Mandat = ein Vertrag; der Betrag darf schwanken (Abschläge)
            if (teile := _mandat_aufteilen(txs, f"{methode}|{key}", today)):
                contracts += teile
                continue
            c = _build(txs, methode, f"{methode}|{key}", today)
            if c:
                contracts.append(c)
            continue
        if _dichte(txs) > DICHTE_MAX:
            # Ein Laden mit vielen Einkäufen – ein Abo dort (Amazon Prime, Lieferdienst-Pass) fällt trotzdem auf:
            # immer derselbe Betrag, einmal im Monat, am selben Tag.
            for part in _cluster_by_amount(txs, GLEICH_TOLERANZ):
                c = _build(part, methode, f"{methode}|{key}|{abs(part[0].betrag)}", today) if len(part) >= 3 else None
                if c and c.turnus in ("woechentlich", "zweiwoechentlich", "monatlich") \
                        and len({t.buchungsdatum for t in part}) == len(part):
                    contracts.append(c)
            continue
        if txs[0].betrag < 0 and _schwankung(txs) > SCHWANKUNG_MAX and _regelmaessig_ausgewiesen(txs):
            # Lastschrift oder Dauerauftrag im festen Rhythmus, aber mit Ausreißern beim Betrag (Nachzahlung,
            # anteiliger erster Beitrag): Es zählt der Rhythmus, erwartet wird die Mitte der letzten Zahlungen.
            c, rest = _ein_vertrag(_build(txs, methode, f"{methode}|{key}", today)), []
            if c is None:
                # … oder nur die großen Zahlungen folgen einem Rhythmus (Jahresbeitrag neben kleinen Nachträgen)
                grenze = max(abs(t.betrag) for t in txs) * Decimal("0.4")
                haupt = [t for t in txs if abs(t.betrag) >= grenze]
                if 2 <= len(haupt) < len(txs):
                    # Kennung über den ältesten Betrag – bleibt stabil und kollidiert nicht mit dem Rest der Gruppe
                    c = _ein_vertrag(_build(haupt, methode, f"{methode}|{key}|{abs(min(haupt, key=lambda t: t.buchungsdatum).betrag)}", today))
                    rest = [t for t in txs if abs(t.betrag) < grenze] if c else []
            if c:
                c.erwarteter_betrag = Decimal(median(t.betrag for t in c.transaktionen[-3:])).quantize(Decimal("0.01"))
                c.betrag_gestiegen, c.vorheriger_betrag = False, None
                contracts.append(c)
                if not rest:
                    continue
                txs = rest  # die kleinen Zahlungen daneben laufen durch die übliche Erkennung
        if _schwankung(txs) <= SCHWANKUNG_MAX:  # ein Vertrag mit leicht variablem Betrag (Zinsen, Handyrechnung)
            c = _build(txs, methode, f"{methode}|{key}", today)
            if c:
                contracts.append(c)
                continue
        for part in _cluster_by_amount(txs):
            # Cluster über den ältesten Betrag identifizieren: bleibt stabil, wenn neue Buchungen dazukommen.
            c = _build(part, methode, f"{methode}|{key}|{abs(part[0].betrag)}", today)
            # Jährliche Muster brauchen nur zwei Zahlungen – bei einem Café mit vielen Besuchen ist das Zufall.
            if c and c.turnus in ("halbjaehrlich", "jaehrlich") and len(part) * 2 < len(txs):
                continue
            # Dasselbe alle zwei oder drei Monate zwischen vielen anderen Käufen (Fahrkarten, Parkhaus) – außer es ist
            # über vier Zahlungen immer genau derselbe Betrag.
            if c and c.turnus in ("zweimonatlich", "quartalsweise") and len(part) * 2 < len(txs) \
                    and not (_dauerbuchung(part, methode) or (len(part) >= 4 and _schwankung(part) <= GLEICH_TOLERANZ)) \
                    and not _entschieden(c.schluessel, bestaetigt):
                continue
            if c:
                contracts.append(c)
    return contracts


def _monthly_sum(contracts: list[Contract], pred) -> Decimal:
    return sum((c.monatlich for c in contracts if c.status != "inaktiv" and pred(c)), Decimal(0))


def average_monthly_expenses(contracts: list[Contract]) -> Decimal:
    return _monthly_sum(contracts, lambda c: c.typ == "ausgabe" and c.kategorie not in NICHT_AUSGABEN)


def average_monthly_savings(contracts: list[Contract]) -> Decimal:
    return _monthly_sum(contracts, lambda c: c.typ == "ausgabe" and c.kategorie in NICHT_AUSGABEN)


def summary_by_turnus(contracts: list[Contract]) -> dict[str, dict[str, dict]]:
    """{typ: {turnus: {"anzahl": n, "summe": Betrag}}} über aktive und überfällige Verträge."""
    out: dict[str, dict[str, dict]] = {"ausgabe": {}, "einnahme": {}}
    for turnus in TURNI:
        for typ in out:
            rows = [c for c in contracts if c.typ == typ and c.turnus == turnus and c.status != "inaktiv"]
            if rows:
                out[typ][turnus] = {"anzahl": len(rows),  # bei geteilten Verträgen zählt der eigene Anteil
                                     "summe": sum((abs(getattr(c, "mein_betrag", c.erwarteter_betrag)) for c in rows),
                                                  Decimal(0))}
    return out
