import io
import shutil
import subprocess
import sys
import tarfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from bankpocket import backup
from bankpocket.config import Settings
from bankpocket.db import Account, make_sessionmaker

WURZEL = Path(__file__).resolve().parent.parent


def _settings(tmp_path, **kw):
    settings = Settings(data_dir=tmp_path / "data", **kw)
    settings.data_dir.mkdir()
    with make_sessionmaker(settings.db_url)() as s:
        s.add(Account(name="Girokonto", quelle="ing", typ="giro", gruppe="Tägliche Konten"))
        s.commit()
    settings.key_file.write_text("geheim")
    return settings


def test_unverschluesselt_bleibt_auf_dem_server(tmp_path):
    settings = _settings(tmp_path)
    erg = backup.sichern(settings, date(2026, 10, 4))
    assert (erg.verschluesselt, erg.hochgeladen) == (False, False)
    with tarfile.open(erg.datei) as tar:
        assert set(tar.getnames()) == {"bankpocket.db", "bankpocket.db-wal", "bankpocket.db-shm", "secret.key"}
    # ohne Passwort wird nie hochgeladen
    settings.backup_ziel = str(tmp_path / "cloud")
    with pytest.raises(backup.BackupFehler):
        backup.sichern(settings, date(2026, 10, 4))
    assert not (tmp_path / "cloud").exists()


def test_verschluesselt_hochladen_und_wiederherstellen(tmp_path):
    ziel = tmp_path / "cloud"
    settings = _settings(tmp_path, backup_passwort="sehr geheim", backup_ziel=str(ziel))
    erg = backup.sichern(settings, date(2026, 10, 4))
    kopie = ziel / erg.datei.name
    assert erg.verschluesselt and erg.hochgeladen and kopie.name == "bankpocket-2026-10-04.tar.gz.enc"
    assert b"SQLite format" not in kopie.read_bytes()
    with pytest.raises(backup.BackupFehler):
        backup.entschluesseln(kopie.read_bytes(), "falsch")
    archiv = tmp_path / "zurueck.tar.gz"
    archiv.write_bytes(backup.entschluesseln(kopie.read_bytes(), "sehr geheim"))
    with tarfile.open(archiv) as tar:
        tar.extractall(tmp_path / "zurueck", filter="data")
    with make_sessionmaker(f"sqlite:///{tmp_path}/zurueck/bankpocket.db")() as s:
        assert s.get(Account, 1).name == "Girokonto"
    assert (tmp_path / "zurueck" / "secret.key").read_text() == "geheim"


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl fehlt")
def test_laesst_sich_ohne_bankpocket_mit_openssl_oeffnen(tmp_path):
    settings = _settings(tmp_path, backup_passwort="sehr geheim")
    erg = backup.sichern(settings, date(2026, 10, 4))
    aus = tmp_path / "aus.tar.gz"
    subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", str(backup.RUNDEN), "-md", "sha256",
                    "-in", str(erg.datei), "-out", str(aus), "-pass", "pass:sehr geheim"], check=True)
    with tarfile.open(aus) as tar:
        assert "bankpocket.db" in tar.getnames()


def test_alte_sicherungen_werden_ausgemistet(tmp_path):
    ziel = tmp_path / "cloud"
    settings = _settings(tmp_path, backup_passwort="x", backup_ziel=str(ziel))
    start = date(2026, 7, 1)
    for n in range(100):
        backup.sichern(settings, start + timedelta(days=n))
    namen = sorted(d.name[11:21] for d in ziel.iterdir())
    # die letzten 14 Tage lückenlos, davor je Monat die erste
    assert namen[:3] == ["2026-07-01", "2026-08-01", "2026-09-01"] and len(namen) == 3 + 14
    assert namen[-1] == "2026-10-08" and sorted(d.name for d in (settings.data_dir / "backups").iterdir()) == sorted(
        d.name for d in ziel.iterdir())


def test_zurueckholen_verwirft_das_liegengebliebene_journal(tmp_path):
    """Neben der Datenbank bleibt ein Journal liegen. Es darf den zurückgeholten Stand nicht wieder überschreiben."""
    settings = _settings(tmp_path)
    erg = backup.sichern(settings, date(2026, 10, 4))
    aendern = ("import os, sys; from bankpocket.db import *; s = make_sessionmaker(sys.argv[1])(); "
               "s.get(Account, 1).name = 'Danach geändert'; s.commit(); os._exit(0)")
    subprocess.run([sys.executable, "-c", aendern, settings.db_url], check=True, cwd=WURZEL)
    assert (settings.data_dir / "bankpocket.db-wal").stat().st_size > 0
    subprocess.run(["tar", "-xzf", str(erg.datei), "-C", str(settings.data_dir)], check=True)  # wie in der README
    with make_sessionmaker(settings.db_url)() as s:
        assert s.get(Account, 1).name == "Girokonto"


def test_abgebrochener_lauf_laesst_die_sicherung_vom_selben_tag_stehen(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    erg = backup.sichern(settings, date(2026, 10, 4))
    vorher = erg.datei.read_bytes()

    def platte_voll(fd):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as m:
        m.setattr(backup.os, "fsync", platte_voll)
        with pytest.raises(OSError):
            backup.sichern(settings, date(2026, 10, 4))
    assert [d.name for d in erg.datei.parent.iterdir()] == [erg.datei.name] and erg.datei.read_bytes() == vorher


def test_alte_sicherungen_werden_mit_passwort_nachtraeglich_verschluesselt(tmp_path):
    settings = _settings(tmp_path)
    alt = backup.sichern(settings, date(2026, 10, 3)).datei
    inhalt = alt.read_bytes()
    settings.backup_passwort = "sehr geheim"
    neu = backup.sichern(settings, date(2026, 10, 4)).datei
    assert sorted(d.name for d in neu.parent.iterdir()) == [f"{alt.name}.enc", neu.name]
    assert backup.entschluesseln(alt.with_name(f"{alt.name}.enc").read_bytes(), "sehr geheim") == inhalt


def test_sicherung_vor_dem_update(tmp_path):
    settings = _settings(tmp_path)
    taeglich = backup.sichern(settings, date(2026, 10, 4)).datei
    vorher = taeglich.read_bytes()
    dateien = [backup.vor_update(settings, datetime(2026, 10, 4, 10, i)) for i in range(5)]
    assert [d.exists() for d in dateien] == [False, False, True, True, True] and taeglich.read_bytes() == vorher
    assert dateien[-1].name == "vor-update-2026-10-04-100400.tar.gz" and dateien[-1].stat().st_mode & 0o777 == 0o600
    # mit Passwort: neue gleich verschlüsselt, alte bei der nächsten täglichen Sicherung. Hochgeladen wird keine davon.
    settings.backup_passwort, settings.backup_ziel = "sehr geheim", str(tmp_path / "cloud")
    neu = backup.vor_update(settings, datetime(2026, 10, 4, 11, 0))
    with tarfile.open(fileobj=io.BytesIO(backup.entschluesseln(neu.read_bytes(), "sehr geheim"))) as tar:
        assert {"bankpocket.db", "secret.key"} <= set(tar.getnames())
    backup.sichern(settings, date(2026, 10, 5))
    assert not list(neu.parent.glob("*.tar.gz")) and len(list(neu.parent.glob("vor-update-*.enc"))) == 3
    assert not list((tmp_path / "cloud").glob("vor-update-*"))


def test_verpasstes_hochladen_wird_nachgereicht(tmp_path):
    ziel = tmp_path / "cloud"
    settings = _settings(tmp_path, backup_passwort="x", backup_ziel=str(ziel))
    ziel.write_text("keine Platte eingehängt")
    with pytest.raises(OSError):
        backup.sichern(settings, date(2026, 10, 4))
    ziel.unlink()
    backup.sichern(settings, date(2026, 10, 5))
    assert sorted(d.name[11:21] for d in ziel.iterdir()) == ["2026-10-04", "2026-10-05"]


def test_neuer_server_loescht_keine_sicherungen_im_ziel(tmp_path):
    ziel = tmp_path / "cloud"
    ziel.mkdir()
    for tag in range(1, 11):
        (ziel / f"bankpocket-2026-10-{tag:02}.tar.gz.enc").write_bytes(b"vom alten Server")
    (ziel / "etwas-anderes.txt").write_text("x")
    settings = _settings(tmp_path, backup_passwort="x", backup_ziel=str(ziel))
    backup.sichern(settings, date(2026, 10, 11))
    assert len(list(ziel.iterdir())) == 12


def test_rclone_reicht_nach_und_raeumt_im_ziel_auf(tmp_path, monkeypatch):
    """rclone ist im Test ein kleines Skript, das wie das echte kopiert, auflistet und löscht."""
    ziel, protokoll = tmp_path / "wolke", tmp_path / "aufrufe"
    ziel.mkdir()
    for monat in range(1, 10):  # Januar 2025 bis September 2025 sind älter als ein Jahr
        (ziel / f"bankpocket-2025-{monat:02}-01.tar.gz.enc").write_bytes(b"alt")
    skript = tmp_path / "bin" / "rclone"
    skript.parent.mkdir()
    skript.write_text(f"""#!/bin/sh
echo "$@" >> {protokoll}
case "$1" in
  copy) if [ -d "$2" ]; then for f in "$2"/bankpocket-*.enc; do [ -e "{ziel}/${{f##*/}}" ] || cp "$f" {ziel}/; done; else cp "$2" {ziel}/; fi ;;
  lsf) ls {ziel} ;;
  deletefile) rm "{ziel}/${{2##*/}}" ;;
esac
""")
    skript.chmod(0o755)
    monkeypatch.setenv("PATH", f"{skript.parent}:/usr/bin:/bin")
    settings = _settings(tmp_path, backup_passwort="x")
    for tag in range(1, 15):
        backup.sichern(settings, date(2026, 10, tag))
    settings.backup_ziel = "wolke:Backup"
    assert backup.sichern(settings, date(2026, 10, 15)).hochgeladen
    namen = sorted(d.name[11:21] for d in ziel.iterdir())
    assert namen == [f"2026-10-{tag:02}" for tag in range(1, 16)]


def test_falsches_passwort_faellt_immer_auf(monkeypatch):
    monkeypatch.setattr(backup, "RUNDEN", 1)
    daten = backup.verschluesseln(b"\x1f\x8b" + b"x" * 50, "richtig")
    for n in range(2000):
        with pytest.raises(backup.BackupFehler):
            backup.entschluesseln(daten, f"falsch{n}")
