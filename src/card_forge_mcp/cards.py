"""Camada 0: leitura direta dos dados do Card-Forge (sem JVM).

O motor guarda o comportamento de cada carta em scripts de texto
(``res/cardsfolder/cardsfolder.zip``, 34.482 arquivos) e as regras de formato em
``res/formats/<Tipo>/<Nome>.txt``. Ler esses arquivos é instantâneo — o JVM só é
necessário para *simular*.
"""

from __future__ import annotations

import difflib
import json
import logging
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Settings, settings as default_settings

log = logging.getLogger("card_forge.cards")

#: Cores de Magic na ordem WUBRG.
COLOR_ORDER = ("W", "U", "B", "R", "G")
COLOR_NAMES = {
    "W": "white",
    "U": "blue",
    "B": "black",
    "R": "red",
    "G": "green",
}
COLOR_LETTERS = set("WUBRG")

#: Nomes de terra básica não contam como palavra de cor (CR 207.4).
BASIC_LAND_NAMES = {"plains", "island", "swamp", "mountain", "forest"}

#: Tipos que caracterizam terra básica ("Basic Land", "Basic Land Plains", "Basic Land Wastes").
BASIC_LAND_TYPE = re.compile(r"\bBasic\s+Land\b", re.I)

_COLOR_WORD = re.compile(r"\b(white|blue|black|red|green)\b", re.I)


@dataclass
class Card:
    """Uma carta do catálogo do engine."""

    name: str
    entry: str
    mana_cost: str = ""
    types: str = ""
    pt: str = ""
    oracle: str = ""
    colors: tuple[str, ...] = ()

    @property
    def is_basic_land(self) -> bool:
        return bool(BASIC_LAND_TYPE.search(self.types or ""))

    @property
    def is_land(self) -> bool:
        return "Land" in (self.types or "")

    @property
    def is_legendary(self) -> bool:
        return "Legendary" in (self.types or "")

    def as_dict(self, with_oracle: bool = True) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "mana_cost": self.mana_cost,
            "types": self.types,
            "colors": list(self.colors),
            "color_names": [COLOR_NAMES[c] for c in self.colors],
            "is_basic_land": self.is_basic_land,
            "is_land": self.is_land,
            "is_legendary": self.is_legendary,
        }
        if self.pt:
            out["pt"] = self.pt
        if with_oracle:
            out["oracle_text"] = self.oracle
        return out


def _parse_faces(text: str) -> list[dict[str, str]]:
    """Separa o script em faces.

    Cartas divididas e de aventura (``Twining Twins // Swift Spiral``) têm blocos
    separados por ``ALTERNATE``, cada um com nome, custo de mana e texto próprios.
    A engine soma a identidade de cor de todas as faces.
    """
    faces: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if line == "ALTERNATE":
            if current:
                faces.append(current)
            current = {}
            continue
        if not line or line.startswith("//") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        # Só interessam campos de cabeçalho de uma linha.
        if key in {"Name", "ManaCost", "Types", "Type", "PT", "Oracle", "Colors", "Loyalty"}:
            current.setdefault(key, value.strip())
    if current:
        faces.append(current)
    return faces


def _parse_header(text: str) -> dict[str, str]:
    """Lê os campos de cabeçalho da primeira face de um script de carta."""
    faces = _parse_faces(text)
    return faces[0] if faces else {}


def colors_from_mana_symbols(oracle: str) -> set[str]:
    """Cores dos símbolos de mana no texto Oracle, ignorando texto de lembrete.

    Reproduz o algoritmo da engine (``CardRules.calculateColorIdentity``):
    percorre o texto, marca ``{``/``}`` como região de símbolo e ignora o que
    está entre parênteses (texto de lembrete). Só as letras WUBRG dentro de
    chaves contam — palavras de cor soltas ("crie um token 1/1 branco") **não**
    contam para a identidade de cor.
    """
    found: set[str] = set()
    is_reminder = False
    is_symbol = False
    for i, ch in enumerate(oracle or ""):
        if ch == "(":
            is_reminder = i > 0
        elif ch == ")":
            is_reminder = False
        elif ch == "{":
            is_symbol = True
        elif ch == "}":
            is_symbol = False
        elif is_symbol and not is_reminder and ch.upper() in COLOR_LETTERS:
            found.add(ch.upper())
    return found


def colors_from_script(mana_cost: str, types: str, oracle: str) -> tuple[str, ...]:
    """Identidade de cor: custo de mana + símbolos de mana no texto Oracle.

    Igual à engine (CR 207.4): o tipo de terra básica não conta, e palavras de
    cor avulsas no texto também não.
    """
    found: set[str] = set()

    for token in re.split(r"[\s{}]+", (mana_cost or "").strip()):
        if not token:
            continue
        low = token.lower()
        if low in {"no", "cost"}:
            continue
        for ch in token.upper():
            if ch in COLOR_LETTERS:
                found.add(ch)

    found |= colors_from_mana_symbols(oracle)

    return tuple(c for c in COLOR_ORDER if c in found)


class CardIndex:
    """Índice das cartas do engine, cacheado em disco.

    O índice é gerado uma vez a partir do zip de scripts (~35k arquivos) e depois
    carregado de um JSON — as consultas seguintes são instantâneas.
    """

    def __init__(self, cards: dict[str, Card], install_dir: Path):
        self._cards = cards
        self._install_dir = install_dir
        self._by_lower = {name.lower(): card for name, card in cards.items()}

    # ------------------------------------------------------------- construção
    @classmethod
    def build(cls, cards_dir: Path, install_dir: Path) -> "CardIndex":
        zip_path = cards_dir / "cardsfolder.zip"
        if not zip_path.is_file():
            raise FileNotFoundError(f"cardsfolder.zip ausente em {cards_dir}")

        cards: dict[str, Card] = {}
        with zipfile.ZipFile(zip_path) as zf:
            for info in zf.infolist():
                if info.is_dir() or not info.filename.endswith(".txt"):
                    continue
                with zf.open(info) as fh:
                    text = fh.read().decode("utf-8", errors="replace")
                faces = _parse_faces(text)
                if not faces:
                    continue
                head = faces[0]
                name = head.get("Name")
                if not name:
                    continue
                types = head.get("Types") or head.get("Type") or ""
                oracle = head.get("Oracle", "").replace("\\n", "\n")

                # A identidade de cor soma todas as faces (cartas divididas).
                colors: set[str] = set()
                for face in faces:
                    face_oracle = face.get("Oracle", "").replace("\\n", "\n")
                    colors |= set(
                        colors_from_script(
                            face.get("ManaCost", ""),
                            face.get("Types") or face.get("Type") or "",
                            face_oracle,
                        )
                    )

                cards[name] = Card(
                    name=name,
                    entry=info.filename,
                    mana_cost=head.get("ManaCost", ""),
                    types=types,
                    pt=head.get("PT", ""),
                    oracle=oracle,
                    colors=tuple(c for c in COLOR_ORDER if c in colors),
                )
        return cls(cards, install_dir)

    @classmethod
    def load_or_build(cls, cfg: Settings | None = None) -> "CardIndex":
        cfg = cfg or default_settings()
        cfg.ensure_dirs()
        cache = cfg.cache_dir / f"cards-index-{cfg.version}.json"
        if cache.is_file():
            try:
                payload = json.loads(cache.read_text(encoding="utf-8"))
                cards = {
                    name: Card(
                        name=name,
                        entry=item["entry"],
                        mana_cost=item.get("mana_cost", ""),
                        types=item.get("types", ""),
                        pt=item.get("pt", ""),
                        oracle=item.get("oracle", ""),
                        colors=tuple(item.get("colors", ())),
                    )
                    for name, item in payload.items()
                }
                return cls(cards, cfg.install_dir)
            except (OSError, json.JSONDecodeError, KeyError) as exc:
                log.warning("índice de cartas ilegível (%s); refazendo", exc)

        log.info("gerando índice de cartas (34k scripts)...")
        index = cls.build(cfg.cards_dir, cfg.install_dir)
        cache.write_text(
            json.dumps(
                {
                    c.name: {
                        "entry": c.entry,
                        "mana_cost": c.mana_cost,
                        "types": c.types,
                        "pt": c.pt,
                        "oracle": c.oracle,
                        "colors": list(c.colors),
                    }
                    for c in index._cards.values()
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        log.info("índice pronto: %d cartas", len(index._cards))
        return index

    # ------------------------------------------------------------- consultas
    def __len__(self) -> int:
        return len(self._cards)

    @property
    def all_cards(self) -> dict[str, Card]:
        return self._cards

    def get(self, name: str) -> Card | None:
        return self._by_lower.get(name.strip().lower())

    def search(self, query: str, limit: int = 10) -> list[Card]:
        q = query.strip().lower()
        if not q:
            return []
        exact = [c for n, c in self._cards.items() if n.lower() == q]
        if exact:
            return exact[:limit]
        starts = [c for n, c in self._cards.items() if n.lower().startswith(q)]
        if starts:
            return sorted(starts, key=lambda c: len(c.name))[:limit]
        contains = [c for n, c in self._cards.items() if q in n.lower()]
        if contains:
            return sorted(contains, key=lambda c: len(c.name))[:limit]
        names = list(self._cards)
        close = difflib.get_close_matches(q, [n.lower() for n in names], n=limit, cutoff=0.75)
        by_lower = {c.name.lower(): c for c in self._cards.values()}
        return [by_lower[n] for n in close if n in by_lower]

    def script_text(self, name: str) -> str | None:
        """Texto bruto do script da carta (a implementação real na engine)."""
        card = self.get(name)
        if card is None:
            matches = self.search(name, limit=1)
            if not matches:
                return None
            card = matches[0]
        zip_path = self._install_dir / "res" / "cardsfolder" / "cardsfolder.zip"
        if not zip_path.is_file():
            return None
        with zipfile.ZipFile(zip_path) as zf:
            try:
                return zf.read(card.entry).decode("utf-8", errors="replace")
            except KeyError:
                return None


# ------------------------------------------------------------------ formatos
@dataclass
class FormatDef:
    name: str
    type: str = ""
    subtype: str = ""
    order: int = 0
    banned: tuple[str, ...] = ()
    path: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type,
            "subtype": self.subtype,
            "banned_count": len(self.banned),
            "banned": list(self.banned),
        }


def load_formats(formats_dir: Path) -> dict[str, FormatDef]:
    """Lê ``res/formats/**/*.txt`` — nome, tipo e lista de banidos."""
    formats: dict[str, FormatDef] = {}
    if not formats_dir.is_dir():
        return formats
    for path in sorted(formats_dir.rglob("*.txt")):
        if "Archived" in path.parts:
            continue
        name = ""
        ftype = ""
        subtype = ""
        order = 0
        banned: list[str] = []
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("[") or not line:
                continue
            key, _, value = line.partition(":")
            key = key.strip()
            value = value.strip()
            if key == "Name":
                name = value
            elif key == "Type":
                ftype = value
            elif key == "Subtype":
                subtype = value
            elif key == "Order":
                order = int(value) if value.isdigit() else 0
            elif key == "Banned":
                banned = [b.strip() for b in value.split(";") if b.strip()]
        if name:
            formats[name.lower()] = FormatDef(
                name=name,
                type=ftype,
                subtype=subtype,
                order=order,
                banned=tuple(banned),
                path=str(path),
            )
    return formats


def list_ai_profiles(ai_dir: Path) -> list[str]:
    if not ai_dir.is_dir():
        return []
    return sorted(p.stem for p in ai_dir.glob("*.ai"))
