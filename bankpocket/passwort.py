"""Passwort für die Web-App setzen:  python -m bankpocket.passwort [Name]
(im Container: docker compose exec -u bankpocket bankpocket python -m bankpocket.passwort)

Ohne Name gilt es für die Person, die BankPocket betreibt."""
import sys
from getpass import getpass

from .config import Settings
from .db import make_sessionmaker
from .personen import MIN_PASSWORT, Zentrale, passwort_setzen


def main() -> None:
    settings = Settings.from_env()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    haupt = make_sessionmaker(settings.db_url, settings.db_schluessel())
    zentrale = Zentrale(settings)
    zentrale.uebernehmen(haupt)
    name = " ".join(sys.argv[1:])
    with zentrale.session_factory() as z:
        person = zentrale.nach_name(z, name) if name else zentrale.betreiber(z)
        if person is None:
            raise SystemExit(f"„{name}“ gibt es nicht. Neue Personen lädst du in den Einstellungen der App ein.")
        if not person.betreiber and not person.passwort_hash:
            raise SystemExit(f"„{person.name}“ hat die Einladung noch nicht angenommen.")
        pw = getpass(f"Neues Passwort für {person.name or 'BankPocket'}: ")
        if len(pw) < MIN_PASSWORT:
            raise SystemExit(f"Bitte mindestens {MIN_PASSWORT} Zeichen verwenden.")
        if getpass("Passwort wiederholen: ") != pw:
            raise SystemExit("Die Passwörter stimmen nicht überein.")
        passwort_setzen(person, pw)
        z.commit()
    zentrale.einrichtung_vorbereiten()  # räumt den nicht mehr nötigen Einrichtungscode weg
    print("Passwort gesetzt. Bestehende Anmeldungen und Push-Geräte wurden abgemeldet.")


if __name__ == "__main__":
    main()
