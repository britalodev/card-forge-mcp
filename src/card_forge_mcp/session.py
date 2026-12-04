"""Partidas interativas: uma cadeira controlada pelo cliente, o resto pela IA.

A engine (bridge Java) roda a partida numa thread propria. Quando a cadeira
interativa precisa de uma decisao, a engine publica uma "pergunta" e espera a
resposta do cliente. O protocolo e de pergunta/resposta por id:

    session.state    -> devolve o estado + a pergunta pendente (com id)
    session.answer   -> responde por id
    session.advance  -> espera a proxima pergunta

Se o cliente nao responder dentro do timeout, a IA assume a decisao e o jogo
continua -- a sessao nunca trava por causa do cliente.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from .bridge import Bridge, BridgeError, bridge as get_bridge
from .decks import Deck

log = logging.getLogger("card_forge.session")


def _deck_payload(deck: Deck) -> dict[str, Any]:
    return {
        "name": deck.name,
        "commander": deck.commander,
        "cards": {k: v for k, v in deck.entries.items()},
    }


def _bridge() -> Bridge:
    br = get_bridge()
    br.start()
    return br


def create(
    decks: list[Deck],
    *,
    interactive_seats: list[int] | None = None,
    interactive_seat: int = 0,
    fmt: str = "Commander",
    ai_profiles: list[str] | None = None,
    clock_s: int = 120,
    answer_timeout_s: int = 60,
) -> dict[str, Any]:
    """Cria a partida e começa a rodar (a thread da engine assume sozinha).

    ``interactive_seats`` lista as cadeiras controladas pelo cliente (varias
    cadeiras = uma mesa inteira de agentes). Se ficar vazio, usa
    ``interactive_seat``.
    """
    if len(decks) < 2:
        raise ValueError("precisa de pelo menos 2 decks")
    seats = list(interactive_seats) if interactive_seats else [interactive_seat]
    if any(not 0 <= s < len(decks) for s in seats):
        raise ValueError("interactive_seats fora de faixa")
    profiles = list(ai_profiles or [])
    while len(profiles) < len(decks):
        profiles.append("Default")

    br = _bridge()
    raw = br.call(
        "session.create",
        {
            "decks": [_deck_payload(d) for d in decks],
            "format": fmt,
            "interactive_seats": seats,
            "ai_profiles": profiles,
            "clock_s": clock_s,
            "answer_timeout_s": answer_timeout_s,
        },
        timeout=300.0,
    )
    return raw


def state(session_id: str) -> dict[str, Any]:
    br = _bridge()
    return br.call("session.state", {"session_id": session_id}, timeout=120.0)


def answer(
    session_id: str,
    question_id: int,
    choice: list[int] | None = None,
    value: int | None = None,
    text: str | None = None,
) -> dict[str, Any]:
    """Responde a pergunta pendente.

    ``choice`` traz os indices das opcoes escolhidas, **base 0** (0 = primeira
    opcao de ``question.options``). Pode repetir: em ``kind="damage"`` o
    cliente envia um indice por ponto de dano.
    """
    br = _bridge()
    params: dict[str, Any] = {"session_id": session_id, "question_id": question_id}
    if choice is not None:
        params["choice"] = list(choice)
    if value is not None:
        params["value"] = value
    if text is not None:
        params["text"] = text
    return br.call("session.answer", params, timeout=120.0)


def advance(session_id: str, wait_s: float = 30.0) -> dict[str, Any]:
    """Espera a proxima pergunta (ou o fim da partida)."""
    br = _bridge()
    return br.call(
        "session.advance",
        {"session_id": session_id, "wait_s": int(wait_s)},
        timeout=max(60.0, wait_s + 60.0),
    )


def close(session_id: str) -> dict[str, Any]:
    br = _bridge()
    return br.call("session.close", {"session_id": session_id}, timeout=60.0)


def wait_for_question(session_id: str, wait_s: float = 60.0, poll_s: float = 0.25) -> dict[str, Any] | None:
    """Conveniencia: espera ate haver pergunta pendente. Devolve a pergunta."""
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        raw = state(session_id)
        st = raw.get("state", {})
        q = st.get("question")
        if q:
            return q
        if st.get("status") != "running":
            return None
        time.sleep(poll_s)
    return None
