def passwort_setzen(app, passwort: str) -> None:
    """Passwort des Betreibers, wie python -m bankpocket.passwort."""
    from bankpocket import personen
    with app.state.zentrale.session_factory() as z:
        personen.passwort_setzen(app.state.zentrale.betreiber(z), passwort)
        z.commit()


def vertraege_bestaetigen(client) -> list[str]:
    """Erkannte Verträge sind zunächst Vorschläge – hier sagt der Nutzer zu allen „ja“."""
    vorschlaege = client.get("/api/contracts").json()["vorschlaege"]
    for v in vorschlaege:
        assert client.post(f"/api/contracts/{v['id']}/bestaetigen").json()["bestaetigt"]
    return [v["name"] for v in vorschlaege]
