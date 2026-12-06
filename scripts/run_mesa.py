"""Rodar uma mesa de agentes LLM em background, sem consumir tokens
monitorando.

Uso:
    python scripts/run_mesa.py --mesa quatro --games 2
    python scripts/run_mesa.py --status        # como esta
    python scripts/run_mesa.py --stop          # para a partida em andamento

O processo roda desacoplado (nao bloqueia) e grava:
    <estado>/mesa-<id>.json   -> estado (rodando/terminado, placar, PID)
    <estado>/mesa-<id>.log    -> log das decisoes
    <estado>/ultimo.json      -> resumo da ultima mesa concluida

Para parar:  python scripts/run_mesa.py --stop
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
ESTADO = Path(os.environ.get("MESA_ESTADO", Path.home() / ".local" / "share" / "mesa-llm"))
PY = sys.executable
ORQUESTRADOR = RAIZ / "scripts" / "agents_llm_table.py"

sys.path.insert(0, str(RAIZ / "scripts"))
from agents_table import AGENTES, MESAS  # noqa: E402


def _arquivos(nome: str) -> tuple[Path, Path]:
    ESTADO.mkdir(parents=True, exist_ok=True)
    return ESTADO / f"{nome}.json", ESTADO / f"{nome}.log"


def _session_id(dados: dict[str, Any]) -> str | None:
    """Le o session_id da saida do orquestrador.

    A saida pode ter mais de uma sessao (uma tentativa que morreu e outra
    que entrou): vale a ULTIMA.
    """
    saida = dados.get("saida")
    if not saida:
        return None
    try:
        linhas = Path(saida).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    achado = None
    for linha in linhas:
        if "sessao sess-" in linha:
            try:
                achado = linha.split("sessao ", 1)[1].split()[0]
            except IndexError:
                continue
    return achado


def _estado_vivo(dados: dict[str, Any]) -> dict[str, Any] | None:
    """Consulta o estado da partida no bridge (leitura).

    O bridge e o mesmo do MCP (state file em CARDFORGE_HOME), entao a sessao
    criada pelo orquestrador e visivel aqui.
    """
    sid = _session_id(dados)
    if not sid:
        return None
    # o bridge mora em CARDFORGE_HOME: sem essa env, a busca do state file
    # cai no home padrao e nao acha o bridge do orquestrador.
    os.environ.setdefault(
        "CARDFORGE_HOME", str(Path.home() / ".local" / "share" / "card-forge")
    )
    try:
        sys.path.insert(0, str(RAIZ / "src"))
        from card_forge_mcp.session import state  # noqa: PLC0415

        r = state(sid)
        if not r.get("ok"):
            return None
        return r.get("state") or {}
    except Exception:  # noqa: BLE001
        return None


def _imprimir_estado_vivo(dados: dict[str, Any], estado: dict[str, Any]) -> None:
    """Imprime o tabuleiro da mesa."""
    q = estado.get("question")
    print(
        f"    sesso {estado.get('session_id', '?')} | turno {estado.get('turn')} "
        f"| fase {estado.get('phase')} | status {estado.get('status')}"
    )
    if q:
        print(
            f"    pergunta pendente: cadeira {q.get('seat')} | {q.get('kind')} "
            f"| id {q.get('id')} | {len(q.get('options') or [])} opcoes"
        )
    for x in estado.get("seats") or []:
        pers = ", ".join(
            f"{b.get('name')} {b.get('current_pt')}" for b in (x.get("battlefield") or [])
        ) or "(vazio)"
        mao = len(x.get("hand") or [])
        print(
            f"    seat{x.get('seat')} vida={x.get('life'):<4} em_jogo={x.get('in_game')} "
            f"mao={mao:<3} tabuleiro: {pers}"
        )


def status() -> int:
    """Estado das mesas conhecidas."""
    if not ESTADO.exists():
        print("nenhuma mesa registrada")
        return 1
    achou = False
    for f in sorted(ESTADO.glob("mesa-*.json")):
        if f.name.endswith(".resultado.json"):
            continue  # e o placar, nao o estado da mesa
        achou = True
        dados = json.loads(f.read_text(encoding="utf-8"))
        pid = dados.get("pid")
        vivo = _vivo(pid)
        print(
            f"  {dados.get('nome','?')}: {dados.get('estado')} "
            f"| mesa={dados.get('mesa')} jogos={dados.get('games')} "
            f"PID={pid} {'(rodando)' if vivo else '(parado)'}"
        )
        if dados.get("estado") == "rodando":
            vivo = _estado_vivo(dados)
            if vivo:
                _imprimir_estado_vivo(dados, vivo)
        res = dados.get("resultado")
        if res and Path(res).exists():
            try:
                d = json.loads(Path(res).read_text(encoding="utf-8"))
                for agente, v in (d.get("placar") or {}).items():
                    print(f"      {agente}: {v}")
            except json.JSONDecodeError:
                pass
    if not achou:
        print("nenhuma mesa registrada")
    return 0


def _vivo(pid: int | None) -> bool:
    """O processo existe e ainda roda?

    No Windows, ``os.kill(pid, 0)`` levanta erro mesmo para PID valido --
    entao a checagem e por lista de processos (tasklist / Get-Process).
    """
    if not pid:
        return False
    try:
        import psutil  # noqa: PLC0415

        p = psutil.Process(int(pid))
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except ImportError:
        pass
    except Exception:  # noqa: BLE001
        return False
    # sem psutil: consulta o SO
    if os.name == "nt":
        try:
            out = subprocess.run(  # noqa: S603
                ["tasklist", "/FI", f"PID eq {int(pid)}", "/NH"],
                capture_output=True,
                text=True,
                timeout=15,
            ).stdout
            return str(int(pid)) in out
        except (OSError, subprocess.SubprocessError):
            return False
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


def parar() -> int:
    """Para a mesa em andamento (SIGTERM: o orquestrador fecha a sessao)."""
    if not ESTADO.exists():
        print("nada para parar")
        return 1
    parar_algum = False
    for f in sorted(ESTADO.glob("mesa-*.json")):
        dados = json.loads(f.read_text(encoding="utf-8"))
        pid = dados.get("pid")
        if not pid or not _vivo(pid):
            continue
        # 1) arquivo de PARADA: o loop do jogo ve na proxima iteracao e sai.
        # O caminho e o do arquivo de estado (f) + '.parar' -- 'estado' dentro
        # do JSON e o VALOR ('rodando'), nao o caminho.
        parar_arq = Path(str(f) + ".parar")
        try:
            parar_arq.write_text("parar", encoding="utf-8")
            print(f"  PARADA -> {parar_arq.name} ({dados.get('nome')})")
            parar_algum = True
        except OSError as exc:
            print(f"  falhou ao criar {parar_arq.name}: {exc}")
        # 2) Sem SIGTERM de proposito: o sinal MATHA o processo antes do
        # `finally` do orquestrador rodar, e o estado (com o placar do que
        # deu) nao seria gravado. O arquivo .parar ja faz o loop sair
        # limido em poucos segundos. Se a mesa nao responder, o SIGTERM
        # fica como ultimo recurso -- com 10s de espera antes.
        print(f"  aguardando a mesa encerrar (o arquivo .parar ja foi criado)")
    if not parar_algum:
        print("nenhuma mesa rodando")
        return 1
    return 0


def iniciar(args: argparse.Namespace) -> int:
    """Dispara a partida desacoplada e devolve na hora."""
    nome = f"mesa-{args.mesa}-{int(time.time())}"
    json_path, log_path = _arquivos(nome)

    cmd = [
        PY,
        "-u",
        str(ORQUESTRADOR),
        "--mesa",
        args.mesa,
        "--games",
        str(args.games),
        "--timeout",
        str(args.timeout),
        "--log",
        str(log_path),
        "--json-saida",
        str(json_path.with_suffix(".resultado.json")),
    ]
    if args.decks:
        cmd += ["--decks", *args.decks]

    # O orquestrador roda como processo SEPARADO: este comando devolve na
    # hora e nao espera a partida. Ele proprio grava o estado no final
    # (--json-saida) e um arquivo .estado.json com o PID.
    cmd = [
        PY,
        "-u",
        str(ORQUESTRADOR),
        "--mesa",
        args.mesa,
        "--games",
        str(args.games),
        "--timeout",
        str(args.timeout),
        "--log",
        str(log_path),
        "--json-saida",
        str(json_path.with_suffix(".resultado.json")),
        "--estado",
        str(json_path),
    ]
    if args.decks:
        cmd += ["--decks", *args.decks]

    with (ESTADO / f"{nome}.out").open("w", encoding="utf-8") as saida:
        proc = subprocess.Popen(  # noqa: S603
            cmd,
            cwd=str(RAIZ),
            stdout=saida,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )

    dados: dict[str, Any] = {
        "nome": nome,
        "mesa": args.mesa,
        "decks": args.decks or [],
        "games": args.games,
        "pid": proc.pid,
        "estado": "rodando",
        "inicio": time.time(),
        "log": str(log_path),
        "saida": str(ESTADO / f"{nome}.out"),
        "resultado": str(json_path.with_suffix(".resultado.json")),
    }
    json_path.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"partida disparada: {nome}")
    print(f"  PID       : {proc.pid}")
    print(f"  estado    : {json_path}")
    print(f"  log       : {log_path}")
    print(f"  saida     : {dados['saida']}")
    print(f"  resultado : {dados['resultado']}")
    print()
    print("para parar:  python scripts/run_mesa.py --stop")
    print("para ver   :  python scripts/run_mesa.py --status")

    if args.wait:
        # espera o fim da partida e imprime o resumo: e o que faz a
        # notificacao de background trazer o placar junto.
        print("\naguardando a partida terminar...", flush=True)
        while _vivo(proc.pid):
            time.sleep(5)
        proc.wait()
        print("\n=== RESUMO FINAL ===")
        res = json_path.with_suffix(".resultado.json")
        if res.exists():
            dados_res = json.loads(res.read_text(encoding="utf-8"))
            for agente, v in sorted(
                (dados_res.get("placar") or {}).items(), key=lambda kv: -kv[1]
            ):
                print(f"  {agente:<9} {v} vitoria(s)")
        else:
            print("  (sem resultado gravado)")
    return 0


def tabuleiro() -> int:
    """Estado AO VIVO da mesa rodando (sessoes, vidas, tabuleiros)."""
    if not ESTADO.exists():
        print("nenhuma mesa registrada")
        return 1
    achou = False
    for f in sorted(ESTADO.glob("mesa-*.json")):
        if f.name.endswith(".resultado.json"):
            continue
        dados = json.loads(f.read_text(encoding="utf-8"))
        if dados.get("estado") != "rodando" or not _vivo(dados.get("pid")):
            continue
        achou = True
        print(f"  {dados.get('nome')} (PID {dados.get('pid')})")
        vivo = _estado_vivo(dados)
        if vivo:
            _imprimir_estado_vivo(dados, vivo)
        else:
            print("    (nao consegui ler a sessao)")
    if not achou:
        print("nenhuma mesa rodando")
    return 0


def listar() -> int:
    """Mostra as mesas nomeadas e o pool de decks (do mesas.json)."""
    print(f"{len(MESAS)} mesas nomeadas:")
    for nome, ags in MESAS.items():
        rot = ", ".join(f"{a}[{AGENTES.get(a, ('', '?'))[1]}]" for a in ags)
        print(f"  {nome:<12} {rot}")
    por_arq: dict[str, list[str]] = {}
    for nome, (_pasta, arq) in AGENTES.items():
        por_arq.setdefault(arq, []).append(nome)
    print(f"\n{len(AGENTES)} decks, por arquetipo:")
    for arq in sorted(por_arq):
        print(f"  {arq:<9} {', '.join(sorted(por_arq[arq]))}")
    return 0


def _combinacoes(n: int, modo: str, seed: int) -> list[list[str]]:
    """Gera n mesas de 4 decks.

    modo 'arquetipos': um deck de cada arquetipo (a mesa mais informativa --
    cada um joga do jeito que o deck pede).
    modo 'misturado': 4 decks quaisquer.
    """
    import random

    rng = random.Random(seed)
    por_arq: dict[str, list[str]] = {}
    for nome, (_pasta, arq) in AGENTES.items():
        por_arq.setdefault(arq, []).append(nome)
    for a in por_arq:
        por_arq[a].sort()
        rng.shuffle(por_arq[a])

    combos: list[list[str]] = []
    if modo == "arquetipos":
        idx = {a: 0 for a in por_arq}
        for _ in range(n):
            mesa: list[str] = []
            for arq in ("aggro", "tempo", "midrange", "control"):
                pool = por_arq.get(arq) or []
                if not pool:
                    continue
                mesa.append(pool[idx[arq] % len(pool)])
                idx[arq] += 1
            combos.append(mesa)
    else:
        pool = sorted(AGENTES)
        for _ in range(n):
            embaralhado = list(pool)
            rng.shuffle(embaralhado)
            combos.append(embaralhado[:4])
    return combos


def varrer(args: argparse.Namespace) -> int:
    """Roda N combinacoes de decks, uma depois da outra."""
    combos = _combinacoes(args.sweep, args.sweep_modo, args.seed)
    print(f"{len(combos)} variacoes (modo {args.sweep_modo}, seed {args.seed}):")
    for i, c in enumerate(combos, 1):
        rot = ", ".join(f"{a}[{AGENTES[a][1]}]" for a in c)
        print(f"  {i:>2}. {rot}")
    print()
    placar: dict[str, int] = {}
    resultados: list[dict[str, Any]] = []
    for i, combo in enumerate(combos, 1):
        nome = f"var{i:02d}"
        json_path, log_path = _arquivos(nome)
        print(f"\n{'=' * 70}\nVAR {i}/{len(combos)}: {', '.join(combo)}\n{'=' * 70}", flush=True)
        cmd = [
            PY, "-u", str(ORQUESTRADOR),
            "--decks", *combo,
            "--games", str(args.games),
            "--timeout", str(args.timeout),
            "--log", str(log_path),
            "--json-saida", str(json_path.with_suffix(".resultado.json")),
        ]
        try:
            subprocess.run(cmd, cwd=str(RAIZ), check=False)  # noqa: S603
        except KeyboardInterrupt:
            print("\ninterrompido a pedido")
            break
        res = json_path.with_suffix(".resultado.json")
        if res.exists():
            try:
                dados = json.loads(res.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                dados = {}
            for agente, v in (dados.get("placar") or {}).items():
                placar[agente] = placar.get(agente, 0) + v
            resultados.append({"variacao": i, "decks": combo, "placar": dados.get("placar") or {}})
    print(f"\n{'=' * 70}\nPLACAR ACUMULADO ({len(resultados)} variacoes)\n{'=' * 70}")
    for agente, v in sorted(placar.items(), key=lambda kv: -kv[1]):
        print(f"  {agente:<12} {v} vitoria(s)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesa", default="quatro")
    ap.add_argument("--decks", nargs="+")
    ap.add_argument("--combinar", nargs="+", help="mesa ad-hoc: 4 decks")
    ap.add_argument("--sweep", type=int, default=0, help="gera N combinacoes de decks")
    ap.add_argument(
        "--sweep-modo",
        default="arquetipos",
        choices=["arquetipos", "misturado"],
        help="um de cada arquetipo (padrao) ou 4 decks quaisquer",
    )
    ap.add_argument("--seed", type=int, default=20261206)
    ap.add_argument("--games", type=int, default=2)
    ap.add_argument("--timeout", type=int, default=5400)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--stop", action="store_true")
    ap.add_argument("--tabuleiro", action="store_true", help="estado ao vivo da mesa")
    ap.add_argument("--listar", action="store_true", help="mostra mesas e decks")
    ap.add_argument(
        "--wait",
        action="store_true",
        help="espera a partida terminar e imprime o placar",
    )
    args = ap.parse_args()

    if args.status:
        return status()
    if args.stop:
        return parar()
    if args.tabuleiro:
        return tabuleiro()
    if args.listar:
        return listar()
    if args.sweep:
        return varrer(args)
    if args.combinar:
        desconhecidos = [n for n in args.combinar if n not in AGENTES]
        if desconhecidos:
            print(f"decks desconhecidos: {', '.join(desconhecidos)}")
            print("use --listar para ver os disponiveis")
            return 1
        args.decks = list(args.combinar)
    return iniciar(args)


if __name__ == "__main__":
    sys.exit(main())
