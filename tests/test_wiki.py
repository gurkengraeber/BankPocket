"""Die Seiten unter docs/wiki: Verweise untereinander stimmen, und jede Seite steht in der Seitenleiste."""
import re
from pathlib import Path
from urllib.parse import unquote

WIKI = Path(__file__).resolve().parent.parent / "docs/wiki"
SEITEN = {p.stem: p.read_text(encoding="utf-8") for p in WIKI.glob("*.md")}


def _ohne_code(text: str) -> str:
    return re.sub(r"^ *```.*?^ *```", "", text, flags=re.S | re.M)


def _anker(text: str) -> set[str]:
    """Sprungmarken, wie GitHub sie aus den Überschriften bildet."""
    titel = re.findall(r"^#+ (.+)$", _ohne_code(text), flags=re.M)
    return {re.sub(r"[^\w\- ]", "", t.strip().lower()).replace(" ", "-") for t in titel}


def test_verweise_fuehren_zu_seiten_und_abschnitten():
    falsch = []
    for name, text in SEITEN.items():
        for ziel in re.findall(r"\]\(([^)]+)\)", _ohne_code(text)):
            if ziel.startswith("https://"):
                continue
            seite, _, anker = unquote(ziel).partition("#")
            inhalt = SEITEN.get(seite or name)
            if inhalt is None or (anker and anker not in _anker(inhalt)):
                falsch.append(f"{name}: {ziel}")
    assert not falsch


def test_jede_seite_steht_in_der_seitenleiste():
    verlinkt = set(re.findall(r"\]\(([^)#]+)\)", SEITEN["_Sidebar"]))
    assert {n for n in SEITEN if not n.startswith("_")} == verlinkt
