"""Mesa de teste: N decks do mtx32decks em round-robin na engine Card-Forge.

Uso:
    python scripts/table_report.py [--games 5] [--format Commander]
                                   [--decks "pasta1;pasta2;..."]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from card_forge_mcp.decks import resolve_deck  # noqa: E402
from card_forge_mcp.server import forge_deck_check, forge_simulate_tournament  # noqa: E402

DEFAULT_DECKS = [
    r"C:\mtg32decks\Obosh, the Preypiercer - Rakdos Commander 10",
    r"C:\mtg32decks\Anafenza, the Foremost - Abzan Commander 10",
    r"C:\mtg32decks\Narset, Jeskai Waymaster - Jeskai Commander 10",
    r"C:\mtg32decks\Yidris, Maelstrom Wielder - Four Color UBRG Commander 10",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=5, help="partidas por par")
    ap.add_argument("--format", default="Commander")
    ap.add_argument("--decks", default=None, help="pastas separadas por ';'")
    ap.add_argument("--out", default=None, help="salvar JSON do resultado")
    args = ap.parse_args()

    deck_paths = args.decks.split(";") if args.decks else DEFAULT_DECKS

    print("=" * 78)
    print("CONFERENCIA DE LEGALIDADE")
    print("=" * 78)
    legal_rows = []
    for path in deck_paths:
        deck = resolve_deck(path)
        check = forge_deck_check(path, format=args.format)
        problems = check.get("problems", [])
        engine = check.get("engine_conformance", {})
        status = "OK" if check.get("legal") else "PROBLEMAS"
        print(f"\n{deck.commander}")
        print(f"  cartas: {check['total_cards']} (main {check['main_cards']})")
        print(f"  regra oficial : {status}")
        for p in problems:
            extra = f" -> {p['cards'][:6]}" if p.get("cards") else ""
            print(f"     - {p['code']}: {p['message']}{extra}")
        if check.get("cards_not_in_engine"):
            print(f"     - cartas ausentes na engine: {check['cards_not_in_engine']}")
        if engine.get("legal") is not None:
            print(f"  veredito da engine: {'legal' if engine['legal'] else 'ilegal'}")
            for p in engine.get("problems", []):
                first = (p.get("message") or "").split("\n")[0]
                print(f"     - {p.get('code')}: {first}")
        legal_rows.append(
            {
                "commander": deck.commander,
                "cards": check["total_cards"],
                "legal": check.get("legal"),
                "problems": [p["code"] for p in problems],
                "missing": check.get("cards_not_in_engine", []),
                "engine_legal": engine.get("legal"),
            }
        )

    print()
    print("=" * 78)
    print(f"MESA {args.format.upper()}  —  round-robin, {args.games} jogos por par")
    print("=" * 78)
    result = forge_simulate_tournament(
        deck_paths,
        games_per_pair=args.games,
        format=args.format,
        ai_profiles=["Default"] * len(deck_paths),
        seed=20261203,
    )

    print(f"\nTotal de partidas: {result['total_games']}   tempo: {result['elapsed_s']}s\n")
    print(f"{'#':<3}{'deck':<48}{'V':>4}{'D':>4}{'E':>4}{'J':>5}{'win%':>8}{'turnos':>8}")
    print("-" * 92)
    for i, row in enumerate(result["standings"], 1):
        print(
            f"{i:<3}{row['deck'][:46]:<48}{row['wins']:>4}{row['losses']:>4}"
            f"{row['draws']:>4}{row['games']:>5}{row['win_rate']:>8}"
            f"{(row.get('avg_turns') or 0):>8}"
        )

    print("\nCONFRONTOS DIRETOS")
    print("-" * 92)
    for h in result["head_to_head"]:
        print(f"  {h['a'][:44]:<46} {h['a_wins']} x {h['b_wins']}  {h['b'][:40]}")

    for w in result.get("warnings", []):
        print(f"\nAVISO: {w}")

    payload = {"legalidade": legal_rows, "resultado": result}
    if args.out:
        Path(args.out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\nJSON salvo em {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
