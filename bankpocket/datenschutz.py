"""Was der Server von sich aus nachschlägt: Logos bei Google oder DuckDuckGo und Kursverläufe fremder Depots bei
Trade Republic. Der hohe Datenschutz aus der Ersteinrichtung schaltet beides aus, in den Einstellungen geht es einzeln.

Beides steht in der ersten Kasse und gilt für alle. Ohne Eintrag ist es an, so wie vor der Wahl bei der Einrichtung.
"""
from __future__ import annotations

from .context import AppContext
from .db import kv_get, kv_set

AUS = {"logos": "logos_aus", "kurse": "kurse_aus"}  # Name der Einstellung → Schlüssel in der Datenbank


def erlaubt(erste: AppContext, was: str) -> bool:
    with erste.session_factory() as s:
        return not kv_get(s, AUS[was])


def setzen(erste: AppContext, **an: bool) -> None:
    with erste.session_factory() as s:
        for was, wert in an.items():
            kv_set(s, AUS[was], "" if wert else "1")
        s.commit()
