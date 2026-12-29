"""Was ins Server-Log darf: Ablauf und Fehlerstelle, aber keine Buchungsdaten.

Fehlermeldungen von Bibliotheken nennen gern den Wert, an dem sie gescheitert sind, und Adressen tragen Suchbegriffe.
Beides wird hier entfernt, bevor es geschrieben wird – auch bei den Meldungen von uvicorn.
"""
from __future__ import annotations

import logging
import re
import traceback

import httpx
from sqlalchemy.exc import DBAPIError

# Meldungen dieser Arten handeln von Netz, Dateien oder Paketen, nicht von Buchungen
_HARMLOS = (OSError, ImportError, httpx.TransportError)
_RE_NAME_IM_PFAD = re.compile(r"^(/api/(?:kategorien|logo)/)[^?]+")


def fehlerart(e: BaseException) -> str:
    """Kurze Beschreibung eines Fehlers ohne die Werte, an denen er entstand."""
    art = type(e).__name__
    if isinstance(e, DBAPIError):  # die Meldung der Datenbank selbst nennt Tabelle und Spalte, keine Werte
        return f"{art}: {e.orig}"
    if isinstance(e, _HARMLOS) or type(e).__module__.startswith("bankpocket."):
        return f"{art}: {e}"
    return art


def spur(e: BaseException | None) -> str:
    """Wie der übliche Traceback, aber mit `fehlerart` statt der vollen Meldung."""
    teile: list[str] = []
    gesehen: set[int] = set()
    while e is not None and id(e) not in gesehen:
        gesehen.add(id(e))
        teile.append("".join(traceback.format_list(traceback.extract_tb(e.__traceback__))) + fehlerart(e))
        e = e.__cause__ or (None if e.__suppress_context__ else e.__context__)
    return "Traceback:\n" + "\n\nDavor:\n".join(reversed(teile))


class OhneInhalte(logging.Filter):
    """Kürzt Adressen im Zugriffsprotokoll und Fehlermeldungen. Lässt jede Zeile durch."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
            adresse, methode, pfad, *rest = record.args
            pfad = _RE_NAME_IM_PFAD.sub(r"\1…", str(pfad).split("?", 1)[0])
            record.args = (adresse, methode, pfad, *rest)
        if record.exc_info and record.exc_info[1] is not None:
            record.exc_text = spur(record.exc_info[1])  # steht er schon da, formatiert logging ihn nicht selbst
        return True


def einrichten() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("fints").setLevel(logging.WARNING)  # FinTS-Protokoll nicht ins Log (enthält Kontodaten)
    for name in ("httpx", "httpcore"):  # schreiben sonst jede Adresse samt Abfrage mit
        logging.getLogger(name).setLevel(logging.WARNING)
    ohne_inhalte = OhneInhalte()
    # uvicorn hat eigene Ausgaben. Filter an der Ausgabe gelten auch für untergeordnete Logger.
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for ausgabe in logging.getLogger(name).handlers:
            ausgabe.addFilter(ohne_inhalte)
