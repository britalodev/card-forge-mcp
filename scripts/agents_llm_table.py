"""Mesa de 4 agentes LLM: cada cadeira e dirigida por um agente que decide
com um LLM, olhando o estado do jogo.

Arquitetura: UM processo, 4 "agentes" (um por cadeira). Isso e
deliberado:

  - a engine faz UMA pergunta por vez (o thread do jogo bloqueia esperando
    a resposta), entao nao ha ganho em pedir ao LLM em paralelo; e o
    provider degrada muito com chamadas simultaneas;
  - cada agente tem seu proprio historico de conversa, entao as decisoes de
    uma cadeira nao contaminam as outras.

Para cada partida:
  1. cria a sessao com TODAS as cadeiras interativas (ninguem joga com a IA
     da engine -- a mesa e justa);
  2. repete: espera a pergunta pendente, identifica a cadeira dela,
     pergunta ao LLM daquele agente e responde;
  3. acompanha ate o fim e imprime o resultado.

    python scripts/agents_llm_table.py --mesa vren
    python scripts/agents_llm_table.py --mesa vren --games 3
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent_ctx  # noqa: E402
from agent_llm import extrair_escolha, montar_prompt, sistema_para  # noqa: E402
from agents_table import AGENTES, MESAS  # noqa: E402
from card_forge_mcp.decks import resolve_deck  # noqa: E402
from card_forge_mcp.session import close, create, state  # noqa: E402
from llm_ollama import ClienteOllama, ErroLLM  # noqa: E402

DECK_ROOT = Path(r"C:\mtg32decks")


class Agente:
    """Um agente: uma cadeira, seu nome e seu historico de conversa."""

    def __init__(self, seat: int, nome: str, arquetipo: str = "") -> None:
        self.seat = seat
        self.nome = nome
        #: o arquetipo do deck vira a diretriz de estilo do prompt
        self.arquetipo = arquetipo
        self.decisoes = 0
        self.falhas = 0
        self.vazios = 0
        #: ultima troca (prompt, resposta) -- o LLM e stateless, entao
        #: a "memoria" do agente e a conversa que reenviamos a cada decisao.
        self.historico: list[str] = []

    def prompt(self, ctx: dict[str, Any]) -> str:
        base = montar_prompt(ctx, self.nome, self.arquetipo)
        if not self.historico:
            return base
        return (
            "Decisoes anteriores desta cadeira (contexto do jogo):\n"
            + "\n".join(self.historico[-6:])
            + "\n\n"
            + base
        )


def jogar_partida(
    nomes: list[str],
    decks: list[Any],
    clock: int,
    timeout_s: int,
    log: Path | None,
    partidas: list[dict[str, Any]] | None = None,
    parar_path: Path | None = None,
) -> dict[str, int]:
    """Joga uma partida com um agente LLM por cadeira."""
    s = create(
        decks,
        interactive_seats=list(range(len(decks))),
        fmt="Commander",
        clock_s=clock,
        answer_timeout_s=120,
    )
    sid = s["session_id"]
    print(f"\nsessao {sid} -- {len(nomes)} agentes LLM, todas as cadeiras interativas")

    llm = ClienteOllama()
    agentes = [Agente(i, n, AGENTES.get(n, ("", ""))[1]) for i, n in enumerate(nomes)]

    def _parar(signum, frame):  # noqa: ARG001
        # Parada limpa: a sessao e fechada no finally e o JSON do placar sai.
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _parar)
    inicio = time.monotonic()
    resultado: dict[str, Any] = {}
    try:
        while time.monotonic() - inicio < timeout_s:
            if _deve_parar(parar_path):
                print("    parada pedida: encerrando a partida")
                break
            st = state(sid)
            if not st.get("ok"):
                break
            est = st.get("state") or {}
            if est.get("status") != "running":
                resultado = est.get("result") or {}
                break
            # acha a pergunta pendente e a cadeira dona dela
            q = est.get("question")
            if not q:
                time.sleep(0.15)
                continue
            seat = q.get("seat")
            agente = next((a for a in agentes if a.seat == seat), None)
            if agente is None:
                time.sleep(0.1)
                continue

            ctx = agent_ctx.contexto(sid, seat)
            if not ctx.get("pergunta"):
                time.sleep(0.1)
                continue
            p = ctx["pergunta"]
            prompt = agente.prompt(ctx)
            escolha: list[int] | None = None
            for tokens in (2000, 4000):
                try:
                    texto = llm.perguntar(
                        prompt, sistema=sistema_para(agente.arquetipo), max_tokens=tokens
                    )
                except ErroLLM as exc:
                    agente.falhas += 1
                    print(f"    [seat{seat}] LLM falhou: {str(exc)[:120]}")
                    time.sleep(2.0)
                    break
                escolha = extrair_escolha(texto)
                if escolha is not None:
                    break
                agente.vazios += 1
                print(f"    [seat{seat}] resposta vazia (max_tokens={tokens})")
            if escolha is None:
                continue

            n_opcoes = len(p.get("opcoes") or [])
            validos = [i for i in escolha if 0 <= i < n_opcoes]
            minimo = int(p.get("min") or 0)
            maximo = p.get("max")
            if len(validos) < minimo:
                for i in range(n_opcoes):
                    if len(validos) >= minimo:
                        break
                    if i not in validos:
                        validos.append(i)
            if maximo is not None:
                validos = validos[: int(maximo)]
            agent_ctx.responder(sid, int(p["id"]), validos)
            agente.decisoes += 1
            rotulos = [
                str((p.get("opcoes") or [])[i].get("label")) for i in validos[:3] if i < n_opcoes
            ]
            linha = (
                f"[seat{seat}] {agente.nome} {agente.decisoes}: {p.get('kind')} "
                f"id={p.get('id')} -> {validos} {rotulos}"
            )
            print("    " + linha)
            if log:
                with open(log, "a", encoding="utf-8") as fh:
                    fh.write(linha + "\n")
            # historico curto: o que foi pedido e o que foi escolhido
            agente.historico.append(
                f"  {p.get('kind')}: {rotulos[:2]} -> escolhido {validos}"
            )
        est_final = (state(sid).get("state") or {})
    finally:
        try:
            close(sid)
        except Exception:  # noqa: BLE001
            pass
        if partidas is not None:
            partidas.append({"partida": len(partidas) + 1, "interrompida": True})

    print("\n--- decisoes por agente ---")
    for a in agentes:
        print(
            f"  {a.nome:<8} seat{a.seat}: {a.decisoes} decisoes, "
            f"{a.vazios} respostas vazias, {a.falhas} falhas de rede"
        )
    print("\n=== resultado ===")
    print(f"resultado: {resultado}")
    vencedor = resultado.get("winner")
    for x in (est_final.get("seats") or []):
        nome = next((n for n in nomes if n.lower() in str(x.get("name")).lower()), "?")
        marca = " <-- VENCEDOR" if x.get("name") == vencedor else ""
        if x.get("in_game") is False:
            marca += " [derrotado]"
        print(
            f"  seat{x.get('seat')} {nome:<8} vida={x.get('life'):<4} "
            f"permanentes={len(x.get('battlefield') or []):<3}{marca}"
        )
    if vencedor:
        for x in (est_final.get("seats") or []):
            if x.get("name") == vencedor:
                pers = sorted(
                    f"{c.get('name')} ({c.get('current_pt')})"
                    for c in (x.get("battlefield") or [])
                )
                print(f"\n  tabuleiro do vencedor ({len(pers)}):")
                for pp in pers:
                    print(f"    - {pp}")
    venceu = next((n for n in nomes if n.lower() in str(vencedor).lower()), None)
    return {venceu: 1} if venceu else {}


def _deve_parar(caminho: Path | None) -> bool:
    """Alguem pediu a parada? (o arquivo existe = parar)"""
    if caminho is None:
        return False
    return caminho.exists()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesa", choices=sorted(MESAS), default="vren")
    ap.add_argument("--decks", nargs="+", help="agentes (sobrescreve --mesa)")
    ap.add_argument("--games", type=int, default=1)
    ap.add_argument("--clock", type=int, default=1200)
    ap.add_argument("--timeout", type=int, default=3600, help="segundos por partida")
    ap.add_argument("--log", default="")
    ap.add_argument("--json-saida", default="", help="grava o placar em JSON")
    ap.add_argument("--estado", default="", help="grava o estado da mesa (com PID)")
    args = ap.parse_args()

    def _sair(*_a):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _sair)

    # Arquivo de PARADA: o run_mesa.py --stop cria este arquivo; o loop
    # do jogo ve e sai (nao depende de sinal, que so chega entre chamadas).
    parar_path = Path(str(args.estado) + ".parar") if args.estado else None
    if parar_path and parar_path.exists():
        parar_path.unlink(missing_ok=True)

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
    partidas: list[dict[str, Any]] = []
    interrompida = False
    try:
        for g in range(1, args.games + 1):
            if args.games > 1:
                print(f"\n{'=' * 70}\nPARTIDA {g}/{args.games}\n{'=' * 70}")
            antes = dict(placar)
            for agente, v in jogar_partida(
                nomes, decks, args.clock, args.timeout, Path(args.log) if args.log else None,
                partidas, parar_path,
            ).items():
                placar[agente] = placar.get(agente, 0) + v
            partidas.append(
                {
                    "partida": g,
                    "placar_acumulado": dict(placar),
                    "ganhou_nesta": sorted(
                        a for a in nomes if placar.get(a, 0) > antes.get(a, 0)
                    ),
                }
            )
    except KeyboardInterrupt:
        interrompida = True
        print("\ninterrompido a pedido")
    finally:
        # grava o estado SEMPRE (fim normal ou parada): e o que o
        # run_mesa.py --status / --stop leem.
        if args.estado:
            est = Path(args.estado)
            try:
                dados = json.loads(est.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                dados = {}
            dados["estado"] = (
                "interrompida"
                if interrompida or _deve_parar(parar_path)
                else "terminado"
            )
            dados["fim"] = time.time()
            dados["placar"] = placar
            dados["partidas"] = partidas
            est.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{'=' * 70}\nPLACAR ({args.games} partidas)\n{'=' * 70}")
    for n, v in sorted(placar.items(), key=lambda kv: -kv[1]):
        print(f"  {n:<8} [{AGENTES[n][1]:<8}] {v} vitoria(s)")
    if args.json_saida:
        Path(args.json_saida).write_text(
            json.dumps(
                {
                    "mesa": args.mesa,
                    "decks": nomes,
                    "games": args.games,
                    "placar": placar,
                    "partidas": partidas,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\nJSON: {args.json_saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
