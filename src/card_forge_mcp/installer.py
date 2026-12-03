"""Auto-instalação do Card-Forge/forge.

O payload de release traz o ``forge.jar`` (jar-with-dependencies, com core+game+ai+gui)
e a pasta ``res/`` (34.482 scripts de carta, formatos, perfis de IA). As imagens
(``assets``) não vêm no payload e não são necessárias para rodar headless.

Detalhe que costuma morder: ``ForgeConstants.RES_DIR`` é resolvido a partir de
``GuiDesktop.getAssetsDir()``, que em build de release devolve string vazia — ou seja,
``res/`` é procurado **relativo ao diretório de trabalho do processo**. Por isso todo
processo Java precisa ser disparado com ``cwd`` = diretório de instalação.
"""

from __future__ import annotations

import logging
import shutil
import tarfile
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from .config import JAR_TEMPLATE, RELEASE_URL, Settings, settings as default_settings

log = logging.getLogger("card_forge.installer")


class InstallError(RuntimeError):
    """Falha ao preparar a instalação do Card-Forge."""


@dataclass
class InstallInfo:
    version: str
    install_dir: Path
    jar_path: Path
    res_dir: Path
    cards_dir: Path
    formats_dir: Path
    ai_dir: Path
    installed_at: str

    @property
    def ready(self) -> bool:
        return self.jar_path.is_file() and self.cards_dir.is_dir()

    def as_dict(self) -> dict:
        return {
            "version": self.version,
            "install_dir": str(self.install_dir),
            "jar": str(self.jar_path),
            "res_dir": str(self.res_dir),
            "cards_present": self.cards_dir.is_dir(),
            "formats_present": self.formats_dir.is_dir(),
            "ai_present": self.ai_dir.is_dir(),
            "installed_at": self.installed_at,
        }


def _installed_at(install_dir: Path) -> str:
    marker = install_dir / "build.txt"
    if marker.is_file():
        return marker.read_text(encoding="utf-8", errors="replace").strip()
    return ""


def is_installed(cfg: Settings) -> bool:
    return cfg.jar_path.is_file() and cfg.cards_dir.is_dir() and cfg.formats_dir.is_dir()


def download_release(cfg: Settings, force: bool = False) -> Path:
    """Baixa o payload de release (idempotente, com resume)."""
    cfg.ensure_dirs()
    url = RELEASE_URL.format(version=cfg.version)
    target = cfg.downloads_dir / f"forge-{cfg.version}.tar.bz2"

    if target.is_file() and not force:
        log.info("release já baixado: %s (%.0f MB)", target, target.stat().st_size / 1e6)
        return target

    part = target.with_suffix(target.suffix + ".part")
    headers: dict[str, str] = {}
    mode = "wb"
    if part.is_file():
        headers["Range"] = f"bytes={part.stat().st_size}-"
        mode = "ab"

    log.info("baixando %s", url)
    started = time.monotonic()
    with httpx.Client(follow_redirects=True, timeout=cfg.download_timeout_s) as client:
        with client.stream("GET", url, headers=headers) as resp:
            if resp.status_code == 416:  # já temos o arquivo inteiro
                part.rename(target)
                return target
            resp.raise_for_status()
            total = int(resp.headers.get("content-length", 0))
            done = part.stat().st_size if mode == "ab" else 0
            with part.open(mode) as fh:
                for chunk in resp.iter_bytes(1024 * 512):
                    fh.write(chunk)
                    done += len(chunk)
                    if total:
                        log.info("  %.1f%% (%.0f/%.0f MB)", done / total * 100, done / 1e6, total / 1e6)
    part.rename(target)
    log.info("download concluído em %.1f s", time.monotonic() - started)
    return target


def extract_release(archive: Path, cfg: Settings) -> Path:
    """Extrai o payload em ``<home>/<version>``."""
    install_dir = cfg.install_dir
    if install_dir.exists():
        shutil.rmtree(install_dir, ignore_errors=True)
    install_dir.mkdir(parents=True, exist_ok=True)

    log.info("extraindo %s -> %s", archive.name, install_dir)
    started = time.monotonic()
    with tarfile.open(archive, "r:bz2") as tar:
        # Python 3.12+ aceita filtros de extração; 'data' bloqueia path traversal.
        try:
            tar.extractall(install_dir, filter="data")
        except TypeError:  # pragma: no cover - Python < 3.12
            tar.extractall(install_dir)
    log.info("extração concluída em %.1f s", time.monotonic() - started)

    # Alguns payloads trazem a pasta de conteúdo direto na raiz do tar.
    jar = install_dir / JAR_TEMPLATE.format(version=cfg.version)
    if not jar.is_file():
        found = list(install_dir.glob("forge-gui-desktop-*-jar-with-dependencies.jar"))
        if found:
            jar = found[0]
    if not jar.is_file():
        raise InstallError(f"jar da engine não encontrado em {install_dir}")
    return install_dir


def validate(cfg: Settings) -> InstallInfo:
    """Confere que a instalação tem o essencial para rodar headless."""
    jar = cfg.jar_path
    if not jar.is_file():
        found = list(cfg.install_dir.glob("forge-gui-desktop-*-jar-with-dependencies.jar"))
        if not found:
            raise InstallError(f"engine não instalada em {cfg.install_dir}")
        jar = found[0]

    cards_zip = cfg.cards_dir / "cardsfolder.zip"
    if not cfg.cards_dir.is_dir():
        raise InstallError(f"pasta de cartas ausente: {cfg.cards_dir}")
    if not cfg.formats_dir.is_dir():
        raise InstallError(f"pasta de formatos ausente: {cfg.formats_dir}")

    return InstallInfo(
        version=cfg.version,
        install_dir=cfg.install_dir,
        jar_path=jar,
        res_dir=cfg.res_dir,
        cards_dir=cfg.cards_dir,
        formats_dir=cfg.formats_dir,
        ai_dir=cfg.ai_dir,
        installed_at=_installed_at(cfg.install_dir),
    )


def ensure_installed(cfg: Settings | None = None, force: bool = False) -> InstallInfo:
    """Garante que a engine está instalada; baixa e extrai se preciso."""
    cfg = cfg or default_settings()
    cfg.ensure_dirs()

    if is_installed(cfg) and not force:
        return validate(cfg)

    if not cfg.autoinstall:
        raise InstallError(
            f"Card-Forge {cfg.version} não está instalado em {cfg.install_dir} "
            "e CARDFORGE_AUTOINSTALL=0."
        )

    archive = download_release(cfg)
    extract_release(archive, cfg)

    info = validate(cfg)
    state = cfg.read_state()
    state["install"] = {
        "version": cfg.version,
        "install_dir": str(cfg.install_dir),
        "installed_at": info.installed_at,
    }
    cfg.write_state(state)
    return info
