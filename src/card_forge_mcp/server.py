"""Servidor MCP Card-Forge: a engine de regras do Forge exposta ao LLM.

Transporte: stdio (roda como processo local do opencode/Claude Desktop) ou
http (streamable HTTP, para rodar no homelab atrás do Ingress do cluster).

Tools:
  forge_engine_status        estado da instalação, formatos, perfis de IA, bridge
  forge_card_lookup          ficha da carta no catálogo da engine
  forge_card_script          o script real da carta (como a engine implementa)
  forge_deck_check           legalidade do deck no formato pedido
  forge_deck_from_list       lista de texto -> .dck pronto para a engine
  forge_simulate_match       N partidas IA x IA entre dois decks -> win rate
  forge_game_create          partida interativa: uma cadeira e jogada por voce
  forge_game_state           estado da mesa + a pergunta pendente
  forge_game_answer          responde a pergunta (conjurar, atacar, dano)
  forge_game_advance         espera a proxima pergunta (ou o fim da partida)
  forge_game_close           encerra a partida
  forge_simulate_tournament  mesa com N decks (round-robin ou torneio suíço)
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from starlette.responses import JSONResponse

from .bridge import Bridge, BridgeError, bridge as get_bridge
from .cards import CardIndex, load_formats, list_ai_profiles
from .config import AI_PROFILES, GAME_TYPES, TOURNAMENT_TYPES, settings as default_settings
from .decks import Deck, check_deck, resolve_deck
from .installer import InstallError, ensure_installed
from .sim import SimError, run_simulation, summarize
from .session import advance as session_advance
from .session import answer as session_answer
from .session import close as session_close
from .session import create as session_create
from .session import state as session_state

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    stream=sys.stderr,
)
log = logging.getLogger("card_forge_mcp")

# O log de acesso do httpx polui o stderr do MCP (que é o que o host lê).
logging.getLogger("httpx").setLevel(logging.WARNING)

INSTRUCTIONS = """
Engine de regras de Magic: The Gathering (Card-Forge/forge) rodando local.

Diferente de um catálogo de cartas, aqui a engine EXECUTA as regras: ela roda
partidas de verdade (IA x IA), monta o tabuleiro, resolve a stack e aplica a
identidade de cor.

Use `forge_simulate_match` para medir a performance de um deck (win rate contra
outro deck) e `forge_simulate_tournament` para uma mesa com vários decks.

Para JOGAR (nao so medir): `forge_game_create` cria uma partida em que uma ou
mais cadeiras sao controladas pelo cliente (`interactive_seats`) e as outras pela
IA da engine. A engine roda a partida e, quando a cadeira remota precisa de uma
decisao, publica uma "pergunta" em `forge_game_state` (`state.question`, com `id`,
`kind` e `options`). Responda com
`forge_game_answer(session_id, question_id, choice=[...])` — os indices sao
**base 0** (0 = primeira opcao de `question.options`); em `kind="damage"`, envie
um indice por ponto de dano. Se nao responder dentro do timeout, a IA assume e o
jogo continua.

IMPORTANTE — leia antes de reportar win rate: a IA do Forge é heurística, boa com
Aggro e midrange, fraca com control e ruim com combo (documentação da própria
engine, docs/AI.md). Um win rate medido contra a IA **não** é previsão de resultado
contra um humano. Apresente sempre como "simulação da engine", nunca como
"força do deck".

`forge_deck_check` confere legalidade (tamanho, singleton, banidos, identidade de
cor). O flag `-f` da engine escolhe a *variante* de jogo, não a lista de banidos —
a checagem de banidos é feita aqui, lendo os arquivos de formato do engine.

`forge_card_script` devolve o script real que a engine usa para implementar a carta
(é o comportamento real, não o texto Oracle).
""".strip()

def _auth() -> StaticTokenVerifier | None:
    """Token Bearer do endpoint HTTP (no stdio não há rede, logo não há token)."""
    cfg = default_settings()
    token = cfg.mcp_token
    if not token:
        return None
    return StaticTokenVerifier(
        tokens={token: {"client_id": "card-forge", "scopes": ["cardforge:use"]}},
        required_scopes=["cardforge:use"],
    )


mcp = FastMCP(
    name="card-forge",
    instructions=INSTRUCTIONS,
    auth=_auth(),
)

_state: dict[str, Any] = {"index": None, "install": None}


# ----------------------------------------------------------------- infra
def _install():
    cfg = default_settings()
    if _state.get("install") is None:
        _state["install"] = ensure_installed(cfg)
    return _state["install"]


def _index() -> CardIndex:
    if _state.get("index") is None:
        _state["index"] = CardIndex.load_or_build(default_settings())
    return _state["index"]


def _formats() -> dict:
    cfg = default_settings()
    return load_formats(cfg.formats_dir)


def _check_ai(name: str | None) -> str:
    if not name:
        return ""
    if name not in AI_PROFILES:
        raise ValueError(
            f"perfil de IA desconhecido: {name}. Disponíveis: {', '.join(AI_PROFILES)}"
        )
    return name


def _deck_payload(deck: Deck) -> dict[str, Any]:
    return {
        "name": deck.name,
        "commander": deck.commander,
        "cards": {k: v for k, v in deck.entries.items()},
    }


# --------------------------------------------------------------- simulação
def _simulate_bridge(
    decks: list[Deck],
    games: int,
    fmt: str,
    ai_profiles: list[str],
    seed: int | None,
    clock_s: int,
) -> dict[str, Any]:
    br: Bridge = get_bridge()
    br.start()
    params: dict[str, Any] = {
        "decks": [_deck_payload(d) for d in decks],
        "games": games,
        "format": fmt,
        "ai_profiles": ai_profiles,
        "clock_s": clock_s,
    }
    if seed is not None:
        params["seed"] = seed
    raw = br.call("match.simulate", params, timeout=3600.0)

    players = raw.get("players", [])
    scores = raw.get("scores", {})
    results = raw.get("results", [])

    per_deck: dict[str, dict[str, Any]] = {
        d.name: {"deck": d.name, "commander": d.commander, "wins": 0, "losses": 0, "draws": 0}
        for d in decks
    }
    details: list[dict[str, Any]] = []
    for g in results:
        winner = g.get("winner")
        detail = {
            "game": g.get("game"),
            "winner": winner,
            "result": g.get("result"),
            "turns": g.get("turns"),
            "timed_out": g.get("timed_out"),
        }
        if winner:
            for deck in decks:
                if winner == f"Ai({decks.index(deck) + 1})-{deck.name}":
                    per_deck[deck.name]["wins"] += 1
                    break
        else:
            if g.get("result") == "draw":
                for d in decks:
                    per_deck[d.name]["draws"] += 1
        details.append(detail)

    # losses = quem não ganhou e não empatou
    for deck in decks:
        others = [d for d in decks if d.name != deck.name]
        wins = per_deck[deck.name]["wins"]
        draws = per_deck[deck.name]["draws"]
        per_deck[deck.name]["losses"] = max(0, games - wins - draws)

    total = len(results) or games
    for deck in decks:
        per_deck[deck.name]["games"] = total
        per_deck[deck.name]["win_rate"] = round(per_deck[deck.name]["wins"] / total * 100, 1)
        turns = [d["turns"] for d in details if d.get("turns")]
        per_deck[deck.name]["avg_turns"] = round(sum(turns) / len(turns), 1) if turns else None

    return {
        "backend": "bridge",
        "games": total,
        "decks": list(per_deck.values()),
        "games_detail": details,
        "elapsed_s": round(raw.get("elapsed_ms", 0) / 1000, 2),
    }


def _simulate_cli(
    decks: list[Deck],
    games: int,
    fmt: str,
    ai_profiles: list[str],
    seed: int | None,
    clock_s: int,
) -> dict[str, Any]:
    cfg = default_settings()
    work = cfg.work_dir / "sim"
    result = run_simulation(
        decks,
        cfg,
        jar=cfg.jar_path,
        deck_dir=work,
        fmt=fmt,
        games=games,
        ai_profiles=ai_profiles or None,
        seed=seed,
        clock_s=clock_s,
        quiet=True,
    )
    summary = summarize(result, decks)
    return {
        "backend": "cli",
        "games": summary["total_games"],
        "decks": summary["decks"],
        "games_detail": result.games,
        "elapsed_s": summary["elapsed_s"],
    }


def _simulate(
    decks: list[Deck],
    games: int,
    fmt: str,
    ai_profiles: list[str],
    seed: int | None,
    clock_s: int | None = None,
) -> dict[str, Any]:
    """Simula partidas, preferindo o bridge (JVM quente) e caindo para a CLI."""
    cfg = default_settings()
    clock_s = clock_s or cfg.game_clock_s
    if len(decks) < 2:
        raise ValueError("precisa de pelo menos 2 decks")

    warnings = [
        "Win rate medido pela IA heurística do Forge: boa com Aggro/midrange, "
        "fraca com control, ruim com combo (docs/AI.md da engine). "
        "Não é previsão de resultado contra humano."
    ]

    br: Bridge = get_bridge()
    try:
        if br.jar_path() is not None:
            return {**_simulate_bridge(decks, games, fmt, ai_profiles, seed, clock_s), "warnings": warnings}
    except (BridgeError, Exception) as exc:  # noqa: BLE001 - bridge é opcional
        log.warning("bridge indisponível (%s); usando CLI", exc)
        warnings.append(f"Bridge indisponível ({exc}); simulação via CLI (mais lenta).")

    return {**_simulate_cli(decks, games, fmt, ai_profiles, seed, clock_s), "warnings": warnings}


# ------------------------------------------------------------------ tools
@mcp.tool
def forge_engine_status() -> dict[str, Any]:
    """Estado da engine Card-Forge: instalação, catálogo, formatos e perfis de IA.

    Returns:
        Versão instalada, caminho, número de cartas no catálogo, formatos
        disponíveis (com banidos), perfis de IA e situation do bridge Java.
    """
    cfg = default_settings()
    try:
        install = _install()
    except InstallError as exc:
        return {"ok": False, "error": str(exc), "home": str(cfg.home)}

    formats = _formats()
    br = get_bridge()
    return {
        "ok": True,
        "version": install.version,
        "install_dir": str(install.install_dir),
        "built_at": install.installed_at,
        "cards_in_catalog": len(_index()),
        "formats": sorted(f.name for f in formats.values()),
        "formats_with_bans": {
            f.name: list(f.banned) for f in formats.values() if f.banned
        },
        "ai_profiles": list_ai_profiles(cfg.ai_dir) or list(AI_PROFILES),
        "game_types": list(GAME_TYPES),
        "tournament_types": list(TOURNAMENT_TYPES),
        "bridge": br.status(),
    }


@mcp.tool
def forge_card_lookup(name: str) -> dict[str, Any]:
    """Ficha de uma carta no catálogo da engine: implementada? tipos, mana, oracle.

    Args:
        name: Nome da carta em inglês (a engine usa o nome em inglês).

    Returns:
        Dados da carta e a flag `implemented`. Se a engine não tiver a carta,
        devolve `implemented: false`.
    """
    index = _index()
    card = index.get(name)
    if card is None:
        matches = index.search(name, limit=5)
        return {
            "found": False,
            "implemented": False,
            "query": name,
            "did_you_mean": [c.name for c in matches],
        }

    payload = card.as_dict()
    payload.update({"found": True, "implemented": True, "query": name})
    return payload


@mcp.tool
def forge_card_script(name: str) -> dict[str, Any]:
    """O script real da carta: como a engine implementa o comportamento dela.

    Args:
        name: Nome da carta em inglês.

    Returns:
        O texto do script da engine (`Name:`, `ManaCost:`, `Types:`, `Oracle:`,
        e as habilidades `S:`/`T:`/`A:`). É o comportamento efetivamente
        simulado — não o texto Oracle.
    """
    index = _index()
    script = index.script_text(name)
    if script is None:
        matches = index.search(name, limit=5)
        return {
            "found": False,
            "query": name,
            "did_you_mean": [c.name for c in matches],
        }
    card = index.get(name)
    return {
        "found": True,
        "query": name,
        "name": card.name if card else name,
        "script": script,
    }


@mcp.tool
def forge_deck_check(deck: str, format: str = "Commander") -> dict[str, Any]:
    """Checa a legalidade de um deck no formato pedido.

    Args:
        deck: Caminho de uma lista `.txt` (formato "1 Nome da carta"), de uma
            pasta no formato mtx32decks, de um `.dck`, ou a lista em texto.
        format: "Commander" (padrão) ou outro formato do engine.

    Returns:
        Lista de problemas (tamanho, singleton, banidos, identidade de cor) e
        a lista de cartas que a engine não conhece. Quando o bridge está no ar,
        inclui também o veredito cru da engine em `engine_conformance`.
    """
    cfg = default_settings()
    formats = _formats()
    fmt_def = formats.get(format.lower())
    banned = fmt_def.banned if fmt_def else ()
    index = _index()
    resolved = resolve_deck(deck)
    result = check_deck(resolved, index=index, banned=banned, format_name=format)
    result["source"] = deck
    result["banned_list_size"] = len(banned)
    if not fmt_def:
        result["note"] = (
            f"formato '{format}' não encontrado em res/formats; "
            "aplicadas só as regras estruturais."
        )

    # Veredito da própria engine, quando dá para consultá-la.
    br = get_bridge()
    if br.jar_path() is not None:
        try:
            br.start()
            engine = br.call(
                "deck.conformance",
                {
                    "name": resolved.name,
                    "commander": resolved.commander,
                    "cards": resolved.entries,
                    "format": format,
                },
                timeout=120.0,
            )
            result["engine_conformance"] = {
                "legal": engine.get("legal"),
                "problems": engine.get("problems", []),
                "note": (
                    "A engine conta a cor das terras básicas na identidade de cor e "
                    "pode marcar o deck como ilegal por causa de terras básicas "
                    "estrangeiras — a regra oficial de Commander não restringe isso."
                ),
            }
        except Exception as exc:  # noqa: BLE001 - o bridge é opcional
            result["engine_conformance"] = {"error": str(exc)}

    return result


@mcp.tool
def forge_deck_from_list(lines: str, name: str = "Deck") -> dict[str, Any]:
    """Converte uma lista de texto no formato ".dck" que a engine lê.

    Args:
        lines: Lista no formato "1 Nome da carta" (uma carta por linha).
            A primeira carta da lista vira o comandante.
        name: Nome do deck.

    Returns:
        O caminho do arquivo .dck gerado e o resumo do deck.
    """
    cfg = default_settings()
    deck = Deck.from_list(lines, name=name)
    out = cfg.work_dir / "decks"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name.replace('/', '-').replace(' ', '-')[:60]}.dck"
    deck.write_dck(path)
    return {"path": str(path), **deck.as_dict()}


@mcp.tool
def forge_simulate_match(
    deck_a: str,
    deck_b: str,
    games: int = 10,
    format: str = "Commander",
    ai_a: str = "Default",
    ai_b: str = "Hard",
    seed: int | None = None,
    clock_s: int = 120,
) -> dict[str, Any]:
    """Simula N partidas IA x IA entre dois decks e mede a performance.

    Args:
        deck_a: Primeiro deck (lista .txt, pasta, .dck ou texto).
        deck_b: Segundo deck.
        games: Número de partidas (padrão 10).
        format: Variante de jogo da engine (padrão "Commander").
        ai_a: Perfil de IA do deck_a ("Default", "Hard", "Hardest", ...).
        ai_b: Perfil de IA do deck_b.
        seed: Semente do RNG (mesma semente = mesmo resultado).
        clock_s: Segundos antes de a partida ser declarada empate.

    Returns:
        Win rate de cada deck, número de vitórias/derrotas/empates, turnos médios
        e o aviso de que a IA é heurística.
    """
    a = resolve_deck(deck_a, "Deck A")
    b = resolve_deck(deck_b, "Deck B")
    profiles = [_check_ai(ai_a), _check_ai(ai_b)]
    result = _simulate([a, b], games, format, profiles, seed, clock_s)
    result["matchup"] = {"a": a.name, "b": b.name, "ai": profiles}
    result["format"] = format
    return result


@mcp.tool
def forge_simulate_tournament(
    decks: list[str],
    games_per_pair: int = 5,
    format: str = "Commander",
    ai_profiles: list[str] | None = None,
    seed: int | None = None,
    clock_s: int = 120,
) -> dict[str, Any]:
    """Mesa com vários decks: round-robin (cada par se enfrenta N vezes).

    Args:
        decks: Lista de decks (listas .txt, pastas, .dck ou texto).
        games_per_pair: Partidas por par (padrão 5).
        format: Variante de jogo da engine (padrão "Commander").
        ai_profiles: Perfil de IA por deck. Se omitido, todos usam "Default".
        seed: Semente do RNG.
        clock_s: Segundos antes de a partida ser declarada empate.

    Returns:
        Classificação com win rate, vitórias, empates e a matriz de confrontos.
    """
    if len(decks) < 2:
        raise ValueError("precisa de pelo menos 2 decks")
    resolved = [resolve_deck(d, f"Deck {i + 1}") for i, d in enumerate(decks)]

    if ai_profiles:
        profiles = [_check_ai(p) for p in ai_profiles]
    else:
        profiles = ["Default"] * len(resolved)
    while len(profiles) < len(resolved):
        profiles.append(profiles[-1])

    started = time.monotonic()
    table: dict[str, dict[str, Any]] = {
        d.name: {
            "deck": d.name,
            "commander": d.commander,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "games": 0,
        }
        for d in resolved
    }
    head_to_head: list[dict[str, Any]] = []

    for i in range(len(resolved)):
        for j in range(i + 1, len(resolved)):
            a, b = resolved[i], resolved[j]
            base_seed = (seed + i * 1000 + j) if seed is not None else None
            res = _simulate(
                [a, b],
                games_per_pair,
                format,
                [profiles[i], profiles[j]],
                base_seed,
                clock_s,
            )
            for entry in res["decks"]:
                agg = table[entry["deck"]]
                agg["wins"] += entry["wins"]
                agg["losses"] += entry["losses"]
                agg["draws"] += entry["draws"]
                agg["games"] += entry["games"]
                if entry.get("avg_turns"):
                    agg.setdefault("_turns", []).append(entry["avg_turns"])
            head_to_head.append(
                {
                    "a": a.name,
                    "b": b.name,
                    "a_wins": next(e["wins"] for e in res["decks"] if e["deck"] == a.name),
                    "b_wins": next(e["wins"] for e in res["decks"] if e["deck"] == b.name),
                    "games": games_per_pair,
                }
            )

    standings = []
    for row in table.values():
        games = row["games"] or 1
        row["win_rate"] = round(row["wins"] / games * 100, 1)
        turns = row.pop("_turns", [])
        row["avg_turns"] = round(sum(turns) / len(turns), 1) if turns else None
        standings.append(row)
    standings.sort(key=lambda r: (-r["win_rate"], -r["wins"], r["deck"]))

    return {
        "ok": True,
        "format": format,
        "games_per_pair": games_per_pair,
        "total_games": sum(r["games"] for r in standings),
        "standings": standings,
        "head_to_head": head_to_head,
        "elapsed_s": round(time.monotonic() - started, 2),
        "warnings": [
            "Win rate medido pela IA heurística do Forge: boa com Aggro/midrange, "
            "fraca com control, ruim com combo (docs/AI.md da engine). "
            "Não é previsão de resultado contra humano."
        ],
    }


# ------------------------------------------------------- partidas interativas
@mcp.tool
def forge_game_create(
    decks: list[str],
    format: str = "Commander",
    interactive_seats: list[int] | None = None,
    interactive_seat: int = 0,
    ai_profiles: list[str] | None = None,
    clock_s: int = 120,
    answer_timeout_s: int = 60,
) -> dict[str, Any]:
    """Cria uma partida interativa: as cadeiras indicadas são jogadas por você.

    Args:
        decks: Lista de decks (listas `.txt`, pastas, `.dck` ou texto).
        format: Variante de jogo da engine (padrão "Commander").
        interactive_seats: Índices das cadeiras controladas por você. Com todas
            as cadeiras aqui, a mesa é uma mesa de agentes (ninguém joga com a
            IA da engine, então a comparação é justa).
        interactive_seat: Cadeira controlada por você (usada se
            `interactive_seats` ficar vazio).
        ai_profiles: Perfil de IA por cadeira (as interativas ignoram).
        clock_s: Segundos antes de a partida ser declarada empate.
        answer_timeout_s: Segundos que a engine espera por sua resposta antes de
            a IA assumir a decisão (o jogo nunca trava por falta de resposta).

    Returns:
        `session_id` (use nas demais tools) e o estado inicial da mesa.
    """
    if len(decks) < 2:
        raise ValueError("precisa de pelo menos 2 decks")
    resolved = [resolve_deck(d, f"Deck {i + 1}") for i, d in enumerate(decks)]
    profiles = list(ai_profiles or [])
    while len(profiles) < len(resolved):
        profiles.append("Default")
    return session_create(
        resolved,
        interactive_seats=interactive_seats,
        interactive_seat=interactive_seat,
        fmt=format,
        ai_profiles=profiles,
        clock_s=clock_s,
        answer_timeout_s=answer_timeout_s,
    )


@mcp.tool
def forge_game_state(session_id: str) -> dict[str, Any]:
    """Estado da partida interativa: mesa, fase, vida e a pergunta pendente.

    Args:
        session_id: Id devolvido por `forge_game_create`.

    Returns:
        O estado: `seats` (vida, mão, permanentes), `turn`, `phase`,
        `question` (a decisão que o motor está esperando de você, com as
        opções e o `id` para responder) e `log_tail`.
    """
    return session_state(session_id)


@mcp.tool
def forge_game_answer(
    session_id: str,
    question_id: int,
    choice: list[int] | None = None,
    value: int | None = None,
    text: str | None = None,
) -> dict[str, Any]:
    """Responde a pergunta pendente da cadeira interativa.

    Args:
        session_id: Id da partida.
        question_id: Id da pergunta (vem em `state.question.id`).
        choice: Índices das opções escolhidas, **base 0** (0 = primeira opção
            de `question.options`). Pode repetir, ex.: um índice por ponto de
            dano em `kind="damage"`.
        value: Valor numérico, quando a pergunta pedir um número.
        text: Resposta em texto, quando a pergunta pedir um nome/tipo.

    Returns:
        Confirmação. Depois chame `forge_game_state` ou `forge_game_advance`.
    """
    return session_answer(session_id, question_id, choice=choice, value=value, text=text)


@mcp.tool
def forge_game_advance(session_id: str, wait_s: float = 30.0) -> dict[str, Any]:
    """Espera a próxima pergunta da cadeira interativa (ou o fim da partida).

    Args:
        session_id: Id da partida.
        wait_s: Segundos máximos de espera.

    Returns:
        O estado atualizado e `has_question` (se há pergunta esperando resposta).
    """
    return session_advance(session_id, wait_s)


@mcp.tool
def forge_game_close(session_id: str) -> dict[str, Any]:
    """Encerra a partida interativa e libera a thread da engine."""
    return session_close(session_id)


# ------------------------------------------------------------------- main
@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(request) -> JSONResponse:
    """Health check do servidor — sem autenticação (usado pelos probes do k8s)."""
    cfg = default_settings()
    install = _state.get("install")
    br: Bridge = get_bridge()
    return JSONResponse(
        {
            "status": "ok",
            "service": "card-forge",
            "version": cfg.version,
            "install_dir": str(cfg.install_dir),
            "installed": install is not None,
            "bridge_jar": str(br.jar_path()) if br.jar_path() else None,
            "bridge_running": br.running(),
        }
    )


def main() -> None:
    cfg = default_settings()
    cfg.ensure_dirs()
    if cfg.mcp_transport == "stdio":
        mcp.run(transport="stdio")
        return
    if not cfg.mcp_token:
        log.warning(
            "MCP_TOKEN não configurado: o endpoint HTTP fica ABERTO (sem token). "
            "Defina MCP_TOKEN antes de expor o servidor."
        )
    log.info(
        "card-forge no ar | path=%s | hosts=%s | install=%s | java=%s",
        cfg.mcp_path,
        cfg.allowed_hosts,
        cfg.install_dir,
        cfg.java,
    )
    mcp.run(
        transport="http",
        host=cfg.mcp_host,
        port=cfg.mcp_port,
        path=cfg.mcp_path,
        allowed_hosts=cfg.allowed_hosts,
        allowed_origins=cfg.allowed_hosts,
        log_level=os.environ.get("LOG_LEVEL", "info").lower(),
    )


if __name__ == "__main__":
    main()
