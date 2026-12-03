"""Camada 1: rodar a engine pelo modo ``sim`` da CLI do Forge.

O modo ``sim`` (``forge-gui-desktop/src/main/java/forge/view/SimulateMatch.java``)
roda partidas IA x IA headless. Saída relevante::

    Game Outcome: Turn 13
    Match Result: Ai(1)-Alela Test: 2 Ai(2)-anafenza: 1
    Game Result: Game 3 ended in 6920 ms. Ai(1)-Alela Test has won!

Atenção: o flag ``-f`` escolhe a *variante* de jogo (``GameType``), não a lista de
banidos do formato sancionado — a legalidade é checada à parte, em ``decks.check_deck``.
"""

from __future__ import annotations

import logging
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Settings, settings as default_settings
from .decks import Deck

log = logging.getLogger("card_forge.sim")

#: "Game Result: Game 3 ended in 6920 ms. Ai(1)-X has won!"
_RE_WIN = re.compile(r"Game Result:\s*Game\s+(\d+)\s+ended in\s+(\d+)\s*ms\.\s*(.+?)\s+has won!")
#: "Game Result: Game 1 ended in a Draw! Took 120000 ms."
_RE_DRAW = re.compile(r"Game Result:\s*Game\s+(\d+)\s+ended in a Draw!\s*Took\s+(\d+)\s*ms\.")
#: "Match Result: Ai(1)-X: 2 Ai(2)-Y: 1"
_RE_MATCH = re.compile(r"Match Result:\s*(.+)$")
#: "Game Outcome: Turn 13"
_RE_TURN = re.compile(r"Game Outcome:\s*Turn\s+(\d+)")
#: "Game Outcome: Match Duration 0m : 09s"
_RE_DURATION = re.compile(r"Game Outcome:\s*Match Duration\s+(\d+)m\s*:\s*(\d+)s")
#: "Ai(1)-Nome do deck: 2"
_RE_SCORE = re.compile(r"(Ai\(\d+\)-[^:]+?):\s*(\d+)")


class SimError(RuntimeError):
    """Falha ao rodar a simulação."""


@dataclass
class SimResult:
    """Resultado estruturado de uma rodada de simulação."""

    games: list[dict[str, Any]] = field(default_factory=list)
    scores: dict[str, int] = field(default_factory=dict)
    raw_output: str = ""
    elapsed_s: float = 0.0
    command: list[str] = field(default_factory=list)

    def as_dict(self, include_raw: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "games": self.games,
            "scores": self.scores,
            "total_games": len(self.games),
            "elapsed_s": round(self.elapsed_s, 2),
        }
        if include_raw:
            out["raw_output"] = self.raw_output
        return out


def _player_name(deck_name: str, index: int) -> str:
    """A engine nomeia os jogadores ``Ai(1)-<nome do deck>`` (1-based)."""
    return f"Ai({index + 1})-{deck_name}"


def build_command(
    cfg: Settings,
    jar: Path,
    deck_dir: Path,
    deck_files: list[str],
    *,
    fmt: str = "Commander",
    games: int = 1,
    ai_profiles: list[str] | None = None,
    seed: int | None = None,
    clock_s: int | None = None,
    quiet: bool = True,
    tournament: str | None = None,
    tournament_players: int = 2,
) -> list[str]:
    cmd = [
        cfg.java,
    ]
    if cfg.java_opts:
        cmd += cfg.java_opts.split()
    if cfg.java_headless:
        cmd.append("-Djava.awt.headless=true")
    cmd += [
        "-jar",
        str(jar),
        "sim",
        "-D",
        str(deck_dir),
    ]
    for name in deck_files:
        cmd += ["-d", name]
    cmd += ["-f", fmt]
    if tournament:
        cmd += ["-t", tournament, "-p", str(tournament_players)]
    else:
        cmd += ["-n", str(games)]
    if ai_profiles:
        cmd += ["-a", *ai_profiles]
    if seed is not None:
        cmd += ["-s", str(seed)]
    if clock_s:
        cmd += ["-c", str(clock_s)]
    if quiet:
        cmd.append("-q")
    return cmd


def parse_output(output: str, players: list[str]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Extrai o resultado por jogo e a contagem de vitórias de cada jogador."""
    games: list[dict[str, Any]] = []
    scores: dict[str, int] = {p: 0 for p in players}

    pending_turn = 0
    pending_duration = 0

    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue

        m = _RE_DURATION.match(line)
        if m:
            pending_duration = int(m.group(1)) * 60 + int(m.group(2))
            continue

        m = _RE_TURN.match(line)
        if m:
            pending_turn = int(m.group(1))
            continue

        m = _RE_DRAW.match(line)
        if m:
            games.append(
                {
                    "game": int(m.group(1)),
                    "winner": None,
                    "result": "draw",
                    "duration_ms": int(m.group(2)),
                    "turns": pending_turn,
                }
            )
            pending_turn = 0
            pending_duration = 0
            continue

        m = _RE_WIN.match(line)
        if m:
            winner = m.group(3).strip()
            # o nome vem como "Ai(1)-Deck"; casa com o jogador conhecido
            match = None
            for player in players:
                if winner == player or winner.startswith(player + " "):
                    match = player
                    break
            if match is None:
                match = winner
                scores.setdefault(match, 0)
            scores[match] = scores.get(match, 0) + 1
            games.append(
                {
                    "game": int(m.group(1)),
                    "winner": match,
                    "result": "win",
                    "duration_ms": int(m.group(2)),
                    "turns": pending_turn,
                    "duration_s": pending_duration,
                }
            )
            pending_turn = 0
            pending_duration = 0
            continue

    return games, scores


def run_simulation(
    decks: list[Deck],
    cfg: Settings | None = None,
    *,
    jar: Path,
    deck_dir: Path,
    fmt: str = "Commander",
    games: int = 5,
    ai_profiles: list[str] | None = None,
    seed: int | None = None,
    clock_s: int | None = None,
    quiet: bool = True,
    tournament: str | None = None,
    tournament_players: int = 2,
    timeout_s: int | None = None,
) -> SimResult:
    """Escreve os decks, invoca ``sim`` e devolve o resultado estruturado."""
    cfg = cfg or default_settings()
    deck_dir.mkdir(parents=True, exist_ok=True)

    files: list[str] = []
    players: list[str] = []
    for i, deck in enumerate(decks):
        slug = _slug(deck.name) or f"deck{i}"
        fname = f"{slug}.dck"
        deck.write_dck(deck_dir / fname)
        files.append(fname)
        players.append(_player_name(deck.name, i))

    cmd = build_command(
        cfg,
        jar,
        deck_dir,
        files,
        fmt=fmt,
        games=games,
        ai_profiles=ai_profiles,
        seed=seed,
        clock_s=clock_s if clock_s is not None else cfg.game_clock_s,
        quiet=quiet,
        tournament=tournament,
        tournament_players=tournament_players,
    )

    log.info("sim: %s", " ".join(cmd))
    started = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cfg.install_dir),  # res/ é resolvido relativo ao cwd
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s or cfg.sim_timeout_s,
        )
    except subprocess.TimeoutExpired as exc:
        raise SimError(
            f"simulação excedeu {timeout_s or cfg.sim_timeout_s}s; "
            "aumente CARDFORGE_SIM_TIMEOUT_S ou reduza o número de jogos."
        ) from exc

    elapsed = time.monotonic() - started
    output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")

    if proc.returncode != 0 and "Simulation mode" not in output:
        raise SimError(f"sim falhou (exit {proc.returncode}): {output[-2000:]}")

    games_out, scores = parse_output(output, players)
    if not games_out and "Could not load deck" in output:
        raise SimError(
            "a engine não conseguiu carregar um dos decks:\n" + output[-2000:]
        )

    result = SimResult(
        games=games_out,
        scores=scores,
        raw_output=output,
        elapsed_s=elapsed,
        command=cmd,
    )
    return result


def _slug(text: str) -> str:
    import re

    slug = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return slug[:60]


def summarize(result: SimResult, decks: list[Deck]) -> dict[str, Any]:
    """Win rate por deck a partir do resultado estruturado."""
    by_deck: dict[str, dict[str, Any]] = {}
    total = len(result.games)
    for i, deck in enumerate(decks):
        player = _player_name(deck.name, i)
        wins = result.scores.get(player, 0)
        losses = 0
        draws = 0
        turns: list[int] = []
        for game in result.games:
            if game["winner"] == player:
                wins = game.get("wins", wins)
            elif game["winner"] is None:
                draws += 1
            else:
                losses += 1
            if game.get("turns"):
                turns.append(game["turns"])
        by_deck[deck.name] = {
            "deck": deck.name,
            "commander": deck.commander,
            "wins": wins,
            "losses": losses,
            "draws": draws,
            "games": total,
            "win_rate": round(wins / total * 100, 1) if total else 0.0,
            "avg_turns": round(sum(turns) / len(turns), 1) if turns else None,
        }
    return {
        "total_games": total,
        "decks": list(by_deck.values()),
        "elapsed_s": round(result.elapsed_s, 2),
    }
