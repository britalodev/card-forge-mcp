"""Testes do parser de saída do modo ``sim`` e da Camada 0 (formatos)."""

from __future__ import annotations

from pathlib import Path

from card_forge_mcp.cards import load_formats
from card_forge_mcp.sim import parse_output

SAMPLE_OUTPUT = """
Simulation mode
Ai(1)-Alela Test - one game of Commander
Game Outcome: Turn 13
Game Outcome: Match Duration 0m : 09s
Game Outcome: Ai(1)-Alela Test has won because all opponents have lost
Match Result: Ai(1)-Alela Test: 1
Game Result: Game 1 ended in 9756 ms. Ai(1)-Alela Test has won!
Game Outcome: Turn 14
Match Result: Ai(1)-Alela Test: 1 Ai(2)-anafenza: 0
Game Result: Game 2 ended in 6920 ms. Ai(2)-anafenza has won!
Game Outcome: Turn 20
Game Result: Game 3 ended in a Draw! Took 120000 ms.
"""


def test_parse_output_counts_wins():
    players = ["Ai(1)-Alela Test", "Ai(2)-anafenza"]
    games, scores = parse_output(SAMPLE_OUTPUT, players)
    assert len(games) == 3
    assert scores["Ai(1)-Alela Test"] == 1
    assert scores["Ai(2)-anafenza"] == 1


def test_parse_output_captures_turns():
    players = ["Ai(1)-Alela Test", "Ai(2)-anafenza"]
    games, _ = parse_output(SAMPLE_OUTPUT, players)
    assert games[0]["turns"] == 13
    assert games[1]["turns"] == 14


def test_parse_output_handles_draw():
    players = ["Ai(1)-A", "Ai(2)-B"]
    games, scores = parse_output(
        "Game Result: Game 1 ended in a Draw! Took 120000 ms.", players
    )
    assert games[0]["result"] == "draw"
    assert games[0]["winner"] is None


def test_load_formats_reads_ban_list(tmp_path):
    fmt = tmp_path / "Casual"
    fmt.mkdir()
    (fmt / "Commander.txt").write_text(
        "[format]\nName:Commander\nType:Casual\nSubtype:Commander\n"
        "Order:137\nBanned:Black Lotus;Ancestral Recall\n",
        encoding="utf-8",
    )
    formats = load_formats(tmp_path)
    assert "commander" in formats
    f = formats["commander"]
    assert f.type == "Casual"
    assert f.banned == ("Black Lotus", "Ancestral Recall")
