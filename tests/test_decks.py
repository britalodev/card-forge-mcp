"""Testes da camada 0: parsing de listas, .dck e o algoritmo de identidade de cor."""

from __future__ import annotations

import pytest

from card_forge_mcp.cards import (
    colors_from_mana_symbols,
    colors_from_script,
)
from card_forge_mcp.decks import Deck, check_deck, resolve_deck


SAMPLE_LIST = """1 Alela, Artful Provocateur
1 Plains
1 Plains
1 Island
4 Lightning Bolt
"""


def test_parse_list_counts_and_commander():
    deck = Deck.from_list(SAMPLE_LIST, name="Alela Test")
    assert deck.commander == "Alela, Artful Provocateur"
    assert deck.entries["Plains"] == 2
    assert deck.entries["Lightning Bolt"] == 4
    # o comandante não conta duas vezes: 2 Plains + 1 Island + 4 bolts + 1 commander
    assert deck.main_count == 7
    assert deck.total_count == 8


def test_parse_list_ignores_comments_and_blanks():
    deck = Deck.from_list(
        "# comentario\n\n// outro\n1 Alela, Artful Provocateur\n1 Plains\n"
    )
    assert deck.commander == "Alela, Artful Provocateur"
    assert deck.entries == {"Plains": 1}


def test_dck_roundtrip():
    deck = Deck.from_list(SAMPLE_LIST, name="Alela Test")
    text = deck.to_dck()
    assert text.startswith("[metadata]")
    assert "[Commander]" in text and "[Main]" in text
    assert "\ufeff" not in text  # BOM quebra o parser da engine

    reparsed = Deck.from_dck_text(text)
    assert reparsed.commander == deck.commander
    assert reparsed.entries == deck.entries


def test_dck_has_no_bom(tmp_path):
    deck = Deck.from_list(SAMPLE_LIST)
    path = deck.write_dck(tmp_path / "x.dck")
    assert not path.read_bytes().startswith(b"\xef\xbb\xbf")


def test_resolve_deck_from_folder(tmp_path):
    folder = tmp_path / "Obosh - Rakdos"
    folder.mkdir()
    (folder / "Obosh - Rakdos.txt").write_text(SAMPLE_LIST, encoding="utf-8")
    (folder / "Precos por carta.txt").write_text("Plains 1.00", encoding="utf-8")
    deck = resolve_deck(str(folder))
    assert deck.commander == "Alela, Artful Provocateur"


# --------------------------------------------------------- identidade de cor
def test_mana_cost_colors():
    assert colors_from_script("1 W U B", "Legendary Creature", "") == ("W", "U", "B")
    assert colors_from_script("no cost", "Basic Land", "") == ()


def test_basic_land_color_identity_matches_engine():
    # A engine (e o Scryfall) dão identidade de cor à terra básica pelo nome:
    # Plains -> W, Wastes -> incolor. Confirmado contra a engine em 250 cartas.
    assert colors_from_script("no cost", "Basic Land Plains", "({T}: Add {W}.)") == ("W",)
    assert colors_from_script("no cost", "Basic Land", "({T}: Add {C}.)") == ()


def test_plain_color_words_do_not_count():
    # CR 207.4: só símbolos de mana contam, não a palavra solta.
    assert colors_from_script("1", "Artifact Creature Construct", "Create a 1/1 white Human token.") == ()


def test_mana_symbols_in_text_count():
    assert colors_from_mana_symbols("{1}{R}: Deal 1 damage.") == {"R"}
    assert colors_from_mana_symbols("Sacrifice a creature: add {C}{C}{C}{C}.") == set()


def test_reminder_text_is_ignored():
    assert colors_from_mana_symbols("Flying (This creature can't be blocked.) {2}{W}") == {"W"}


def test_split_card_sums_faces():
    # "Twining Twins // Swift Spiral": frente azul, verso branco -> CI WU
    faces = ["ManaCost:2 U U", "Oracle:Flying", "ALTERNATE", "ManaCost:2 W W", "Oracle:Draw"]
    from card_forge_mcp.cards import _parse_faces

    parsed = _parse_faces("\n".join(faces))
    colors = set()
    for face in parsed:
        colors |= set(colors_from_script(face.get("ManaCost", ""), "", face.get("Oracle", "")))
    assert colors == {"U", "W"}


# ------------------------------------------------------------- legalidade
def test_check_deck_flags_size():
    deck = Deck.from_list("1 Plains\n1 Island\n")
    result = check_deck(deck, format_name="Commander")
    assert result["legal"] is False
    assert any(p["code"] == "size" for p in result["problems"])


def test_check_deck_flags_banned():
    deck = Deck.from_list("1 Ancestral Recall\n1 Plains\n")
    result = check_deck(deck, banned=("Ancestral Recall",), format_name="Commander")
    codes = [p["code"] for p in result["problems"]]
    assert "banned" in codes


def test_check_deck_flags_singleton_but_allows_basic_lands():
    deck = Deck.from_list("1 Plains\n1 Plains\n1 Lightning Bolt\n1 Lightning Bolt\n")
    result = check_deck(deck, format_name="Commander")
    codes = [p["code"] for p in result["problems"]]
    assert "singleton" in codes
    dupes = next(p for p in result["problems"] if p["code"] == "singleton")
    assert dupes["cards"] == ["Lightning Bolt"]
