"""Einstiegspunkt für den Server.

    uvicorn bankpocket.main:app --host 0.0.0.0 --port 8000 --workers 1

Nur im Heimnetz bzw. über VPN erreichbar machen, nie per Portfreigabe ins Internet.
Genau EIN Worker: Abrufe und Zeitplan laufen im Prozess.
Konfiguration über Umgebungsvariablen, siehe docs/env.example.
"""
from . import protokoll
from .api import create_app

protokoll.einrichten()

app = create_app()
