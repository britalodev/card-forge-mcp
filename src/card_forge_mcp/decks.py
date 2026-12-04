"""Decks: leitura de listas de texto, escrita de ``.dck`` e checagem de legalidade.

O formato de lista é o do Moxfield/``mtg32decks``: uma linha por carta, ``<qtd> <Nome>``.
O ``.dck`` é o formato nativo da engine (Forge) — seções ``[metadata]``, ``[Commander]``
e ``[Main]``, sem BOM (o parser da engine exige ``[`` no início da linha).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .cards import BASIC_LAND_TYPE, Card, CardIndex

#: ``4 Nome da Carta (SET)`` — o set entre parênteses é opcional.
_LIST_LINE = re.compile(r"^\s*(\d+)\s+(.+?)\s*$")
_SET_SUFFIX = re.compile(r"\s*\(([^()]+)\)\s*$")


@dataclass
class Deck:
    """Um deck em memória."""

    name: str = "Deck"
    commander: str = ""
    entries: dict[str, int] = field(default_factory=dict)
    sets: dict[str, str] = field(default_factory=dict)

    # -------------------------------------------------------------- parsing
    @classmethod
    def from_list(cls, text: str, name: str = "Deck", commander: str | None = None) -> "Deck":
        """Lê uma lista ``<qtd> <Nome>``.

        ``commander=None`` usa a primeira carta da lista como comandante (a convenção
        das listas do ``mtg32decks``); ``commander=""`` força deck sem comandante.
        """
        entries: dict[str, int] = {}
        sets: dict[str, str] = {}
        order: list[str] = []

        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            m = _LIST_LINE.match(line)
            if not m:
                continue
            count = int(m.group(1))
            card = m.group(2).strip()
            set_code = ""
            sm = _SET_SUFFIX.search(card)
            if sm:
                set_code = sm.group(1).strip()
                card = card[: sm.start()].strip()
            if not card:
                continue
            if card not in entries:
                order.append(card)
                entries[card] = 0
                if set_code:
                    sets[card] = set_code
            entries[card] += count

        if commander is None:
            commander = order[0] if order else ""
        if commander and commander in entries:
            # o comandante é uma das cartas da lista, mas conta uma vez só
            entries.pop(commander, None)
            sets.pop(commander, None)

        return cls(name=name, commander=commander, entries=entries, sets=sets)

    @classmethod
    def from_file(cls, path: Path | str, name: str | None = None) -> "Deck":
        p = Path(path)
        # utf-8-sig: tolera BOM (que quebraria a primeira linha da lista).
        text = p.read_text(encoding="utf-8-sig", errors="replace")
        return cls.from_list(text, name=name or p.stem)

    @classmethod
    def from_dck(cls, path: Path | str) -> "Deck":
        """Lê um ``.dck`` (formato nativo da engine)."""
        p = Path(path)
        return cls.from_dck_text(p.read_text(encoding="utf-8", errors="replace"), name=p.stem)

    @classmethod
    def from_dck_text(cls, text: str, name: str = "Deck") -> "Deck":
        """Lê o conteúdo de um ``.dck``."""
        deck_name = name
        commander = ""
        main: dict[str, int] = {}
        section = ""
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().lower()
                continue
            if section == "metadata":
                key, _, value = line.partition("=")
                if key.strip().lower() == "name":
                    deck_name = value.strip()
                continue
            if section == "commander":
                m = _LIST_LINE.match(line)
                if m and not commander:
                    commander = m.group(2).strip()
                continue
            if section in {"main", "deck"}:
                m = _LIST_LINE.match(line)
                if m:
                    card = m.group(2).strip()
                    main[card] = main.get(card, 0) + int(m.group(1))
        return cls(name=deck_name, commander=commander, entries=main)

    # ------------------------------------------------------------- consultas
    @property
    def main_count(self) -> int:
        return sum(self.entries.values())

    @property
    def total_count(self) -> int:
        return self.main_count + (1 if self.commander else 0)

    def all_cards(self) -> list[str]:
        cards = list(self.entries)
        if self.commander:
            cards.insert(0, self.commander)
        return cards

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "commander": self.commander,
            "main_count": self.main_count,
            "total_count": self.total_count,
            "distinct_main": len(self.entries),
            "cards": [{"name": k, "count": v} for k, v in self.entries.items()],
        }

    # -------------------------------------------------------------- escrita
    def to_dck(self, deck_type: str = "Commander") -> str:
        """Serializa no formato ``.dck`` da engine."""
        lines = [
            "[metadata]",
            f"Name={self.name}",
            f"Deck Type={deck_type}",
            "",
        ]
        if self.commander:
            lines += ["[Commander]", f"1 {self.commander}", ""]
        lines.append("[Main]")
        for card, count in self.entries.items():
            lines.append(f"{count} {card}")
        return "\n".join(lines) + "\n"

    def write_dck(self, path: Path | str, deck_type: str = "Commander") -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        # Sem BOM: o parser da engine lê "[metadata]" como nome de seção.
        p.write_text(self.to_dck(deck_type), encoding="utf-8", newline="\n")
        return p


# ------------------------------------------------------------- legalidade
@dataclass
class Problem:
    severity: str
    code: str
    message: str
    cards: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "cards": self.cards,
        }


def _basic_land(name: str, index: CardIndex | None) -> bool:
    if index is not None:
        card = index.get(name)
        if card is not None:
            return card.is_basic_land
    return name.strip().lower() in {
        "plains",
        "island",
        "swamp",
        "mountain",
        "forest",
        "wastes",
    }


def check_deck(
    deck: Deck,
    index: CardIndex | None = None,
    banned: tuple[str, ...] = (),
    format_name: str = "Commander",
) -> dict[str, Any]:
    """Checagem de legalidade — a mesma estrutura de regras da engine.

    Cobre o que a engine checa em modo Commander: tamanho, singleton, lista de
    banidos e identidade de cor. A checagem de cor aqui é aproximada (custo de
    mana + palavras de cor); a versão autoritativa é a da engine via bridge.
    """
    problems: list[Problem] = []
    banned_set = {b.strip().lower() for b in banned}

    # -- tamanho
    if format_name.lower() == "commander":
        if deck.total_count != 100:
            problems.append(
                Problem(
                    "error",
                    "size",
                    f"Commander tem 100 cartas (comandante incluso); este deck tem {deck.total_count}.",
                )
            )
    else:
        if deck.main_count < 60:
            problems.append(
                Problem(
                    "error",
                    "size",
                    f"{format_name} exige ao menos 60 cartas no main deck; este tem {deck.main_count}.",
                )
            )

    # -- commander presente e válido
    if format_name.lower() == "commander":
        if not deck.commander:
            problems.append(Problem("error", "commander", "Deck sem comandante."))
        elif index is not None:
            card = index.get(deck.commander)
            if card is None:
                problems.append(
                    Problem("error", "commander_unknown", f"Comandante '{deck.commander}' não existe no engine.")
                )
            elif not card.is_legendary:
                problems.append(
                    Problem(
                        "error",
                        "commander_type",
                        f"'{deck.commander}' ({card.types}) não é uma criatura lendária.",
                    )
                )

    # -- singleton
    duplicates = [
        name for name, count in deck.entries.items() if count > 1 and not _basic_land(name, index)
    ]
    if duplicates:
        problems.append(
            Problem(
                "error",
                "singleton",
                "Cartas repetidas (o formato Commander exige singleton, exceto terras básicas).",
                sorted(duplicates),
            )
        )

    # -- lista de banidos
    banned_found = [
        name
        for name in deck.all_cards()
        if name.strip().lower() in banned_set
    ]
    if banned_found:
        problems.append(
            Problem(
                "error",
                "banned",
                f"Cartas na lista de banidos do formato {format_name}.",
                sorted(banned_found),
            )
        )

    # -- identidade de cor
    # Regra oficial de Commander: a identidade de cor do deck tem de ser subconjunto
    # da do comandante, mas terras básicas não restringem (elapsed são sempre jogáveis).
    # A engine (Forge), porém, conta a cor das terras básicas e marca o deck como
    # ilegal — por isso o veredito da engine é reportado à parte.
    if index is not None and deck.commander:
        cmd = index.get(deck.commander)
        if cmd is not None:
            cmd_colors = set(cmd.colors)
            offenders: list[str] = []
            for name in deck.all_cards():
                if _basic_land(name, index):
                    continue
                card = index.get(name)
                if card is None:
                    continue
                extra = set(card.colors) - cmd_colors
                if extra:
                    offenders.append(f"{name} ({''.join(sorted(extra))})")
            if offenders:
                problems.append(
                    Problem(
                        "error",
                        "color_identity",
                        "Cartas fora da identidade de cor do comandante.",
                        sorted(offenders),
                    )
                )

    unknown = []
    if index is not None:
        unknown = [name for name in deck.all_cards() if index.get(name) is None]

    return {
        "deck": deck.name,
        "format": format_name,
        "legal": not any(p.severity == "error" for p in problems),
        "total_cards": deck.total_count,
        "main_cards": deck.main_count,
        "commander": deck.commander,
        "problems": [p.as_dict() for p in problems],
        "cards_not_in_engine": sorted(unknown),
    }


# ------------------------------------------------- listas prontas (mtg32decks)
def load_deck_folder(folder: Path | str) -> Deck:
    """Carrega um deck de uma pasta com ``<Nome>.txt`` (lista) e guias auxiliares.

    A primeira linha da lista é o comandante (convenção do ``mtg32decks``).
    """
    folder = Path(folder)
    candidates = [
        p
        for p in sorted(folder.glob("*.txt"))
        if not p.name.lower().startswith("precos")
    ]
    if not candidates:
        raise FileNotFoundError(f"nenhuma lista de deck em {folder}")
    deck = Deck.from_file(candidates[0], name=folder.name)
    return deck


def resolve_deck(spec: str, default_name: str = "Deck") -> Deck:
    """Aceita caminho de lista ``.txt``, pasta (formato ``mtg32decks``), ``.dck``
    ou a própria lista em texto."""
    raw = spec.strip()
    if not raw:
        raise ValueError("deck vazio")

    path = Path(raw)
    try:
        if path.is_dir():
            return load_deck_folder(path)
        if path.is_file():
            if path.suffix.lower() == ".dck":
                return Deck.from_dck(path)
            return Deck.from_file(path, name=path.parent.name if path.parent.name else path.stem)
    except OSError:
        # Sondar o filesystem com um nome invalido (lista inline longa) estoura
        # o ENAMETOOLONG do Linux (errno 36), que o pathlib nao ignora: aqui
        # seguimos para a lista inline.
        pass

    # lista inline: linhas "<qtd> <Nome>"
    if "\n" in raw or _LIST_LINE.match(raw):
        return Deck.from_list(raw, name=default_name)

    raise FileNotFoundError(f"deck não encontrado: {spec}")
