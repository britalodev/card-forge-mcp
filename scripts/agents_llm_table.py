"""Mesa de 4 agentes LLM: cada cadeira e dirigida por um agente que decide
com um LLM, olhando o estado do jogo.

Para cada partida:
  1. cria a sessao com TODAS as cadeiras interativas (ninguem joga com a IA
     da engine -- a mesa e justa);
  2. sobe um processo por cadeira (`agent_llm.py`), que espera a pergunta
     da SUA cadeira e responde;
  3. acompanha ate o fim e imprime o resultado.

    python scripts/agents_llm_table.py --mesa vren
    python scripts/agents_llm_table.py --mesa vren --games 3

Cada agente tem sua propria sessao na API do opencode, entao as conversas
nao se misturam.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents_table import AGENTES, MESAS  # noqa: E402
from card_forge_mcp.decks import resolve_deck  # noqa: E402
from card_forge_mcp.session import close, create, state  # noqa: E402

PY = sys.executable
AGENTE = str(Path(__file__).resolve().parent / "agent_llm.py")
DECK_ROOT = Path(r"C:\mtg32decks")
TMP = Path(r"C:\Users\Italo\AppData\Local\Temp\opencode")


def jogar_partida(
    nomes: list[str], decks: list[Any], clock: int, timeout_s: int
) -> dict[str, int]:
    """Joga uma partida com um agente LLM por cadeira."""
    s = create(
        decks,
        interactive_seats=list(range(len(decks))),
        fmt="Commander",
        clock_s=clock,
        answer_timeout_s=90,
    )
    sid = s["session_id"]
    print(f"\nsessao {sid} -- {len(nomes)} agentes LLM, todas as cadeiras interativas")

    procs: list[tuple[str, Path, Any]] = []
    for seat, nome in enumerate(nomes):
        log = TMP / f"agente_{nome}.log"
        if log.exists():
            log.unlink()
        p = subprocess.Popen(
            [
                PY,
                "-u",
                AGENTE,
                "--session",
                sid,
                "--seat",
                str(seat),
                "--nome",
                nome,
                "--log",
                str(log),
                "--max-decisoes",
                "1200",
            ]
        )
        procs.append((nome, log, p))
        print(f"  seat{seat} {nome} (PID {p.pid})")

    inicio = time.monotonic()
    resultado: dict[str, Any] = {}
    try:
        while time.monotonic() - inicio < timeout_s:
            time.sleep(5)
            st = state(sid)
            if not st.get("ok"):
                break
            est = st.get("state") or {}
            if est.get("status") != "running":
                resultado = est.get("result") or {}
                break
            # se um agente morreu, os outros param de ter pergunta -> encerra
            if all(p.poll() is not None for _, _, p in procs):
                break
    finally:
        for _, _, p in procs:
            if p.poll() is None:
                p.terminate()
        for _, _, p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()

    print("\n--- decisoes por agente ---")
    for nome, log, _ in procs:
        if log.exists():
            linhas = log.read_text(encoding="utf-8").splitlines()
            decisoes = [x for x in linhas if "decisao " in x]
            print(f"  {nome}: {len(decisoes)} decisoes")
            for x in decisoes[-4:]:
                print(f"      {x}")

    st = state(sid)
    est = st.get("state") or {}
    print(f"\n=== resultado ({est.get('status')}, turno {est.get('turn')}) ===")
    print(f"resultado: {est.get('result')}")
    vencedor = (est.get("result") or {}).get("winner")
    for x in est.get("seats", []):
        nome = next((n for n in nomes if n.lower() in str(x.get("name")).lower()), "?")
        marca = " <-- VENCEDOR" if x.get("name") == vencedor else ""
        if x.get("in_game") is False:
            marca += " [derrotado]"
        print(
            f"  seat{x.get('seat')} {nome:<8} vida={x.get('life'):<4} "
            f"permanentes={len(x.get('battlefield') or []):<3}{marca}"
        )
    try:
        close(sid)
    except Exception:  # noqa: BLE001
        pass
    venceu = next((n for n in nomes if n.lower() in str(vencedor).lower()), None)
    return {venceu: 1} if venceu else {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesa", choices=sorted(MESAS), default="vren")
    ap.add_argument("--decks", nargs="+", help="agentes (sobrescreve --mesa)")
    ap.add_argument("--games", type=int, default=1)
    ap.add_argument("--clock", type=int, default=1200)
    ap.add_argument("--timeout", type=int, default=3600, help="segundos por partida")
    args = ap.parse_args()

    nomes = args.decks or MESAS[args.mesa]
    desconhecidos = [n for n in nomes if n not in AGENTES]
    if desconhecidos:
        print(f"agentes desconhecidos: {desconhecidos}", file=sys.stderr)
        return 2
    decks = [resolve_deck(str(DECK_ROOT / AGENTES[n][0])) for n in nomes]

    print(f"mesa '{args.mesa}': {', '.join(f'{n} [{AGENTES[n][1]}]' for n in nomes)}")
    for nome, d in zip(nomes, decks):
        print(f"  {nome:<8} {d.commander} ({d.total_count} cartas)")

    placar: dict[str, int] = {n: 0 for n in nomes}
    for g in range(1, args.games + 1):
        if args.games > 1:
            print(f"\n{'=' * 70}\nPARTIDA {g}/{args.games}\n{'=' * 70}")
        for agente, v in jogar_partida(nomes, decks, args.clock, args.timeout).items():
            placar[agente] = placar.get(agente, 0) + v
    if args.games > 1:
        print(f"\n{'=' * 70}\nPLACAR ({args.games} partidas)\n{'=' * 70}")
        for n, v in sorted(placar.items(), key=lambda kv: -kv[1]):
            print(f"  {n:<8} [{AGENTES[n][1]:<8}] {v} vitoria(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
