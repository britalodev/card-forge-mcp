"""Sobe UM bridge, de forma deterministica.

Problemas que isso evita:
 - dois bridges subindo ao mesmo tempo (o segundo sobrescreve o state file
   e faz as partidas em curso sumirem);
 - comecar a bridge enquanto o jar esta sendo reescrito pelo maven (dai o
   ClassNotFoundException);
 - o log sendo rotacionado no meio da escrita.

Uso: python sobe_bridge.py [--jar PATH]
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home() / ".local" / "share" / "card-forge"
STATE = HOME / "bridge-state.json"
LOCK = HOME / "bridge-state.json.lock"
LOG = HOME / "bridge.log"
INSTALL = HOME / "2.0.16"
FORGE_JAR = INSTALL / "forge-gui-desktop-2.0.16-jar-with-dependencies.jar"
JAVA = r"C:\Program Files\Java\graalvm-jdk-24.0.1+9.1\bin\java.exe"


def matar_bridges() -> int:
    """Mata todos os processos java do bridge."""
    n = 0
    ps = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process -Filter \"Name='java.exe'\" | "
         "Where-Object { $_.CommandLine -match 'forge-bridge' } | "
         "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
        capture_output=True, text=True,
    )
    ps.stdout.strip() and print(ps.stdout.strip())
    time.sleep(3)
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", default=r"C:\Users\Italo\projects\forge-bridge\target\forge-bridge.jar")
    args = ap.parse_args()
    jar = Path(args.jar)

    print("mata bridges anteriores...")
    matar_bridges()
    for p in (STATE, LOCK):
        p.unlink(missing_ok=True)
    # o log antigo vira .1 (uma vez so): o stack trace de uma partida que
    # cai e a evidencia principal
    if LOG.exists():
        try:
            LOG.replace(LOG.with_suffix(".log.1"))
        except OSError:
            pass

    print(f"jar: {jar} ({jar.stat().st_size} bytes)")
    cmd = [
        JAVA, "-Xmx2g", "-Djava.awt.headless=true",
        "-cp", f"{FORGE_JAR}{os.pathsep}{jar}",
        "net.cardforge.bridge.Main",
        "--state-file", str(STATE),
    ]
    # abre o log em append: se outro processo escrever, nada se perde
    fh = open(LOG, "ab")
    proc = subprocess.Popen(cmd, cwd=str(INSTALL), stdout=fh, stderr=fh)
    print(f"subiu PID={proc.pid}; esperando o bridge ficar pronto...")

    deadline = time.time() + 180
    while time.time() < deadline:
        if proc.poll() is not None:
            print(f"o bridge MORREU (exit={proc.returncode}). Ultimas linhas do log:")
            tail = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
            for linha in tail:
                print("   ", linha)
            return 1
        if STATE.exists():
            time.sleep(1.0)
            print(f"PRONTO: {STATE.read_text(encoding='utf-8')}")
            return 0
        time.sleep(1.0)
    print("timeout esperando o state file")
    return 1


if __name__ == "__main__":
    sys.exit(main())
