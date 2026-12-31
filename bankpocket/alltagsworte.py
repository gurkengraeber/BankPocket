"""Alltagswörter für selbst eingetippte Buchungen und Verträge: „Kaffee“, „Schuhe“, „Bahn“ → Kategorie.

Sie gelten nur, wenn jemand von Hand etwas einträgt. Bei Buchungen von der Bank wären so allgemeine Wörter zu
unsicher – dort heißt auch mal ein Mensch „Hund“ oder eine Firma „Sport Müller“.
"""
from __future__ import annotations

import re

_AUSGABE = {
    "Lebensmittel": "lebensmittel, einkauf, einkäufe, einkaufen, wocheneinkauf, supermarkt, markt, wochenmarkt, bäcker, "
                    "brot, brötchen, kuchen, metzger, fleisch, wurst, fisch, käse, milch, eier, obst, gemüse, nudeln, "
                    "getränke, getränkemarkt, mineralwasser, wein, süßigkeiten, schokolade, snacks, kiosk, späti",
    "Restaurants": "essen, essen gehen, mittagessen, mittag, abendessen, frühstück, brunch, kaffee, kaffeetrinken, eis, "
                   "eisdiele, pizza, burger, pommes, kebab, falafel, kneipe, bar, bier, biergarten, cocktail, cocktails, "
                   "drinks, mensa, kantine, lieferdienst, gaststätte, trinkgeld",
    "Drogerie": "drogerie, dm, kosmetik, shampoo, zahnpasta, seife, duschgel, creme, sonnencreme, make-up, schminke, "
                "parfum, parfüm, deo, toilettenpapier, taschentücher, rasierer, hygieneartikel",
    "Gesundheit": "doktor, rezept, tabletten, medizin, krankengymnastik, zuzahlung, untersuchung, vorsorge, behandlung, "
                  "zähne, pille, vitamine, pflaster, blutabnahme, einlagen, psychiater, coaching",
    "Haustier": "hund, hunde, katze, katzen, haustier, katzenstreu, leckerlis, aquarium",
    "Kinder": "kind, kinder, baby, taschengeld, schulsachen, schulranzen, unterhalt, kinderwagen, spielsachen, lego, "
              "tagespflege, ferienlager, schulausflug",
    "Friseur & Pflege": "haare, haare schneiden, haarfarbe, nägel, tattoo, piercing, wimpern, bartpflege",
    "Haushalt & Möbel": "haushalt, putzmittel, waschmittel, waschmaschine, garten, pflanzen, erde, lampe, geschirr, "
                        "kühlschrank, sofa, bett, tisch, stuhl, regal, schrank, teppich, werkzeug, farbe, deko, "
                        "küche, reparatur, renovierung, staubsauger, bettwäsche, handtücher, müllbeutel",
    "Geschenke": "weihnachten, mitbringsel, ostern, valentinstag, gutschein, taufe",
    "Auto": "auto, ölwechsel, inspektion, autoreifen, motoröl, abschleppdienst, pkw, motorrad, roller",
    "Mobilität": "bus, bahn, zug, fahrkarte, fahrkarten, fahrschein, monatskarte, zugticket, bahnticket, busticket, "
                 "s-bahn, u-bahn, straßenbahn, tram, parken, parkplatz, parkschein, parkticket, uber, carsharing, "
                 "e-scooter, scooter, maut, fähre, mitfahrgelegenheit, öpnv, bike",
    "Tanken": "tanken, benzin, diesel, sprit, ladesäule, aufladen, super e10",
    "Reisen": "urlaub, flug, flüge, flugticket, reise, reisen, urlaubsreise, camping, campingplatz, flughafen, "
              "mietwagen, unterkunft, kreuzfahrt, kurtaxe, koffer, visum, wochenendtrip, jugendherberge",
    "Freizeit": "zoo, party, club, disko, spiel, spiele, brettspiel, videospiel, festival, hobby, ausflug, sauna, therme, "
                "eintritt, freibad, hallenbad, freizeitpark, oper, ausstellung, tickets, minigolf, billard, escape room, "
                "lotto, basteln, feiern",
    "Fitness": "sport, yoga, pilates, schwimmen, klettern, bouldern, fußball, tennis, tanzkurs, laufen, training, "
               "fitnessstudio, trainer",
    "Shopping": "shopping, kleidung, klamotten, schuhe, hose, jeans, jacke, mantel, pullover, t-shirt, hemd, kleid, "
                "socken, unterwäsche, tasche, rucksack, schmuck, uhr, handy, handyhülle, laptop, computer, tablet, "
                "kopfhörer, fernseher, kamera, elektronik, ladekabel",
    "Bildung": "kurs, studium, weiterbildung, fortbildung, schule, seminar, workshop, prüfung, "
               "uni, schreibwaren, unterricht",
    "Zeitungen & Bücher": "buch, roman, magazin, comic, hörbuch, e-book",
    "Miete": "wg, wg-zimmer, wohnung, kaution, warmmiete, garage, stellplatz, vermieter, makler",
    "Strom": "strom, gas, heizung, heizkosten, wasser, abwasser, abschlag, energie, stromabschlag, heizöl",
    "Internet & Telefon": "internet, handyvertrag, handyrechnung, telefon, telefonrechnung, mobilfunk, dsl, wlan, sim-karte, "
                          "prepaid, guthaben",
    "Streaming": "streaming, musik, musik abo, film, filme, serie, serien, podcast",
    "Software/KI": "software, app, apps, cloud, domain, webhosting, server, lizenz, vpn, ki",
    "Versicherung": "hausrat, rechtsschutz, krankenzusatz, berufsunfähigkeit, vollkasko, teilkasko",
    "Spenden": "kollekte, crowdfunding, patenschaft",
    "Mitgliedschaft": "mitgliedschaft, mitglied, beitrag, jahresbeitrag, vereinsbeitrag",
    "Gebühren & Steuern": "steuer, steuern, steuerberater, bußgeld, strafzettel, knöllchen, strafe, gez, porto, briefmarken, "
                          "paket, versand, post, notar, anwalt, personalausweis, ausweis, reisepass, amt, mahnung",
    "Kredit & Raten": "kredit, rate, raten, schulden, zinszahlung, abzahlung",
    "Sparen": "sparen, etf, aktien, aktie, fonds, depot, krypto, bitcoin, gold, tagesgeld, festgeld, altersvorsorge, "
              "rücklage, notgroschen",
    "Bargeld": "abhebung, abgehoben, atm, geld abheben",
}
_EINNAHME = {
    "Lohn / Gehalt": "nebenjob, minijob, job, honorar, bonus, weihnachtsgeld, urlaubsgeld, trinkgeld, provision, "
                     "arbeit, auftrag, rechnung, vergütung, prämie",
    "Staatliche Leistungen": "bürgergeld, arbeitslosengeld, stipendium, pflegegeld, mutterschaftsgeld, kurzarbeitergeld, "
                             "unterhaltsvorschuss",
    "Erstattung": "steuererklärung, pfand, auslagen, zurück, gutschrift, cashback",
    "Verkäufe": "verkauf, verkäufe, verkauft, flohmarkt",
}


def _tabelle(gruppen: dict[str, str]) -> dict[str, list[str]]:
    return {k: [w.strip() for w in worte.split(",")] for k, worte in gruppen.items()}


ALLTAGSWORTE = {"ausgabe": _tabelle(_AUSGABE), "einnahme": _tabelle(_EINNAHME)}

NUR_ALLEIN = {"reise", "reisen", "essen", "sport", "markt", "farbe", "tasche", "beitrag", "schule", "abschlag", "rechnung",
              "arbeit", "steuer", "wasser", "strafe", "kinder", "laufen", "server"}  # „Preise“, „Interessen“, „Transport“ …


def alltagskategorie(text: str, typ: str = "ausgabe") -> str | None:
    """Kategorie des längsten Alltagsworts im Text. Es muss ein eigenes Wort sein; ab fünf Buchstaben darf es auch
    ein längeres beenden („Winterjacke“ → jacke)."""
    text = text.lower()
    treffer = [(len(w), k) for k, worte in ALLTAGSWORTE[typ].items() for w in worte
               if w in text and re.search(("" if len(w) >= 5 and w not in NUR_ALLEIN else r"(?<![a-zäöüß])") + re.escape(w) + r"(?![a-zäöüß])", text)]
    return max(treffer, key=lambda t: t[0])[1] if treffer else None
