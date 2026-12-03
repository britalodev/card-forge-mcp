"""Configuração do MCP Card-Forge."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

#: Versão do Card-Forge/forge que este MCP gerencia.
DEFAULT_VERSION = "2.0.16"

#: Payload de release: traz o jar com TODAS as classes e a pasta ``res/``.
#: Não traz as imagens (assets) — desnecessário para rodar headless.
RELEASE_URL = (
    "https://github.com/Card-Forge/forge/releases/download/forge-{version}/"
    "forge-installer-{version}.tar.bz2"
)

#: Nome do jar dentro do payload extraído.
JAR_TEMPLATE = "forge-gui-desktop-{version}-jar-with-dependencies.jar"

#: Perfis de IA do Forge (res/ai/*.ai).
AI_PROFILES = ("Cautious", "Default", "Experimental", "Hard", "Hardest", "Reckless")

#: ``GameType`` aceitos pelo modo ``sim`` da engine.
GAME_TYPES = (
    "Constructed",
    "Commander",
    "DuelCommander",
    "Oathbreaker",
    "TinyLeaders",
    "Brawl",
    "MomirBasic",
    "Vanguard",
    "MoJhoSto",
)

#: Tipos de torneio suportados pelo modo ``sim``.
TOURNAMENT_TYPES = ("Bracket", "RoundRobin", "Swiss")

#: Formatos com lista de banidos (res/formats/<Tipo>/<Nome>.txt).
FORMATS_WITH_BANS = ("Sanctioned", "Casual", "Block")


def _env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "s", "sim"}


def _env_int(key: str, default: int) -> int:
    raw = os.environ.get(key)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    """Onde fica o Forge e como o MCP conversa com ele."""

    #: Raiz da instalação gerenciada pelo MCP.
    home: Path = field(
        default_factory=lambda: Path(
            os.environ.get("CARDFORGE_HOME", Path.home() / ".local" / "share" / "card-forge")
        )
    )

    #: Versão do Card-Forge/forge.
    version: str = field(
        default_factory=lambda: os.environ.get("CARDFORGE_VERSION", DEFAULT_VERSION)
    )

    #: Executável Java.
    java: str = field(default_factory=lambda: os.environ.get("CARDFORGE_JAVA", "java"))

    #: Flags extras passadas ao JVM (``-Xmx``, etc.).
    java_opts: str = field(
        default_factory=lambda: os.environ.get(
            "CARDFORGE_JAVA_OPTS", "-Xmx900m -XX:MaxMetaspaceSize=320m"
        )
    )

    #: Roda a engine sem display. Num container não existe X11, e o modo ``sim``
    #: não precisa de tela: o headless evita o ``HeadlessException`` do AWT.
    java_headless: bool = field(default_factory=lambda: _env_bool("CARDFORGE_JAVA_HEADLESS", True))

    #: URL do bridge Java (rodando local). Vazio = usa só a CLI.
    bridge_url: str = field(default_factory=lambda: os.environ.get("CARDFORGE_BRIDGE_URL", ""))

    #: URL do ``forge-bridge.jar`` para download automático. Vazio = não baixa.
    #: No cluster, o initContainer baixa o bridge uma vez e o MCP usa o que
    #: está em ``<home>/bridge/forge-bridge.jar``.
    bridge_jar_url: str = field(default_factory=lambda: os.environ.get("CARDFORGE_BRIDGE_JAR_URL", ""))

    #: Instala o Forge automaticamente quando ele não está presente.
    autoinstall: bool = field(default_factory=lambda: _env_bool("CARDFORGE_AUTOINSTALL", True))

    #: Timeout (s) do download do release.
    download_timeout_s: int = field(default_factory=lambda: _env_int("CARDFORGE_DOWNLOAD_TIMEOUT_S", 1800))

    #: Timeout (s) do relógio de uma partida no modo ``sim``.
    game_clock_s: int = field(default_factory=lambda: _env_int("CARDFORGE_GAME_CLOCK_S", 120))

    #: Timeout (s) do processo ``sim`` inteiro.
    sim_timeout_s: int = field(default_factory=lambda: _env_int("CARDFORGE_SIM_TIMEOUT_S", 3600))

    # ------------------------------------------------------------------ MCP
    #: "stdio" (processo local do cliente) ou "http" (streamable HTTP).
    mcp_transport: str = field(default_factory=lambda: os.environ.get("MCP_TRANSPORT", "stdio"))
    mcp_host: str = field(default_factory=lambda: os.environ.get("MCP_HOST", "127.0.0.1"))
    mcp_port: int = field(default_factory=lambda: _env_int("MCP_PORT", 8000))
    mcp_path: str = field(default_factory=lambda: os.environ.get("MCP_PATH", "/mcp"))
    #: Token Bearer do endpoint HTTP (ignorado no transporte stdio).
    mcp_token: str = field(default_factory=lambda: os.environ.get("MCP_TOKEN", ""))
    #: Hosts aceitos no header Host (protecao contra DNS rebinding).
    mcp_allowed_hosts: str = field(
        default_factory=lambda: os.environ.get(
            "MCP_ALLOWED_HOSTS",
            "localhost,localhost:*,127.0.0.1,127.0.0.1:*",
        )
    )

    @property
    def allowed_hosts(self) -> list[str]:
        return [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]

    # ------------------------------------------------------------- caminhos
    @property
    def install_dir(self) -> Path:
        return self.home / self.version

    @property
    def jar_path(self) -> Path:
        return self.install_dir / JAR_TEMPLATE.format(version=self.version)

    @property
    def res_dir(self) -> Path:
        return self.install_dir / "res"

    @property
    def cards_dir(self) -> Path:
        return self.res_dir / "cardsfolder"

    @property
    def formats_dir(self) -> Path:
        return self.res_dir / "formats"

    @property
    def ai_dir(self) -> Path:
        return self.res_dir / "ai"

    @property
    def downloads_dir(self) -> Path:
        return self.home / "downloads"

    @property
    def cache_dir(self) -> Path:
        return self.home / "cache"

    @property
    def work_dir(self) -> Path:
        return self.home / "work"

    @property
    def state_path(self) -> Path:
        return self.home / "state.json"

    def ensure_dirs(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.work_dir.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- estado
    def read_state(self) -> dict:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def write_state(self, payload: dict) -> None:
        self.ensure_dirs()
        self.state_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )


_settings: Settings | None = None


def settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
