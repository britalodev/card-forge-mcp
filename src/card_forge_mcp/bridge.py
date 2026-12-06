"""Cliente do bridge Java (Camada 2).

O bridge é um processo JVM separado que carrega a engine uma vez e fica quente.
Ele é opcional: se não estiver disponível, o MCP cai no modo CLI (``sim``), que é
mais lento (paga boot de JVM a cada chamada) mas produz o mesmo resultado.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Iterator

import httpx

from .config import Settings, settings as default_settings

log = logging.getLogger("card_forge.bridge")

#: Onde procurar o jar do bridge, em ordem de prioridade.
def _bridge_jar_candidates(cfg: Settings) -> list[Path]:
    candidates: list[Path] = []
    env = os.environ.get("CARDFORGE_BRIDGE_JAR")
    if env:
        candidates.append(Path(env))
    candidates.append(cfg.home / "bridge" / "forge-bridge.jar")
    # checkout de desenvolvimento
    candidates.append(Path.home() / "projects" / "forge-bridge" / "target" / "forge-bridge.jar")
    return candidates


class BridgeError(RuntimeError):
    """Falha na comunicação com o bridge."""


class Bridge:
    """Cliente do bridge JSON-RPC local."""

    #: Argumentos de JVM do bridge. O heap e limitado de proposito: a engine
    #: carrega ~98k cartas e, se deixar o JVM crescer ate o maximo default
    #: (1/4 da RAM), ele tenta commit de blocos de ~1 GB e aborta com
    #: "arquivo de paginacao muito pequeno" em maquinas com RAM apertada.
    JVM_ARGS: tuple[str, ...] = ()

    def __init__(self, cfg: Settings | None = None):
        self.cfg = cfg or default_settings()
        self.cfg.ensure_dirs()
        self.state_path = self._state_path()
        self.log_path = self.cfg.home / "bridge.log"
        self._proc: subprocess.Popen | None = None
        self._port: int | None = None
        self._token: str | None = None

    def _state_path(self) -> Path:
        """Arquivo onde o bridge publica porta/token.

        Por padrao e ``<home>/bridge-state.json``. Dois processos MCP nao
        podem compartilhar o mesmo arquivo: o segundo sobrescreve o state do
        primeiro, e cada bridge (JVM) tem o proprio ``SessionManager`` -- as
        partidas nao seriam compartilhadas. Por isso ``CARDFORGE_BRIDGE_STATE``
        permite dar um state file proprio a cada processo.
        """
        custom = os.environ.get("CARDFORGE_BRIDGE_STATE")
        if custom:
            return Path(custom)
        return self.cfg.home / "bridge-state.json"

    # ------------------------------------------------------------- descoberta
    def jar_path(self) -> Path | None:
        for candidate in _bridge_jar_candidates(self.cfg):
            if candidate.is_file():
                return candidate
        return None

    def download_jar(self, timeout_s: int = 300) -> Path:
        """Baixa o ``forge-bridge.jar`` de ``CARDFORGE_BRIDGE_JAR_URL``.

        Usado no container: a imagem não carrega o bridge (ele é compilado
        contra a engine, que é GPL), então o jar é baixado no boot.
        """
        url = self.cfg.bridge_jar_url
        if not url:
            raise BridgeError(
                "forge-bridge.jar não encontrado e CARDFORGE_BRIDGE_JAR_URL não "
                "configurado. Compile com 'mvn -f forge-bridge/pom.xml package' "
                "ou aponte CARDFORGE_BRIDGE_JAR."
            )
        dest = self.cfg.home / "bridge" / "forge-bridge.jar"
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(".jar.part")
        log.info("baixando o bridge: %s", url)
        try:
            with httpx.Client(follow_redirects=True, timeout=timeout_s) as client:
                with client.stream("GET", url) as resp:
                    resp.raise_for_status()
                    with part.open("wb") as fh:
                        for chunk in resp.iter_bytes(1024 * 512):
                            fh.write(chunk)
        except httpx.HTTPError as exc:
            part.unlink(missing_ok=True)
            raise BridgeError(f"não consegui baixar o bridge: {exc}") from exc
        part.replace(dest)
        # Guarda a URL de origem: no proximo boot, se a versao fixada mudar,
        # o jar em cache e re-baixado (o container usa um PVC persistente).
        try:
            self._source_file().write_text(url, encoding="utf-8")
        except OSError:
            pass
        log.info("bridge baixado: %s (%d bytes)", dest, dest.stat().st_size)
        return dest

    def ensure_jar(self) -> Path:
        """Garante que o jar existe e corresponde a URL fixada.

        O container guarda o jar em ``<home>/bridge/``, que vive num PVC: sem
        esta checagem, trocar a versao fixada em ``CARDFORGE_BRIDGE_JAR_URL``
        nao trocava o jar -- o container continuava com a versao antiga em
        cache. Guardamos a URL de origem ao lado do jar e re-baixamos quando
        ela muda.
        """
        jar = self.jar_path()
        if jar is None:
            return self.download_jar()
        url = self.cfg.bridge_jar_url
        if url and self._jar_source() != url:
            log.info("bridge: URL mudou (%s -> %s); re-baixando", self._jar_source(), url)
            return self.download_jar()
        return jar

    #: Arquivo que guarda a URL de origem do jar baixado.
    def _source_file(self) -> Path:
        return self.cfg.home / "bridge" / "forge-bridge.jar.source"

    def _jar_source(self) -> str:
        """URL de origem do jar em cache (vazio se desconhecida)."""
        try:
            return self._source_file().read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def _read_state(self) -> dict | None:
        if not self.state_path.is_file():
            return None
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not payload.get("port") or not payload.get("token"):
            return None
        return payload

    def running(self, retries: int = 3, timeout: float = 20.0) -> bool:
        """True se há um bridge vivo respondendo.

        O health check tem de ser tolerante: o RPC do bridge pode estar
        ocupado (varias decisoes de jogo em fila) e responder devagar. Com
        timeout curto, o cliente concluia que o bridge tinha morrido e subia
        OUTRO -- que sobrescreve o state file e faz as partidas em curso
        sumirem. Por isso: varias tentativas, timeout generoso e, a cada
        tentativa, o state file e relido (assim o cliente acompanha o bridge
        atual se ele trocou de porta).
        """
        for attempt in range(max(1, retries)):
            state = self._read_state()
            if not state:
                return False
            # relê a porta/token: se o bridge trocou, o cliente acompanha
            self._port = None
            self._token = None
            try:
                self.call("health", {}, timeout=timeout)
                self._port = int(state["port"])
                self._token = state["token"]
                return True
            except Exception:
                if attempt < retries - 1:
                    time.sleep(1.0)
        return False

    def available(self) -> bool:
        """Bridge utilizável agora (vivo) ou pronto para subir (jar presente)."""
        if self.running():
            return True
        return self.jar_path() is not None

    # ---------------------------------------------------------------- start
    def start(self, timeout_s: int = 180) -> None:
        """Sobe o bridge e espera ficar pronto.

        O state file e compartilhado entre processos: o primeiro que sobe
        publica porta/token, e os seguintes apenas reusam. Por isso o start
        e protegido por um lock -- sem ele, dois processosSubindo ao mesmo
        tempo um sobrescreve o state do outro, e o perdedor do lock passa a
        falar com o bridge errado (token invalido).
        """
        if self.running():
            return
        with self._start_lock():
            if self.running():
                return
            self._start_locked(timeout_s)

    def _refrescar_lock(self) -> None:
        """Mantem o mtime do lock fresco enquanto o bridge estiver no ar."""
        while getattr(self, "_lock_alive", False):
            caminho = getattr(self, "_lock_path", None)
            if caminho is not None:
                try:
                    caminho.touch()
                except OSError:
                    pass
            time.sleep(20.0)

    @contextlib.contextmanager
    def _start_lock(self) -> Iterator[None]:
        """Lock por arquivo: garante que so um processo sobe o bridge."""
        lock_path = self.state_path.with_suffix(self.state_path.suffix + ".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + 120.0
        handle = None
        ultimo_health = 0.0
        while True:
            try:
                handle = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                break
            except FileExistsError:
                # O lock e criado quando o bridge sobe e NAO e refrescado
                # depois: um bridge vivo deixa o lock com mtime antigo. Entao
                # "lock velho" nao quer dizer "bridge morto" -- antes de
                # tratar o lock como orfao, confirma que o bridge nao
                # responde. Se responde, reusa: subir um segundo bridge
                # sobrescreve o state file e as partidas em curso somem.
                agora = time.monotonic()
                if agora - ultimo_health > 5.0:
                    ultimo_health = agora
                    if self.running():
                        # bridge vivo: usa o que ja esta no ar
                        break
                try:
                    if (
                        time.time() - lock_path.stat().st_mtime > 120.0
                        and not self.running()
                    ):
                        lock_path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.monotonic() > deadline:
                    # sem lock, segue mesmo assim: pior caso dois bridges
                    # coexistem e o state aponta para o mais recente.
                    yield
                    return
                time.sleep(0.25)
        try:
            yield
        finally:
            if handle is not None:
                os.close(handle)
                # so apaga o lock se ele foi tomado por este processo
                try:
                    lock_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _start_locked(self, timeout_s: int) -> None:
        """Sobe o bridge (com o lock ja adquirido)."""
        jar = self.ensure_jar()
        forge_jar = self.cfg.jar_path
        if not forge_jar.is_file():
            raise BridgeError(f"engine não instalada: {forge_jar}")

        self.state_path.unlink(missing_ok=True)
        cmd = [self.cfg.java]
        if self.cfg.java_opts:
            cmd += self.cfg.java_opts.split()
        if self.cfg.java_headless:
            cmd.append("-Djava.awt.headless=true")
        cmd += [
            "-cp",
            f"{forge_jar}{os.pathsep}{jar}",
            "net.cardforge.bridge.Main",
            "--state-file",
            str(self.state_path),
        ]
        log.info("subindo bridge: %s", " ".join(cmd))
        # cwd = diretório de instalação: a engine resolve res/ a partir dele.
        # rotaciona o log anterior em vez de truncar: o stack trace da
        # partida que caiu e a evidencia principal e nao pode ser sobrescrito
        # pelo proximo bridge.
        try:
            if self.log_path.exists():
                self.log_path.replace(self.log_path.with_suffix(".log.1"))
        except OSError:
            pass

        self._proc = subprocess.Popen(
            cmd,
            cwd=str(self.cfg.install_dir),
            stdout=subprocess.DEVNULL,
            stderr=open(self.log_path, "wb"),
        )

        # refresca o lock em background: enquanto este processo segura o
        # lock, ele nunca fica com mtime antigo (e ninguem o toma como
        # orfao para subir um segundo bridge).
        self._lock_path = self.state_path.with_suffix(self.state_path.suffix + ".lock")
        self._lock_alive = True
        threading.Thread(target=self._refrescar_lock, daemon=True).start()

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            state = self._read_state()
            if state:
                self._port = int(state["port"])
                self._token = state["token"]
                try:
                    self.call("health", {}, timeout=30.0)
                    return
                except Exception:
                    pass
            if self._proc.poll() is not None:
                raise BridgeError(
                    f"bridge morreu na largada (veja {self.log_path})"
                )
            time.sleep(1.0)
        raise BridgeError(f"bridge não ficou pronto em {timeout_s}s")

    def stop(self) -> None:
        state = self._read_state()
        if state and state.get("pid"):
            try:
                import signal

                os.kill(int(state["pid"]), signal.SIGTERM)
            except (OSError, ValueError):
                pass
        if self._proc is not None:
            try:
                self._proc.terminate()
            except OSError:
                pass
            self._proc = None
        self.state_path.unlink(missing_ok=True)
        self._port = None
        self._token = None

    # ----------------------------------------------------------------- call
    def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 3600.0) -> Any:
        if self._port is None or self._token is None:
            state = self._read_state()
            if not state:
                raise BridgeError("bridge não está rodando")
            self._port = int(state["port"])
            self._token = state["token"]

        payload = {"method": method, "params": params or {}}
        url = f"http://127.0.0.1:{self._port}/rpc"
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    url,
                    json=payload,
                    headers={"Authorization": f"Bearer {self._token}"},
                )
        except httpx.HTTPError as exc:
            # A porta em cache pode estar morta (o bridge foi reiniciado):
            # relê o state file e tenta de novo com a porta atual.
            state = self._read_state()
            if state and int(state["port"]) != self._port:
                self._port = int(state["port"])
                self._token = state["token"]
                url = f"http://127.0.0.1:{self._port}/rpc"
                try:
                    with httpx.Client(timeout=timeout) as client:
                        resp = client.post(
                            url,
                            json=payload,
                            headers={"Authorization": f"Bearer {self._token}"},
                        )
                except httpx.HTTPError as exc2:
                    raise BridgeError(f"bridge inacessível: {exc2}") from exc2
            else:
                raise BridgeError(f"bridge inacessível: {exc}") from exc

        if resp.status_code != 200:
            raise BridgeError(f"bridge respondeu {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
        if "error" in data:
            raise BridgeError(str(data["error"]))
        return data.get("result", {})

    def call_resilient(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        timeout: float = 3600.0,
        retries: int = 2,
    ) -> Any:
        """Chama o bridge, reiniciando-o se o processo morreu.

        O JVM da engine pode abortar em maquinas com RAM apertada (o commit do
        heap falha). Nesses casos a conexao cai e o bridge precisa voltar.
        """
        last: Exception | None = None
        for attempt in range(retries + 1):
            try:
                return self.call(method, params, timeout=timeout)
            except (BridgeError, httpx.HTTPError) as exc:
                last = exc
                if attempt >= retries:
                    break
                log.warning("bridge caiu (%s); reiniciando (tentativa %d)", exc, attempt + 1)
                try:
                    self.stop()
                except Exception:
                    pass
                try:
                    self.start()
                except BridgeError as start_exc:
                    raise BridgeError(f"bridge não voltou: {start_exc}") from start_exc
        raise BridgeError(f"bridge indisponível após {retries + 1} tentativas: {last}")

    # -------------------------------------------------------------- status
    def status(self) -> dict[str, Any]:
        jar = self.jar_path()
        state = self._read_state()
        alive = False
        cards = None
        boot_ms = None
        if state:
            try:
                health = self.call("health", {}, timeout=10.0)
                alive = True
                cards = health.get("cards")
                boot_ms = health.get("boot_ms")
            except Exception:
                alive = False
        return {
            "jar": str(jar) if jar else None,
            "jar_present": jar is not None,
            "running": alive,
            "port": state.get("port") if state else None,
            "pid": state.get("pid") if state else None,
            "cards_loaded": cards,
            "boot_ms": boot_ms,
            "log": str(self.log_path),
        }


_bridge: Bridge | None = None


def bridge() -> Bridge:
    global _bridge
    if _bridge is None:
        _bridge = Bridge()
    return _bridge
