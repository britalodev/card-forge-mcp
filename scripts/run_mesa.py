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


def _arquivos(nome: str) -> tuple[Path, Path]:
    ESTADO.mkdir(parents=True, exist_ok=True)
    return ESTADO / f"{nome}.json", ESTADO / f"{nome}.log"


def status() -> int:
    """Estado das mesas conhecidas."""
    if not ESTADO.exists():
        print("nenhuma mesa registrada")
        return 1
    achou = False
    for f in sorted(ESTADO.glob("mesa-*.json")):
        achou = True
        dados = json.loads(f.read_text(encoding="utf-8"))
        pid = dados.get("pid")
        vivo = _vivo(pid)
        print(
            f"  {dados.get('nome','?')}: {dados.get('estado')} "
            f"| mesa={dados.get('mesa')} jogos={dados.get('games')} "
            f"PID={pid} {'(rodando)' if vivo else '(parado)'}"
        )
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
    if not pid:
        return False
    try:
        import psutil  # noqa: PLC0415
    except ImportError:
        try:
            os.kill(int(pid), 0)
        except OSError:
            return False
        return True
    return psutil.pid_exists(int(pid)) and psutil.Process(int(pid)).status() != "zombie"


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
        try:
            os.kill(int(pid), signal.SIGTERM)
            print(f"  SIGTERM -> PID {pid} ({dados.get('nome')})")
            parar_algum = True
        except OSError as exc:
            print(f"  falhou PID {pid}: {exc}")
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
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesa", default="quatro")
    ap.add_argument("--decks", nargs="+")
    ap.add_argument("--games", type=int, default=2)
    ap.add_argument("--timeout", type=int, default=5400)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--stop", action="store_true")
    args = ap.parse_args()

    if args.status:
        return status()
    if args.stop:
        return parar()
    return iniciar(args)


if __name__ == "__main__":
    sys.exit(main())
