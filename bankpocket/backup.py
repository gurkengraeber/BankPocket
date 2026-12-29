"""Tägliche Sicherung: Datenbank samt Schlüsseldateien als ein Archiv, auf Wunsch verschlüsselt und in die Cloud.

- Ohne weitere Einstellung liegt jeden Tag ein Archiv in `data/backups/` (hilft bei kaputter Datenbank, nicht bei
  kaputter Festplatte).
- Mit `BANKPOCKET_BACKUP_PASSWORT` wird das Archiv verschlüsselt (AES-256, Format von `openssl enc` – lässt sich
  auch ohne BankPocket wieder öffnen).
- Mit `BANKPOCKET_BACKUP_ZIEL` (ein rclone-Ziel wie `pcloud:Backup/BankPocket` oder ein Ordner) wird es zusätzlich
  dorthin kopiert – nur verschlüsselt, nie im Klartext.

Von Hand:  python -m bankpocket.backup                      (jetzt sichern)
           python -m bankpocket.backup vor-update            (zusätzliches Archiv, bleibt auf dem Server)
           python -m bankpocket.backup entschluesseln DATEI  (ergibt DATEI ohne „.enc“)
Ohne BankPocket:  openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -in DATEI.enc -out DATEI
"""
from __future__ import annotations

import io
import logging
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from cryptography.hazmat.primitives import hashes, padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from .config import Settings
from .db import roh_verbinden
from .kassen import datenbanken
from .personen import DATEI as ZENTRALE

log = logging.getLogger(__name__)

RUNDEN = 600_000
TAGE_BEHALTEN = 14  # die letzten Tage lückenlos …
MONATE_BEHALTEN = 12  # … und je Monat die erste Sicherung
BEILAGEN = ("secret.key", "vapid_private.pem")  # ohne secret.key sind die gespeicherten Bank-Zugänge nicht lesbar
_PREFIX, _MAGIC, _GZIP = "bankpocket-", b"Salted__", b"\x1f\x8b"
_VOR_UPDATE, VOR_UPDATE_BEHALTEN = "vor-update-", 3
_UNFERTIG = ".unfertig-"  # beginnt anders als eine Sicherung: ein abgebrochener Lauf zählt nie als eine


OHNE_SCHLUESSEL = ("Der Schlüssel deiner verschlüsselten Datenbank ist nicht mehr in der Sicherung, weil kein Sicherungspasswort gesetzt "
                   "ist. Trag BANKPOCKET_BACKUP_PASSWORT in der .env ein oder bewahre die Schlüsseldatei selbst getrennt auf.")


class BackupFehler(Exception):
    pass


@dataclass
class Ergebnis:
    datei: Path
    verschluesselt: bool
    hochgeladen: bool
    ziel: str = ""
    ohne_db_schluessel: bool = False  # verschlüsselte Datenbank, deren Schlüssel mangels Passwort nicht im Archiv ist


def _schluessel(passwort: str, salt: bytes) -> tuple[bytes, bytes]:
    roh = PBKDF2HMAC(hashes.SHA256(), 48, salt, RUNDEN).derive(passwort.encode())
    return roh[:32], roh[32:]


def verschluesseln(daten: bytes, passwort: str) -> bytes:
    salt = os.urandom(8)
    key, iv = _schluessel(passwort, salt)
    pad = padding.PKCS7(128).padder()
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return _MAGIC + salt + enc.update(pad.update(daten) + pad.finalize()) + enc.finalize()


def entschluesseln(daten: bytes, passwort: str) -> bytes:
    if not daten.startswith(_MAGIC):
        raise BackupFehler("Das ist keine verschlüsselte BankPocket-Sicherung.")
    key, iv = _schluessel(passwort, daten[8:16])
    dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    unpad = padding.PKCS7(128).unpadder()
    try:
        klar = unpad.update(dec.update(daten[16:]) + dec.finalize()) + unpad.finalize()
    except ValueError as e:
        raise BackupFehler("Entschlüsselung fehlgeschlagen – falsches Passwort?") from e
    if not klar.startswith(_GZIP):  # etwa jedes 256. falsche Passwort ergibt zufällig ein gültiges Ende
        raise BackupFehler("Entschlüsselung fehlgeschlagen – falsches Passwort?")
    return klar


def _archiv(settings: Settings) -> bytes:
    """Datenbanken aller Kassen (als in sich stimmige Kopien, auch während die App läuft) plus Schlüsseldateien als
    tar.gz. Die Pfade im Archiv sind die in data/, zum Zurückholen wird es dort entpackt.

    Neben jeder Datenbank liegt dort ein Journal (-wal, -shm), auch nach dem Beenden. Bliebe es beim Entpacken stehen,
    spielte SQLite es in die zurückgeholte Datenbank ein und stellte still den neueren Stand wieder her. Deshalb enthält
    das Archiv leere Journale, die beim Entpacken das alte ersetzen."""
    dbs = datenbanken(settings)
    if not dbs:
        raise BackupFehler("Keine SQLite-Datenbank gefunden – nichts zu sichern.")
    if (settings.data_dir / ZENTRALE).is_file():  # Personen und Passwörter
        dbs[ZENTRALE] = settings.data_dir / ZENTRALE
    puffer = io.BytesIO()
    with tempfile.TemporaryDirectory(dir=settings.data_dir) as tmp:
        schluessel = settings.db_schluessel()  # verschlüsselte Datenbank: die Kopie ist ebenso verschlüsselt
        for name, db in dbs.items():
            kopie = Path(tmp) / name
            kopie.parent.mkdir(parents=True, exist_ok=True)
            quelle, ziel = roh_verbinden(db, schluessel), roh_verbinden(kopie, schluessel)
            try:
                quelle.backup(ziel)
                if ziel.execute("pragma integrity_check").fetchone()[0] != "ok":
                    raise BackupFehler(f"Die Kopie der Datenbank {name} ist beschädigt.")
            finally:
                quelle.close()
                ziel.close()
        with tarfile.open(fileobj=puffer, mode="w:gz") as tar:
            for name in dbs:
                tar.add(Path(tmp) / name, arcname=name)
                for endung in ("-wal", "-shm"):
                    leer = tarfile.TarInfo(name + endung)
                    leer.mode, leer.mtime = 0o600, int(datetime.now().timestamp())
                    tar.addfile(leer)
            for name in BEILAGEN:
                pfad = settings.key_file if name == "secret.key" else settings.data_dir / name
                if pfad and Path(pfad).exists():
                    tar.add(pfad, arcname=name)
            # Zur Wiederherstellung genügt so das Sicherungspasswort. Ohne Passwort bleibt der Schlüssel draußen: Im
            # Klartext neben der Datenbank wäre deren Verschlüsselung wertlos.
            if schluessel and settings.backup_passwort:
                schluesseldatei = Path(tmp) / "db.key"
                schluesseldatei.write_text(schluessel + "\n")
                tar.add(schluesseldatei, arcname="db.key")
    return puffer.getvalue()


def _schreiben(datei: Path, daten: bytes) -> None:
    """Erst vollständig auf die Platte, dann an seinen Platz: Eine vorhandene Datei bleibt heil, wenn es misslingt."""
    neu = datei.with_name(_UNFERTIG + datei.name)
    try:
        fd = os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(daten)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(neu, datei)
    except BaseException:
        neu.unlink(missing_ok=True)
        raise


def _tag(name: str) -> date | None:
    if not name.startswith(_PREFIX):
        return None
    try:
        return date.fromisoformat(name[len(_PREFIX):len(_PREFIX) + 10])
    except ValueError:
        return None


def _ueberzaehlig(namen: list[str], heute: date) -> list[str]:
    """Welche dieser Sicherungen sind alt genug zum Löschen? Andere Dateien im Ordner bleiben außen vor."""
    sicherungen = sorted((n for n in namen if _tag(n)), key=_tag, reverse=True)
    behalten = set(sicherungen[:TAGE_BEHALTEN])
    monate: dict[tuple[int, int], str] = {}
    for n in sicherungen:
        monate[(_tag(n).year, _tag(n).month)] = n  # absteigend sortiert: am Ende steht die früheste des Monats
    behalten |= {n for (j, m), n in monate.items() if (heute.year - j) * 12 + heute.month - m < MONATE_BEHALTEN}
    return [n for n in sicherungen if n not in behalten]


def unverschluesselte(settings: Settings) -> list[Path]:
    """Sicherungen aus der Zeit ohne Sicherungspasswort."""
    ordner = settings.data_dir / "backups"
    return sorted(d for prefix in (_PREFIX, _VOR_UPDATE) for d in ordner.glob(f"{prefix}*.tar.gz"))


def _nachtraeglich_verschluesseln(settings: Settings) -> None:
    from .datenbank import _ueberschreiben_und_loeschen
    for alt in unverschluesselte(settings):
        daten = alt.read_bytes()
        neu = alt.with_name(alt.name + ".enc")
        _schreiben(neu, verschluesseln(daten, settings.backup_passwort))
        if entschluesseln(neu.read_bytes(), settings.backup_passwort) != daten:
            log.warning("Alte Sicherung %s bleibt unverschlüsselt liegen: die verschlüsselte weicht ab", alt.name)
            continue
        _ueberschreiben_und_loeschen(alt)


def _rclone(*args: str, timeout: int = 120) -> str:
    r = subprocess.run(["rclone", *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise BackupFehler(f"Hochladen fehlgeschlagen: {r.stderr.strip()[-300:]}")
    return r.stdout


def _hochladen(datei: Path, ziel: str, heute: date) -> None:
    """Die neue Sicherung kopieren, dazu alle, die im Ziel noch fehlen (etwa weil es einen Tag nicht erreichbar war).
    Im Ziel gelten dieselben Fristen. Was dort liegt, zählt für sich: Nach einem Umzug auf einen neuen Server ist der
    Ordner hier fast leer, die alten Sicherungen im Ziel müssen trotzdem bleiben."""
    if ":" in ziel and not Path(ziel).is_absolute():  # rclone-Ziel („pcloud:Ordner“)
        if not shutil.which("rclone"):
            raise BackupFehler("rclone ist nicht installiert – ohne geht kein Hochladen in die Cloud.")
        _rclone("copy", str(datei), ziel, timeout=600)
        _rclone("copy", str(datei.parent), ziel, "--include", f"{_PREFIX}*.enc", "--ignore-existing", timeout=1800)
        try:
            for name in _ueberzaehlig(_rclone("lsf", ziel, "--files-only").splitlines(), heute):
                _rclone("deletefile", f"{ziel.rstrip('/')}/{name}")
        except (BackupFehler, subprocess.TimeoutExpired) as e:  # hochgeladen ist sie, aufräumen kann der nächste Lauf
            log.warning("Alte Sicherungen im Ziel nicht gelöscht: %s", e)
        return
    ordner = Path(ziel)
    ordner.mkdir(parents=True, exist_ok=True)
    for d in sorted(datei.parent.glob(f"{_PREFIX}*.enc")):
        if d == datei or not (ordner / d.name).exists():
            _schreiben(ordner / d.name, d.read_bytes())
    for name in _ueberzaehlig([d.name for d in ordner.iterdir()], heute):
        (ordner / name).unlink(missing_ok=True)


def vor_update(settings: Settings, jetzt: datetime | None = None) -> Path:
    """Eigenes Archiv direkt vor einem Update. Die tägliche Sicherung vom selben Tag bleibt daneben stehen."""
    daten, passwort = _archiv(settings), settings.backup_passwort
    ordner = settings.data_dir / "backups"
    ordner.mkdir(mode=0o700, exist_ok=True)
    datei = ordner / f"{_VOR_UPDATE}{(jetzt or datetime.now()):%Y-%m-%d-%H%M%S}.tar.gz{'.enc' if passwort else ''}"
    _schreiben(datei, verschluesseln(daten, passwort) if passwort else daten)
    for alt in sorted(ordner.glob(f"{_VOR_UPDATE}*"), reverse=True)[VOR_UPDATE_BEHALTEN:]:
        alt.unlink()
    return datei


def sichern(settings: Settings, heute: date | None = None) -> Ergebnis:
    heute = heute or date.today()
    passwort, ziel = settings.backup_passwort, settings.backup_ziel
    daten = _archiv(settings)
    ordner = settings.data_dir / "backups"
    ordner.mkdir(mode=0o700, exist_ok=True)
    for rest in ordner.glob(f"{_UNFERTIG}*"):
        rest.unlink()
    datei = ordner / f"{_PREFIX}{heute.isoformat()}.tar.gz{'.enc' if passwort else ''}"
    _schreiben(datei, verschluesseln(daten, passwort) if passwort else daten)
    for alt in ordner.glob(f"{_PREFIX}{heute.isoformat()}*"):  # erneuter Lauf am selben Tag ersetzt die Sicherung
        if alt != datei:
            alt.unlink()
    for name in _ueberzaehlig([d.name for d in ordner.iterdir()], heute):
        (ordner / name).unlink()
    if passwort:
        _nachtraeglich_verschluesseln(settings)
    if ziel:
        if not passwort:
            raise BackupFehler("Ohne BANKPOCKET_BACKUP_PASSWORT wird nichts hochgeladen – die Sicherung wäre unverschlüsselt.")
        _hochladen(datei, ziel, heute)
    return Ergebnis(datei, bool(passwort), bool(ziel), ziel, bool(settings.db_schluessel()) and not passwort)


def stand(session) -> dict:
    from .db import kv_get
    return {"zuletzt": kv_get(session, "backup_zuletzt"), "fehler": kv_get(session, "backup_fehler") or None,
            "verschluesselt": kv_get(session, "backup_verschluesselt") == "1",
            "hochgeladen": kv_get(session, "backup_hochgeladen") == "1"}


def taeglich(ctx, erzwingen: bool = False) -> None:
    """Einmal am Tag sichern (nach dem ersten automatischen Abruf). Ein Fehler landet als Hinweis in der App."""
    from .db import kv_get, kv_set
    heute = ctx.today()
    with ctx.session_factory() as s:
        if not erzwingen and (kv_get(s, "backup_zuletzt") or "")[:10] == heute.isoformat() and not kv_get(s, "backup_fehler"):
            return
    try:
        erg, fehler = sichern(ctx.settings, heute), ""
        log.info("Sicherung geschrieben: %s%s", erg.datei.name, f" → {erg.ziel}" if erg.hochgeladen else "")
    except Exception as e:  # noqa: BLE001 – eine misslungene Sicherung darf die Abrufe nicht stören
        log.exception("Sicherung fehlgeschlagen")
        erg, fehler = None, str(e) or type(e).__name__
    with ctx.session_factory() as s:
        kv_set(s, "backup_fehler", fehler)
        if erg:
            kv_set(s, "backup_zuletzt", datetime.now().isoformat(timespec="seconds"))
            kv_set(s, "backup_verschluesselt", "1" if erg.verschluesselt else "0")
            kv_set(s, "backup_hochgeladen", "1" if erg.hochgeladen else "0")
            if erg.ohne_db_schluessel:  # einmal melden, danach steht es in den Einstellungen
                ctx.notifier.hinweis(s, "sicherung", "Schlüssel fehlt in der Sicherung", OHNE_SCHLUESSEL,
                                     link="#/einstellungen", schluessel="sicherung|ohne-schluessel")
        else:
            ctx.notifier.hinweis(s, "sicherung", "Sicherung fehlgeschlagen", fehler[:200], link="#/einstellungen",
                                 schluessel=f"sicherung|{heute}")
        s.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings.from_env()
    if len(sys.argv) >= 3 and sys.argv[1] == "entschluesseln":
        quelle = Path(sys.argv[2])
        if not settings.backup_passwort:
            sys.exit("BANKPOCKET_BACKUP_PASSWORT ist nicht gesetzt.")
        ziel = quelle.with_suffix("") if quelle.suffix == ".enc" else quelle.with_name(quelle.name + ".tar.gz")
        try:
            _schreiben(ziel, entschluesseln(quelle.read_bytes(), settings.backup_passwort))
        except BackupFehler as e:
            sys.exit(str(e))
        print(f"Entschlüsselt: {ziel}  (enthält die Datenbanken und die Schlüsseldateien). Zurückholen: BankPocket beenden, in data/ alle "
              "Dateien mit der Endung .db-wal und .db-shm löschen, dann das Archiv dorthin entpacken. db.key gehört an den Ort aus "
              "BANKPOCKET_DB_KEY_FILE.")
        return
    try:
        if sys.argv[1:] == ["vor-update"]:
            print(f"Gesichert: {vor_update(settings)}")
            return
        erg = sichern(settings)
    except BackupFehler as e:
        sys.exit(str(e))
    print(f"Gesichert: {erg.datei}" + (" (verschlüsselt)" if erg.verschluesselt else " (unverschlüsselt)")
          + (f", hochgeladen nach {erg.ziel}" if erg.hochgeladen else ""))
    if erg.ohne_db_schluessel:
        print("Achtung: " + OHNE_SCHLUESSEL)


if __name__ == "__main__":
    main()
