"""Teste de fumaça do card-forge-mcp: prove que a engine roda partidas de verdade.

    python scripts/smoke_test.py --url http://mcp-cardforge.britalodev.com/mcp --token TOKEN

Faz o caminho completo: lista as tools, checa a engine, monta um deck, valida a
legalidade e simula uma partida IA x IA.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from fastmcp import Client

# Deck mínimo de teste: 1 comandante + 99 cartas (terras basic + uma criatura
# barata). Não é um deck de verdade — o objetivo é a engine rodar uma partida.
DECK = """1 Kenrith, the Returned King
89 Forest
10 Scute the Swarm"""


def _unwrap(payload) -> dict:
    """O FastMCP embrulha o resultado em {"result": ...}."""
    if isinstance(payload, dict) and "result" in payload:
        return payload["result"]
    return payload if isinstance(payload, dict) else {"value": payload}


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="URL do endpoint MCP")
    ap.add_argument("--token", required=True, help="Token Bearer")
    ap.add_argument("--games", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=900.0)
    args = ap.parse_args()

    async with Client(args.url, auth=args.token) as client:
        tools = await client.list_tools()
        print(f"tools: {sorted(t.name for t in tools)}\n")

        status = _unwrap((await client.call_tool("forge_engine_status", {})).structured_content)
        print(
            "engine: "
            + json.dumps(
                {
                    k: status.get(k)
                    for k in ("ok", "version", "cards_in_catalog", "bridge_running")
                },
                ensure_ascii=False,
            )
        )
        if not status.get("ok"):
            print("engine nao esta pronta", file=sys.stderr)
            return 1

        made = _unwrap(
            (await client.call_tool("forge_deck_from_list", {"lines": DECK, "name": "Smoke"})).structured_content
        )
        dck = made.get("path") or made.get("dck_path") or made.get("file")
        print(f"deck: {made.get('total_count')} cartas -> {dck}")

        check = _unwrap(
            (await client.call_tool("forge_deck_check", {"deck": dck, "format": "Commander"})).structured_content
        )
        print(f"deck_check: {json.dumps(check, ensure_ascii=False)[:300]}\n")

        print(f"simulando {args.games} jogo(s) (pode demorar ~1 min)...")
        sim = _unwrap(
            (
                await client.call_tool(
                    "forge_simulate_match",
                    {"deck_a": dck, "deck_b": dck, "games": args.games, "format": "Commander"},
                )
            ).structured_content
        )
        print("sim: " + json.dumps(sim, ensure_ascii=False)[:1200])
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
