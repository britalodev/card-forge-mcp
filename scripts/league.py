"""Liga dos 32 decks: cada deck joga N partidas contra adversarios rotativos.

Metodologia: o deck i joga contra os decks (i+1), (i+8), (i+16) mod N — assim cada
deck enfrenta 3 adversarios diferentes e o total de partidas fica em 3N (96 com 32 decks).

Usa o bridge (JVM quente) para nao pagar boot a cada partida.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# heap enxuto por padrao (ver round_robin.py)
os.environ.setdefault("CARDFORGE_JAVA_OPTS", "-Xmx700m -XX:MaxMetaspaceSize=320m")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from card_forge_mcp.bridge import bridge  # noqa: E402
from card_forge_mcp.decks import load_deck_folder  # noqa: E402

ROOT = Path(r"C:\mtg32decks")
OUT = Path(__file__).resolve().parents[1] / "liga_result.json"


def main() -> int:
    games_per_deck = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    decks = []
    for folder in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        deck = load_deck_folder(folder)
        decks.append(deck)
    print(f"{len(decks)} decks na liga, {games_per_deck} partidas cada\n")

    br = bridge()
    br.start()
    print(f"bridge pronto ({br.status()['cards_loaded']} cartas)\n")

    n = len(decks)
    offsets = [1, 8, 16]
    placar = {d.name: {"vitorias": 0, "derrotas": 0, "empates": 0, "jogos": 0, "turnos": []} for d in decks}
    confrontos: list[dict] = []
    started = time.monotonic()

    for i, deck in enumerate(decks):
        for k, off in enumerate(offsets[:games_per_deck]):
            j = (i + off) % n
            if j == i:
                continue
            opp = decks[j]
            res = br.call_resilient(
                "match.simulate",
                {
                    "decks": [
                        {"name": deck.name, "commander": deck.commander, "cards": deck.entries},
                        {"name": opp.name, "commander": opp.commander, "cards": opp.entries},
                    ],
                    "games": 1,
                    "format": "Commander",
                    "ai_profiles": ["Default", "Default"],
                    "clock_s": 120,
                },
                timeout=600.0,
            )
            r = res.get("results", [{}])[0]
            winner = r.get("winner")
            turno = r.get("turns")
            if winner is None:
                placar[deck.name]["empates"] += 1
                placar[opp.name]["empates"] += 1
            else:
                if deck.name in (winner or ""):
                    placar[deck.name]["vitorias"] += 1
                    placar[opp.name]["derrotas"] += 1
                else:
                    placar[opp.name]["vitorias"] += 1
                    placar[deck.name]["derrotas"] += 1
            placar[deck.name]["jogos"] += 1
            placar[opp.name]["jogos"] += 1
            if turno:
                placar[deck.name]["turnos"].append(turno)
                placar[opp.name]["turnos"].append(turno)
            confrontos.append(
                {
                    "a": deck.name,
                    "b": opp.name,
                    "vencedor": winner,
                    "turnos": turno,
                    "resultado": r.get("result"),
                }
            )
            # grava parcial a cada partida: se o processo cair, o resultado ate aqui
            # nao se perde
            OUT.write_text(
                json.dumps(
                    {"confrontos": confrontos, "elapsed_s": round(time.monotonic() - started, 1)},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(
                f"[{len(confrontos):3}/{n * games_per_deck}] {deck.commander[:26]:28} vs "
                f"{opp.commander[:26]:28} -> {r.get('result')} ({turno} turnos)"
            )

    elapsed = time.monotonic() - started
    tabela = []
    for nome, s in placar.items():
        tabela.append(
            {
                "deck": nome,
                "vitorias": s["vitorias"],
                "derrotas": s["derrotas"],
                "empates": s["empates"],
                "jogos": s["jogos"],
                "win_rate": round(s["vitorias"] / s["jogos"] * 100, 1) if s["jogos"] else 0,
                "turnos_medios": round(sum(s["turnos"]) / len(s["turnos"]), 1) if s["turnos"] else None,
            }
        )
    tabela.sort(key=lambda r: (-r["win_rate"], -r["vitorias"], r["deck"]))

    OUT.write_text(
        json.dumps(
            {"tabela": tabela, "confrontos": confrontos, "elapsed_s": round(elapsed, 1)},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\n=== CLASSIFICACAO ({len(confrontos)} partidas, {elapsed:.0f}s) ===")
    for i, r in enumerate(tabela, 1):
        print(
            f"{i:>3}. {r['deck'][:44]:46} V{r['vitorias']:>2} D{r['derrotas']:>2} E{r['empates']:>2} "
            f"J{r['jogos']:>3}  {r['win_rate']:>5}%  turnos {r['turnos_medios']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
