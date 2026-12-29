def vertraege_bestaetigen(client) -> list[str]:
    """Erkannte Verträge sind zunächst Vorschläge – hier sagt der Nutzer zu allen „ja“."""
    vorschlaege = client.get("/api/contracts").json()["vorschlaege"]
    for v in vorschlaege:
        assert client.post(f"/api/contracts/{v['id']}/bestaetigen").json()["bestaetigt"]
    return [v["name"] for v in vorschlaege]
