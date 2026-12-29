"""Bilder für die README: Bildschirmfotos aus den Demo-Daten, Banner und Knöpfe.

Vorher den Demo-Server starten (siehe README, „Erst ausprobieren“), dann:
    .venv/bin/python scripts/bildschirmfotos.py docs/bilder [http://127.0.0.1:8000]
Die Logos der Banken und Anbieter holt der Demo-Server aus dem Internet (siehe bankpocket/logos.py). Ohne Verbindung
zeigen die Bilder stattdessen Kürzel und Symbole. Als Ziel docs/bilder angeben, denn das Banner bindet die Fotos von dort ein.
Banner und Knöpfe entstehen aus docs/bilder/quelle/readme.html (Schrift aus frontend/node_modules).
Braucht Chromium (`chromium-browser`) und das Paket `websockets` (kommt mit uvicorn[standard]).
"""
import asyncio
import base64
import json
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import websockets
ZIEL = sys.argv[1]
BASIS = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8000"
PORT = 9333
SEITEN = [  # (Name, Adresse, Breite, Höhe) – je einmal hell (name.png) und dunkel (name-dunkel.png)
    ("uebersicht", "/#/", 390, 844),
    ("buchungen", "/#/konto/1", 390, 844),
    ("vertraege", "/#/vertraege", 390, 844),
    ("analysen", "/#/analysen", 390, 844),
    ("unklar", "/#/unklar", 390, 844),
    ("pc-uebersicht", "/#/", 1280, 800),
]
VORLAGE = (Path(__file__).resolve().parent.parent / "docs/bilder/quelle/readme.html").as_uri()
KNOEPFE = [  # (Datei, Text, Art)
    ("knopf-ausprobieren", "Demo ausprobieren", "haupt"),
    ("knopf-installieren", "Installieren", "neben"),
    ("knopf-banken", "Banken verbinden", "neben"),
    ("knopf-datenschutz", "Datenschutz", "neben"),
    ("knopf-kofi", "Auf Ko-fi einen Kaffee spendieren", "kofi"),
    ("button-try", "Try the demo", "haupt"),
    ("button-install", "Install", "neben"),
    ("button-banks", "Connect banks", "neben"),
    ("button-privacy", "Privacy", "neben"),
    ("button-kofi", "Buy me a coffee on Ko-fi", "kofi"),
]
p = subprocess.Popen(["chromium-browser", "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                      f"--remote-debugging-port={PORT}", f"--user-data-dir={tempfile.mkdtemp()}", "about:blank"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
async def main():
    for _ in range(40):
        try:
            tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")); break
        except Exception: time.sleep(0.25)
    ws_url = next(t["webSocketDebuggerUrl"] for t in tabs if t["type"] == "page")
    async with websockets.connect(ws_url, max_size=50_000_000) as ws:
        nr = 0
        async def cdp(methode, **params):
            nonlocal nr; nr += 1
            await ws.send(json.dumps({"id": nr, "method": methode, "params": params}))
            while True:
                a = json.loads(await ws.recv())
                if a.get("id") == nr: return a.get("result", {})
        await cdp("Page.enable")
        await cdp("Page.navigate", url=BASIS + "/"); await asyncio.sleep(2)
        await cdp("Runtime.evaluate", expression="localStorage.setItem('bp_startbildschirm_weg','1')")
        async def logos_abwarten():  # der Server holt jedes Logo beim ersten Mal erst aus dem Internet
            for _ in range(60):
                r = await cdp("Runtime.evaluate", returnByValue=True, expression=
                              "[...document.images].every(i => i.complete || i.getBoundingClientRect().top > innerHeight)")
                if r["result"]["value"]: return
                await asyncio.sleep(0.5)
        async def foto(datei, **optionen):
            bild = await cdp("Page.captureScreenshot", format="png", **optionen)
            open(f"{ZIEL}/{datei}.png", "wb").write(base64.b64decode(bild["data"]))
            print(datei, len(bild["data"]) * 3 // 4 // 1024, "kB")
        for thema, endung in (("light", ""), ("dark", "-dunkel")):
            await cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": thema}])
            for name, adresse, b, h in SEITEN:
                await cdp("Emulation.setDeviceMetricsOverride", width=b, height=h, deviceScaleFactor=2, mobile=b < 700)
                await cdp("Page.navigate", url="about:blank"); await asyncio.sleep(0.3)
                await cdp("Page.navigate", url=BASIS + adresse); await asyncio.sleep(4); await logos_abwarten()
                await foto(name + endung)
        await cdp("Emulation.setDeviceMetricsOverride", width=1280, height=640, deviceScaleFactor=2, mobile=False)
        await cdp("Emulation.setDefaultBackgroundColorOverride", color={"r": 0, "g": 0, "b": 0, "a": 0})
        for datei, abfrage in [("banner", "banner&sprache=de"), ("banner-en", "banner&sprache=en")] + [
                (datei, urllib.parse.urlencode({"knopf": text, "art": art})) for datei, text, art in KNOEPFE]:
            await cdp("Page.navigate", url=f"{VORLAGE}?{abfrage}"); await asyncio.sleep(1)
            r = await cdp("Runtime.evaluate", returnByValue=True, expression=
                          "document.fonts.ready.then(() => { const r = document.body.firstElementChild"
                          ".getBoundingClientRect(); return [r.width, r.height]; })", awaitPromise=True)
            b, h = r["result"]["value"]
            await foto(datei, clip={"x": 0, "y": 0, "width": b, "height": h, "scale": 1})
try:
    asyncio.run(main())
finally:
    p.terminate()
