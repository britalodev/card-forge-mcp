"""Round-robin completo: cada deck enfrenta cada um dos outros uma vez.

496 partidas com 32 decks (31 por deck). Cada deck joga sempre na mesma posicao
(vaga 1), entao nao ha vies de posicao. O metodo e o unico que permite comparar
win rate entre decks: todos enfrentam exatamente o mesmo conjunto de adversarios.

Tempo: ~3,4 s por partida com o bridge quente => ~28 minutos.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# Heap enxuto por padrao: numa maquina com RAM apertada o JVM aborta ao tentar
# commit de blocos de ~1 GB ("arquivo de paginacao muito pequeno", erro 1455).
# O deploy em container define CARDFORGE_JAVA_OPTS=-Xmx2g e nao e afetado.
os.environ.setdefault("CARDFORGE_JAVA_OPTS", "-Xmx700m -XX:MaxMetaspaceSize=320m")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from card_forge_mcp.bridge import bridge  # noqa: E402
from card_forge_mcp.decks import load_deck_folder  # noqa: E402

ROOT = Path(r"C:\mtg32decks")
OUT = Path(__file__).resolve().parents[1] / "round_robin_result.json"


def main() -> int:
    games_per_pair = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    decks = [load_deck_folder(p) for p in sorted(p for p in ROOT.iterdir() if p.is_dir())]
    n = len(decks)
    total_pairs = n * (n - 1) // 2
    print(f"{n} decks | {total_pairs} confrontos | {games_per_pair} jogo(s) por confronto\n")

    br = bridge()
    br.start()
    print(f"bridge pronto ({br.status()['cards_loaded']} cartas)\n")

    rec = {d.name: {"v": 0, "d": 0, "e": 0, "j": 0, "turnos": []} for d in decks}
    por_nome = {d.name: d for d in decks}
    confrontos: list[dict] = []
    started = time.monotonic()
    k = 0
    desde_restart = 0

    for i in range(n):
        for j in range(i + 1, n):
            a, b = decks[i], decks[j]
            for _ in range(games_per_pair):
                res = None
                # o JVM pode morrer se o sistema estiver sem commit (erro 1455);
                # nesse caso espera o sistema respirar e tenta de novo
                for tentativa in range(4):
                    try:
                        res = br.call_resilient(
                            "match.simulate",
                            {
                                "decks": [
                                    {"name": a.name, "commander": a.commander, "cards": a.entries},
                                    {"name": b.name, "commander": b.commander, "cards": b.entries},
                                ],
                                "games": 1,
                                "format": "Commander",
                                "ai_profiles": ["Default", "Default"],
                                "clock_s": 120,
                            },
                            timeout=600.0,
                        )
                        break
                    except Exception as exc:
                        print(f"  !! partida {k+1} falhou ({str(exc)[:70]}); tentativa {tentativa+1}")
                        time.sleep(20)
                        try:
                            br.start()
                        except Exception:
                            time.sleep(30)
                if res is None:
                    print(f"  !! DESISTIDO: {a.commander} vs {b.commander}")
                    continue
                r = res.get("results", [{}])[0]
                winner = r.get("winner")
                turno = r.get("turns")
                if winner is None:
                    rec[a.name]["e"] += 1
                    rec[b.name]["e"] += 1
                elif a.name in winner:
                    rec[a.name]["v"] += 1
                    rec[b.name]["d"] += 1
                else:
                    rec[b.name]["v"] += 1
                    rec[a.name]["d"] += 1
                rec[a.name]["j"] += 1
                rec[b.name]["j"] += 1
                if turno:
                    rec[a.name]["turnos"].append(turno)
                    rec[b.name]["turnos"].append(turno)
                k += 1
                desde_restart += 1
                confrontos.append(
                    {
                        "a": a.name,
                        "b": b.name,
                        "vencedor": winner,
                        "turnos": turno,
                        "resultado": r.get("result"),
                    }
                )
                # reinicia o bridge de tempos em tempos: devolve a memoria do
                # processo e evita que ele acumule estado ate o sistema travar
                if desde_restart >= 40:
                    desde_restart = 0
                    try:
                        br.stop()
                        br.start()
                    except Exception:
                        pass
            if k % 10 == 0 or k == total_pairs * games_per_pair:
                OUT.write_text(
                    json.dumps(
                        {
                            "confrontos": confrontos,
                            "elapsed_s": round(time.monotonic() - started, 1),
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                print(
                    f"[{k}/{total_pairs * games_per_pair}] {time.monotonic() - started:.0f}s "
                    f"- {a.commander[:24]} vs {b.commander[:24]} -> "
                    f"{'draw' if winner is None else 'ok'}"
                )

    elapsed = time.monotonic() - started
    tabela = []
    for nome, s in rec.items():
        tabela.append(
            {
                "deck": nome,
                "vitorias": s["v"],
                "derrotas": s["d"],
                "empates": s["e"],
                "jogos": s["j"],
                "win_rate": round(s["v"] / s["j"] * 100, 1) if s["j"] else 0,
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
    print(f"\n=== ROUND-ROBIN ({k} partidas, {elapsed:.0f}s) ===")
    for i, r in enumerate(tabela, 1):
        print(
            f"{i:>3}. {r['deck'][:44]:46} V{r['vitorias']:>2} D{r['derrotas']:>2} E{r['empates']:>2} "
            f"J{r['jogos']:>3}  {r['win_rate']:>5}%  turnos {r['turnos_medios']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
