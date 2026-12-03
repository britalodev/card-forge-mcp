"""Auditoria completa dos decks do mtx32decks: legalidade, identidade de cor,
implementação na engine, legalidade no Commander (Scryfall) e orçamento.

Usa o índice local do Scryfall (mesma fonte do MCP scryfall-bulk) para as
checagens em massa e o card-forge para a engine.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from card_forge_mcp.cards import CardIndex, load_formats  # noqa: E402
from card_forge_mcp.config import settings  # noqa: E402
from card_forge_mcp.decks import Deck, check_deck, load_deck_folder  # noqa: E402

SF_DB = Path.home() / ".cache" / "scryfall-bulk" / "scryfall.sqlite3"

#: Terras básicas: não entram no orçamento nem restringem a identidade de cor.
#: O Scryfall marca basic lands como "not_legal" em Commander porque elas não fazem
#: parte do pool do formato — não porque sejam proibidas no deck.
BASIC_LANDS = {"plains", "island", "swamp", "mountain", "forest", "wastes"}


def norm_name(text: str) -> str:
    """Mesma normalização do scryfall-bulk (sem acentos nem pontuação)."""
    decomposed = unicodedata.normalize("NFKD", text.lower().replace("’", "'"))
    without = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", without)).strip()


def sf_lookup(conn: sqlite3.Connection, name: str) -> dict | None:
    """Busca a carta real (ignora tokens, que colidem em nome com cartas normais)."""
    key = norm_name(name)
    rows = conn.execute(
        "SELECT name, color_identity, legalities, type_line, oracle_text, prices "
        "FROM card WHERE name_norm = ?",
        (key,),
    ).fetchall()
    if not rows and "//" in name:
        # split card: a lista pode trazer só a primeira metade
        rows = conn.execute(
            "SELECT name, color_identity, legalities, type_line, oracle_text, prices "
            "FROM card WHERE name_norm LIKE ?",
            (key + "%",),
        ).fetchall()
    if not rows:
        return None

    def score(row) -> tuple:
        is_token = 1 if (row[3] or "").lower().startswith("token") else 0
        exact = 0 if norm_name(row[0]) == key else 1
        return (is_token, exact)

    row = sorted(rows, key=score)[0]
    legalities = json.loads(row[2] or "{}")
    return {
        "name": row[0],
        "color_identity": set(filter(None, (row[1] or "").split(","))),
        "legalities": legalities,
        "type_line": row[3] or "",
        "oracle_text": row[4] or "",
        "prices": json.loads(row[5] or "{}"),
    }


def is_basic_land(sf: dict | None, name: str) -> bool:
    if sf and re.match(r"^Basic\s+Land", sf["type_line"], re.I):
        return True
    return name.strip().lower() in BASIC_LANDS


def sf_is_commander_legal(sf: dict) -> bool:
    return sf["legalities"].get("commander") == "legal"


def parse_price_file(path: Path) -> dict:
    """Extrai o orçamento do arquivo 'Precos por carta.txt'."""
    if not path.is_file():
        return {}
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        card = parts[0].strip()
        try:
            price = float(parts[1].strip().replace("R$", "").replace(",", "."))
        except ValueError:
            continue
        if card.lower() in {"carta", ""} or card.lower().startswith("deck"):
            continue
        rows.append((card, price, parts[2].strip() if len(parts) > 2 else ""))
    return {"rows": rows}


def folder_combo(folder_name: str) -> str | None:
    """Extrai a combinação de cores do nome da pasta (ex.: 'Four Color WUBG')."""
    m = re.search(r"((?:Four|Five|Three|Two)\s+Color)\s+([WUBRG]{3,5})", folder_name)
    if m:
        return m.group(2)
    m = re.search(r"\b(Mono|Mono-?Color)\s+(White|Blue|Black|Red|Green)\b", folder_name, re.I)
    if m:
        return {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}[
            m.group(2).lower()
        ]
    m = re.search(r"\b(Abzan|Jeskai|Golgari|Rakdos|Mardu|Sultai|Esper|Grixis|Rakdos|Izzet|Jeskai|Azorius|Boros|Dimir|Abzan|5c)\b", folder_name)
    if m:
        return {
            "Abzan": "BUG",
            "Jeskai": "URW",
            "Golgari": "BG",
            "Rakdos": "BR",
            "Mardu": "BRW",
            "Sultai": "BG U".replace(" ", ""),
            "Esper": "WBU",
            "Grixis": "UBR",
            "Izzet": "UR",
            "Azorius": "WU",
            "Boros": "RW",
            "Dimir": "UB",
            "5c": "WUBRG",
        }.get(m.group(1))
    return None


def main() -> int:
    cfg = settings()
    conn = sqlite3.connect(f"file:{SF_DB}?mode=ro", uri=True)
    index = CardIndex.load_or_build(cfg)
    formats = load_formats(cfg.formats_dir)
    banned = set(b.lower() for b in formats["commander"].banned)

    root = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\mtg32decks")
    out = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        deck = load_deck_folder(folder)
        cmd_name = deck.commander

        # --- cor pelo Scryfall (oficial) ---
        cmd_sf = sf_lookup(conn, cmd_name)
        cmd_ci = set(cmd_sf["color_identity"]) if cmd_sf else set()

        deck_ci: set[str] = set()
        off_color: list[str] = []
        unknown_sf: list[str] = []
        not_commander_legal: list[str] = []
        not_in_engine: list[str] = []
        duplicates: list[str] = []

        for name, count in deck.entries.items():
            if count > 1 and not is_basic_land(sf_lookup(conn, name), name):
                duplicates.append(f"{name} x{count}")

            sf = sf_lookup(conn, name)
            if sf is None:
                unknown_sf.append(name)
                continue
            if is_basic_land(sf, name):
                continue  # basic lands: livres no orçamento e na identidade de cor
            ci = set(sf["color_identity"])
            deck_ci |= ci
            if not sf_is_commander_legal(sf):
                not_commander_legal.append(name)
            if ci - cmd_ci:
                off_color.append(f"{name} ({''.join(sorted(ci - cmd_ci))})")

            if index.get(name) is None:
                not_in_engine.append(name)

        # --- engine ---
        engine_check = check_deck(deck, index=index, banned=tuple(formats["commander"].banned),
                                  format_name="Commander")

        # --- orçamento ---
        price_info = parse_price_file(folder / "Precos por carta.txt")
        rows = price_info.get("rows", [])
        cmd_price = 0.0
        total = 0.0
        for card, price, src in rows:
            if card.strip().lower() == cmd_name.strip().lower():
                cmd_price = max(cmd_price, price)
            elif card.strip().lower() not in BASIC_LANDS:
                total += price
        # cartas não listadas no arquivo de preços contam como preço desconhecido
        listed = {c.strip().lower() for c, _, _ in rows}
        unpriced = [
            n for n in deck.all_cards()
            if n.strip().lower() not in listed
        ]

        combo = folder_combo(folder.name)
        combo_ok = None
        if combo:
            combo_ok = deck_ci <= set(combo)

        out.append(
            {
                "pasta": folder.name,
                "comandante": cmd_name,
                "cartas": deck.total_count,
                "main": deck.main_count,
                "ci_comandante": "".join(sorted(cmd_ci)),
                "ci_deck": "".join(sorted(deck_ci)),
                "ci_pasta": combo,
                "ci_ok_vs_comandante": not off_color,
                "ci_ok_vs_pasta": combo_ok,
                "fora_de_cor": off_color,
                "duplicadas": duplicates,
                "banidas": [n for n in deck.all_cards() if n.strip().lower() in banned],
                "invalidas_commander": not_commander_legal,
                "desconhecidas_scryfall": unknown_sf,
                "ausentes_engine": not_in_engine,
                "orcamento_99": round(total, 2),
                "orcamento_comandante": round(cmd_price, 2),
                "sem_preco": unpriced,
                "engine_legal": engine_check["legal"],
                "engine_problemas": [p["code"] for p in engine_check["problems"]],
            }
        )

    Path(__file__).resolve().parents[1].joinpath("audit_decks.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"{'deck':<44}{'cart':>5}{'CI cmd':>8}{'CI deck':>9}{'pasta':>7}"
          f"{'orç99':>8}{'orçcmd':>8}  problemas")
    print("-" * 135)
    for r in out:
        probs = []
        if r["fora_de_cor"]:
            probs.append(f"FORA-DE-COR({len(r['fora_de_cor'])})")
        if r["duplicadas"]:
            probs.append(f"DUP({len(r['duplicadas'])})")
        if r["banidas"]:
            probs.append(f"BANIDA({len(r['banidas'])})")
        if r["invalidas_commander"]:
            probs.append(f"FORA-CMD({len(r['invalidas_commander'])})")
        if r["ausentes_engine"]:
            probs.append(f"FORA-ENGINE({len(r['ausentes_engine'])})")
        if r["orcamento_99"] > 10.0:
            probs.append(f"ORC99={r['orcamento_99']}")
        if r["orcamento_comandante"] > 5.0:
            probs.append(f"ORCCMD={r['orcamento_comandante']}")
        if r["sem_preco"]:
            probs.append(f"SEM-PRECO({len(r['sem_preco'])})")
        if r["ci_ok_vs_pasta"] is False:
            probs.append("CI!=PASTA")
        if not probs:
            probs.append("OK")
        print(
            f"{r['comandante'][:42]:<44}{r['cartas']:>5}{r['ci_comandante']:>8}"
            f"{r['ci_deck']:>9}{str(r['ci_pasta'] or '-'):>7}"
            f"{r['orcamento_99']:>8.2f}{r['orcamento_comandante']:>8.2f}  {', '.join(probs)}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
