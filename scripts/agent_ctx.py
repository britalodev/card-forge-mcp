"""Ajuda o agente LLM a decidir: le o estado da partida e devolve o contexto
da decisao pendente DA SUA CADEIRA.

Fluxo de um agente (rodando como processo proprio):

    1. `contexto(session_id, meu_seat)` -> devolve o pacote de contexto
       (minha mao, tabuleiro, vida dos adversarios, turno, fase) e o tipo
       da pergunta pendente. Se a pergunta pendente for de OUTRA cadeira,
       devolve `{"pergunta_de_outro": True}` e o agente espera.
    2. O agente LLM decide e chama `responder(session_id, question_id, choice)`.

O filtro por `seat` e o que impede dois agentes de responderem a mesma
pergunta (o motor publicaria um id consumed e o outro agente perderia a
resposta).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from card_forge_mcp.session import answer, state  # noqa: E402


def contexto(session_id: str, meu_seat: int) -> dict[str, Any]:
    """Pacote de contexto da decisao pendente da minha cadeira."""
    r = state(session_id)
    if not r.get("ok"):
        return {"erro": r.get("error", "sessao invalida")}
    est = r.get("state") or {}
    if est.get("status") != "running":
        return {"fim": True, "status": est.get("status"), "turno": est.get("turn")}

    q = est.get("question")
    if not q:
        return {"esperando": True, "turno": est.get("turn"), "fase": est.get("phase")}
    if q.get("seat") != meu_seat:
        # a pergunta e de outra cadeira: o agente deve esperar, nao responder.
        return {
            "pergunta_de_outro": True,
            "seat_da_pergunta": q.get("seat"),
            "meu_seat": meu_seat,
            "turno": est.get("turn"),
        }

    ctx: dict[str, Any] = {
        "turno": est.get("turn"),
        "fase": est.get("phase"),
        "minha_cadeira": meu_seat,
        "pergunta": {
            "id": q.get("id"),
            "kind": q.get("kind"),
            "min": q.get("min"),
            "max": q.get("max"),
            "opcoes": [
                {"indice": i, "label": o.get("label"), "owner": o.get("owner")}
                for i, o in enumerate(q.get("options") or [])
            ],
            "contexto": q.get("context") or {},
        },
        "mesa": [],
    }
    for s in est.get("seats", []):
        seat = s.get("seat")
        eu = seat == meu_seat
        ctx["mesa"].append(
            {
                "seat": seat,
                "eu": eu,
                "vida": s.get("life"),
                "em_jogo": s.get("in_game", True),
                # a mao dos adversarios nao aparece: o agente nao deve ver
                # a mao de quem nao e ele.
                "mao": (
                    [c.get("name") for c in (s.get("hand") or [])] if eu else None
                ),
                "tabuleiro": [
                    f"{c.get('name')} ({c.get('current_pt')})"
                    for c in (s.get("battlefield") or [])
                ],
            }
        )
    return ctx


def responder(session_id: str, question_id: int, choice: list[int]) -> dict[str, Any]:
    """Responde a pergunta com os indices escolhidos (base 0)."""
    r = answer(session_id, question_id, choice=choice)
    return {"ok": r.get("ok"), "erro": r.get("error")}


def main() -> int:
    if len(sys.argv) < 3:
        print("uso: contexto.py <session_id> <meu_seat> [--esperar]", file=sys.stderr)
        print("  imprime o pacote de contexto em JSON", file=sys.stderr)
        return 2
    session_id = sys.argv[1]
    meu_seat = int(sys.argv[2])
    if "--esperar" in sys.argv:
        # espera a pergunta da MINHA cadeira chegar (com timeout)
        limite = time.monotonic() + 120.0
        while time.monotonic() < limite:
            ctx = contexto(session_id, meu_seat)
            if ctx.get("pergunta") or ctx.get("fim"):
                print(json.dumps(ctx, ensure_ascii=False, indent=2))
                return 0
            time.sleep(0.15)
        print(json.dumps({"timeout": True}, ensure_ascii=False))
        return 1
    print(json.dumps(contexto(session_id, meu_seat), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
