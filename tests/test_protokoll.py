"""Im Server-Log stehen keine Buchungsdaten."""
import io
import logging
import sys
from datetime import date
from decimal import Decimal as D

import pytest
from uvicorn.logging import AccessFormatter, DefaultFormatter

from bankpocket.db import TransactionRow, make_sessionmaker
from bankpocket.protokoll import OhneInhalte, fehlerart


def ausgabe(formatter):
    puffer = io.StringIO()
    handler = logging.StreamHandler(puffer)
    handler.setFormatter(formatter)
    handler.addFilter(OhneInhalte())
    return handler, puffer


def test_zugriffsprotokoll_ohne_suchbegriffe():
    handler, puffer = ausgabe(AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False))
    for pfad in ("/api/buchungen?suche=Praxis+Beispiel", "/api/logo/netflix.com", "/api/kategorien/Therapie?typ=ausgabe",
                 "/api/kategorien/vorschlag?text=Beispiel", "/api/budgets"):
        handler.handle(logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                                         ("127.0.0.1:1", "GET", pfad, "1.1", 200), None))
    text = puffer.getvalue()
    assert "Beispiel" not in text and "Therapie" not in text and "netflix" not in text
    assert '"GET /api/buchungen HTTP/1.1" 200' in text and '"GET /api/budgets HTTP/1.1" 200' in text


@pytest.mark.parametrize("formatter", [logging.Formatter("%(message)s"), DefaultFormatter("%(message)s", use_colors=False)])
def test_fehler_im_log_ohne_werte(formatter):
    handler, puffer = ausgabe(formatter)
    try:
        try:
            {}["Erika Beispiel"]
        except KeyError as e:
            raise ValueError("Zahl nicht lesbar: 49,90") from e
    except ValueError:
        handler.handle(logging.LogRecord("bankpocket.sync", logging.ERROR, "", 0, "Abruf %s fehlgeschlagen", (3,), sys.exc_info()))
    text = puffer.getvalue()
    assert "Abruf 3 fehlgeschlagen" in text and "test_protokoll.py" in text
    assert "KeyError" in text and "ValueError" in text
    # Quelltextzeilen stehen im Traceback, die Werte aus der Meldung selbst nicht
    assert "ValueError: " not in text and "KeyError: " not in text


def test_datenbankfehler_nennt_keine_buchung(tmp_path):
    sf = make_sessionmaker(f"sqlite:///{tmp_path / 'x.db'}")
    with sf() as s:
        s.add(TransactionRow(account_id=1, buchungsdatum=date(2026, 1, 1), betrag=D("-1"), gegenpartei="Erika Beispiel",
                             verwendungszweck="Geheimes", hash="h"))  # das Konto gibt es nicht
        with pytest.raises(Exception) as e:
            s.commit()
    for text in (str(e.value), fehlerart(e.value)):
        assert "FOREIGN KEY" in text and "Erika" not in text and "Geheimes" not in text
    assert fehlerart(ConnectionError("Host nicht erreichbar")).endswith("Host nicht erreichbar")
