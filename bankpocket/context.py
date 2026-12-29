"""Zustand einer Kasse in der laufenden App (Datenbank, Schlüssel, Dienste). Siehe kassen.py."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable

from sqlalchemy.orm import sessionmaker

from .config import Settings
from .contracts import Zuordnung, zuordnung_aktiv
from .notify import Notifier
from .vault import Vault


@dataclass
class AppContext:
    settings: Settings
    session_factory: sessionmaker
    vault: Vault
    notifier: Notifier
    today: Callable[[], date]
    now: Callable[[], datetime]
    source_factory: Callable[..., Any]  # FinTS
    manager: Any = None  # SyncManager
    quellen: dict[str, Callable[..., Any]] | None = None  # weitere Quellen nach Verbindungsart
    ki_client: Callable[[str | None], Any] | None = None  # API-Schlüssel → KI-Client (in Tests ersetzbar)
    teilen: Any = None  # Teilen: gemeinsame Kassen
    nr: int = 1  # Nummer der Kasse
    zuordnung: Zuordnung = field(default_factory=Zuordnung)  # eigene Regeln und KI-Ergebnisse dieser Kasse

    def aktiv(self):
        """Innerhalb dieses Blocks ordnen contracts.categorize & Co. nach den Regeln dieser Kasse ein. Anfragen und
        Abrufe laufen immer darin; wer selbst einen Thread startet, muss ihn auch selbst öffnen."""
        return zuordnung_aktiv(self.zuordnung)

    def quelle(self, art: str) -> Callable[..., Any] | None:
        if self.quellen and art in self.quellen:
            return self.quellen[art]
        return self.source_factory if art == "fints" else None
