"""Baut bankpocket/marken.json neu: bekannte Marken und ihre Kategorie.

    npm pack name-suggestion-index && tar xzf name-suggestion-index-*.tgz
    .venv/bin/python scripts/marken_aktualisieren.py package/dist/json/nsi.json

Quelle ist der Name Suggestion Index von OpenStreetMap (https://github.com/osmlab/name-suggestion-index, BSD-3-Clause).
Übernommen wird, was es in Deutschland oder weltweit gibt. Marken, die in mehrere Kategorien passen, fallen weg.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

ZIEL = Path(__file__).resolve().parent.parent / "bankpocket" / "marken.json"
sys.path.insert(0, str(ZIEL.parent.parent))
from bankpocket.contracts import AUSGABEN_REGELN, marken_schluessel  # noqa: E402

GEBIETE = {"de", "001", "150", "155"}  # Deutschland, Welt, Europa, Westeuropa

KATEGORIEN = {
    "Lebensmittel": "shop/supermarket shop/convenience shop/bakery shop/beverages shop/butcher shop/deli shop/confectionery "
                    "shop/chocolate shop/pastry shop/health_food shop/wine shop/tea shop/coffee shop/frozen_food shop/dairy "
                    "shop/greengrocer shop/seafood shop/alcohol shop/farm shop/food",
    "Restaurants": "amenity/restaurant amenity/fast_food amenity/cafe amenity/ice_cream amenity/bar amenity/pub amenity/food_court",
    "Drogerie": "shop/chemist shop/perfumery shop/cosmetics",
    "Gesundheit": "shop/optician shop/hearing_aids shop/medical_supply shop/nutrition_supplements amenity/pharmacy amenity/clinic "
                  "amenity/doctors amenity/dentist amenity/hospital healthcare/laboratory healthcare/physiotherapist",
    "Friseur & Pflege": "shop/hairdresser shop/beauty shop/massage shop/tattoo",
    "Haushalt & Möbel": "shop/furniture shop/doityourself shop/kitchen shop/houseware shop/interior_decoration shop/bed "
                        "shop/garden_centre shop/hardware shop/paint shop/bathroom_furnishing shop/curtain shop/carpet "
                        "shop/flooring shop/lighting shop/household_linen shop/dry_cleaning shop/laundry shop/tool_hire "
                        "shop/agrarian shop/trade",
    "Shopping": "shop/clothes shop/shoes shop/department_store shop/variety_store shop/electronics shop/computer shop/jewelry "
                "shop/watches shop/bag shop/sports shop/outdoor shop/fashion_accessories shop/leather shop/fabric shop/craft "
                "shop/musical_instrument shop/video_games shop/camera shop/mobile_phone shop/second_hand shop/general",
    "Geschenke": "shop/florist shop/gift shop/party",
    "Kinder": "shop/toys shop/baby_goods",
    "Haustier": "shop/pet shop/pet_grooming amenity/veterinary",
    "Zeitungen & Bücher": "shop/books shop/newsagent",
    "Tanken": "amenity/fuel amenity/charging_station",
    "Auto": "shop/car_repair shop/car_parts shop/tyres shop/car amenity/car_wash amenity/vehicle_inspection amenity/driving_school",
    "Mobilität": "amenity/car_sharing amenity/bicycle_rental amenity/kick-scooter_rental amenity/scooter_rental amenity/taxi "
                 "amenity/parking shop/bicycle",
    "Reisen": "tourism/hotel tourism/hostel tourism/motel tourism/apartment tourism/camp_site tourism/caravan_site "
              "tourism/holiday_park shop/travel_agency amenity/car_rental",
    "Freizeit": "amenity/cinema tourism/theme_park leisure/amusement_arcade leisure/bowling_alley leisure/escape_game "
                "leisure/trampoline_park leisure/indoor_play leisure/water_park shop/ticket shop/lottery",
    "Fitness": "leisure/fitness_centre leisure/sports_centre leisure/dance",
    "Versicherung": "office/insurance",
    "Internet & Telefon": "shop/telecommunication office/telecommunication",
    "Bildung": "amenity/language_school amenity/prep_school office/educational_institution",
}
# Der Index kennt Läden, aber kaum reine Online-Angebote. Diese sind von Hand ergänzt und gehen vor
ERGAENZT = {
    "Drogerie": "flaconi, notino, parfumdreams, purelei",
    "Shopping": "asos, thomann, about you, bonprix, otto, baur, limango, best secret, bestsecret, zalando lounge, breuninger, "
                "mytheresa, farfetch, vinted, backmarket, back market, refurbed, momox, medimops, hessnatur, spreadshirt",
    "Haushalt & Möbel": "wayfair, emma matratzen, manomano, lampenwelt, contorion, otto office",
    "Haustier": "bitiba, tierliebhaber, petsdeli",
    "Kinder": "tonies, windeln de, ernstings family, tausendkind",
    "Lebensmittel": "mymuesli, koro, koro handels, gorillas, gustavo gusto, marley spoon, knuspr",
    "Streaming": "wow entertainment, tidal, tidal music, soundcloud, mubi, crunchyroll, discoveryplus, magenta tv, waipu, waipu tv, zattoo, "
                 "bookbeat, storytel, nextory, plex",
    "Software/KI": "figma, evernote, backblaze, surfshark, zoom video communications, mistral ai, grammarly, deepl, lastpass, todoist, "
                   "doist, slack, miro, setapp, tutanota, posteo, expressvpn, cursor, perplexity, midjourney, squarespace, wix com",
    "Bildung": "skillshare, goethe institut, brilliant org, masterclass, linkedin learning, sofatutor, studysmarter",
    "Zeitungen & Bücher": "die zeit, blinkist, substack, medium com, kindle unlimited, genios, buecher de",
    "Freizeit": "epic games, phantasialand, heide park, europa park, reservix, eventbrite, getyourguide, jochen schweizer, mydays, "
                "riot games, blizzard entertainment, ubisoft, electronic arts, lotto24, tipp24",
    "Fitness": "wellhub, egym wellpass, wellpass, peloton, freeletics, strava, komoot, gymondo",
    "Gesundheit": "doctolib, mister spex, brille24, lensbest, apotal, medikamente per klick, redcare",
    "Versicherung": "techniker, techniker krankenkasse, hdi, zurich insurance, friday versicherung, wefox, clark germany, ottonova, "
                    "feather insurance, nexible",
    "Spenden": "brot fuer die welt, deutsche welthungerhilfe, uno fluechtlingshilfe, plan international, sos kinderdorf, misereor, "
               "aktion mensch, gofundme, campact, viva con agua, peta",
    "Strom": "octopus energy, enpal, rabot charge, rabot energy, e wie einfach, vattenfall europe, swm versorgungs, 1komma5",
    "Internet & Telefon": "tele columbus, ay yildiz, sipgate, easybell, airalo, satellite app, starlink",
    "Mobilität": "voi technology, voi, tier mobility, dott, sixt share, rheinbahn, oebb, oebb personenverkehr, lyft, blablacar, omio, trainline, "
                 "parknow, easypark, paybyphone, mvv, swisspass, sbb cff ffs",
    "Reisen": "center parcs, klm, hapag lloyd, tui cruises, aida cruises, agoda, hrs, hometogo, holidaycheck, vrbo, trip com, "
              "interrail, tripadvisor, opodo, weg de, ab in den urlaub, air france, swiss international, austrian airlines, vueling, emirates",
    "Auto": "mister auto, kfzteile24, autodoc, bosch car service, mr wash, kues, reifendirekt",
    "Kredit & Raten": "klarna ratenkauf, ing ratenkredit, younited",
    "Sparen": "raisin bank, weltsparen, nextmarkets, bison app, bitvavo, growney, quirion, oskar fintech",
}
# Betreiber statt Marken nur, wo der Betreiber kassiert. Ladesäulen etwa betreiben oft Stadtwerke, die Strom abrechnen
BETREIBER = {"amenity/parking", "amenity/car_sharing", "amenity/bicycle_rental", "amenity/clinic", "amenity/hospital"}
# Hier eher Stromrechnung, Bank oder Großmarkt als das, was der Index nennt
NICHT = {"e on", "rwe", "innogy", "raiffeisen", "metro", "ptt", "robert bosch"}
JE_ART = {art: kategorie for kategorie, arten in KATEGORIEN.items() for art in arten.split()}


def main(quelle: str) -> None:
    unbekannt = {*KATEGORIEN, *ERGAENZT} - set(AUSGABEN_REGELN)
    assert not unbekannt, f"Kategorien gibt es nicht: {unbekannt}"
    gefunden: dict[str, set[str]] = defaultdict(set)
    for pfad, inhalt in json.loads(Path(quelle).read_text(encoding="utf-8"))["nsi"].items():
        baum, art = pfad.split("/", 1)
        if art not in JE_ART or not (baum == "brands" or baum == "operators" and art in BETREIBER):
            continue
        for eintrag in inhalt["items"]:
            orte = eintrag.get("locationSet", {})
            if not GEBIETE & {str(o) for o in orte.get("include", [])} or "de" in orte.get("exclude", []):
                continue
            tags = eintrag["tags"]
            for name in {eintrag["displayName"], tags.get("brand"), tags.get("name"), tags.get("operator"), *eintrag.get("matchNames", [])}:
                schluessel = marken_schluessel(name or "")
                if len(schluessel) >= 3 and schluessel not in NICHT:
                    gefunden[schluessel].add(JE_ART[art])
    for kategorie, namen in ERGAENZT.items():
        gefunden.update({marken_schluessel(n): {kategorie} for n in namen.split(",")})
    je_kategorie: dict[str, list[str]] = {k: [] for k in AUSGABEN_REGELN if k in KATEGORIEN or k in ERGAENZT}
    for name, kategorien in sorted(gefunden.items()):
        if len(kategorien) == 1:
            je_kategorie[next(iter(kategorien))].append(name)
    ZIEL.write_text(json.dumps(je_kategorie, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print({k: len(v) for k, v in je_kategorie.items()}, "mehrdeutig:", sum(len(k) > 1 for k in gefunden.values()))


if __name__ == "__main__":
    main(sys.argv[1])
