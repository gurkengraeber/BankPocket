"""Login für die Web-App: Passwort (scrypt) + signiertes Session-Cookie."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import threading
import time

COOKIE = "bp_session"
COOKIE_OFFEN = "bp_offen"  # wann dieses Gerät zuletzt benutzt wurde, für die automatische Sperre
SPERRE_NACHLAUF = 30  # Sekunden: Die Oberfläche meldet Nutzung nur alle paar Sekunden
SESSION_TAGE = 180
MAX_FEHLVERSUCHE = 5
MAX_FEHLVERSUCHE_GESAMT = 50
SPERRE_SEKUNDEN = 300


def hash_passwort(passwort: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(passwort.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def pruefe_passwort(passwort: str, gespeichert: str | None) -> bool:
    try:
        _, salt, dk = (gespeichert or "").split("$")
        neu = hashlib.scrypt(passwort.encode(), salt=base64.b64decode(salt), n=2**15, r=8, p=1,
                             maxmem=64 * 1024 * 1024, dklen=32)
        return hmac.compare_digest(neu, base64.b64decode(dk))
    except ValueError:
        return False


def erzeuge_token(person: int, secret: bytes, jetzt: float | None = None) -> str:
    ablauf = int(jetzt if jetzt is not None else time.time()) + SESSION_TAGE * 86400
    nachricht = f"{person}.{ablauf}.{secrets.token_hex(8)}"
    return nachricht + "." + hmac.new(secret, nachricht.encode(), hashlib.sha256).hexdigest()


def person_im_token(token: str | None) -> int | None:
    """Wer der Token zu sein behauptet – erst pruefe_token mit dem Geheimnis dieser Person bestätigt es."""
    nr = (token or "").split(".")[0]
    return int(nr) if nr.isascii() and nr.isdecimal() and len(nr) < 10 else None


def pruefe_token(secret: bytes, token: str | None, jetzt: float | None = None) -> bool:
    try:
        nachricht, _, signatur = (token or "").rpartition(".")
        _person, ablauf, _zufall = nachricht.split(".")
        erwartet = hmac.new(secret, nachricht.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(signatur.encode(), erwartet.encode()) and int(ablauf) > (jetzt or time.time())
    except ValueError:
        return False


def _offen_signatur(secret: bytes, zeit: str, sitzung: str) -> str:
    return hmac.new(secret, f"offen.{zeit}.{sitzung}".encode(), hashlib.sha256).hexdigest()


def erzeuge_offen(secret: bytes, sitzung: str) -> str:
    """Bestätigt, dass genau diese Sitzung gerade benutzt wird. Mit jeder gemeldeten Nutzung kommt ein neuer."""
    zeit = str(int(time.time()))
    return f"{zeit}.{_offen_signatur(secret, zeit, sitzung)}"


def ist_offen(secret: bytes, token: str | None, sitzung: str, minuten: int) -> bool:
    zeit, _, signatur = (token or "").partition(".")
    if not hmac.compare_digest(signatur.encode(), _offen_signatur(secret, zeit, sitzung).encode()):
        return False
    return time.time() - int(zeit) <= minuten * 60 + SPERRE_NACHLAUF


class LoginBremse:
    """Nach 5 Fehlversuchen 5 Minuten Pause, je Name. Dazu eine Obergrenze über alle Namen: Erfundene Namen sollen
    weder Rechenzeit noch Speicher ohne Ende kosten."""

    def __init__(self):
        self._fehler: list[tuple[float, str]] = []
        self._lock = threading.Lock()

    def versuch(self, schluessel: str = "") -> bool:
        """Einen Versuch anmelden, bevor das Passwort geprüft wird – sonst kämen viele gleichzeitige Anfragen an der
        Bremse vorbei. False, wenn gerade gesperrt ist."""
        with self._lock:
            grenze = time.time() - SPERRE_SEKUNDEN
            self._fehler = [(t, s) for t, s in self._fehler if t > grenze]
            if (sum(s == schluessel for _, s in self._fehler) >= MAX_FEHLVERSUCHE
                    or len(self._fehler) >= MAX_FEHLVERSUCHE_GESAMT):
                return False
            self._fehler.append((time.time(), schluessel))
            return True

    def erfolg(self, schluessel: str = "") -> None:
        with self._lock:
            self._fehler = [(t, s) for t, s in self._fehler if s != schluessel]
