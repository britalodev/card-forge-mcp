"""Busca candidatos baratos por identidade de cor, para consertar decks.

Filtra: legais em Commander, nao banidas, presentes na engine Card-Forge,
identidade de cor dentro do alvo e preco USD (Scryfall) dentro do teto.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from card_forge_mcp.cards import CardIndex, load_formats  # noqa: E402
from card_forge_mcp.config import settings  # noqa: E402

SF_DB = Path.home() / ".cache" / "scryfall-bulk" / "scryfall.sqlite3"


def norm_name(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower().replace("’", "'"))
    without = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", without)).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ci", required=True, help="identidade de cor alvo, ex.: WUB / WBG")
    ap.add_argument("--max-usd", type=float, default=0.35)
    ap.add_argument("--type", default="", help="filtro: creature|artifact|enchantment|instant|sorcery|land")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--exclude", default="", help="nomes a excluir, separados por ;")
    ap.add_argument("--min-mana", type=float, default=0.0)
    ap.add_argument("--max-mana", type=float, default=99.0)
    ap.add_argument("--keyword", default="", help="filtro por palavra no texto Oracle")
    args = ap.parse_args()

    cfg = settings()
    conn = sqlite3.connect(f"file:{SF_DB}?mode=ro", uri=True)
    index = CardIndex.load_or_build(cfg)
    formats = load_formats(cfg.formats_dir)
    banned = {b.lower() for b in formats["commander"].banned}
    target = set(args.ci.upper())
    exclude = {norm_name(x) for x in args.exclude.split(";") if x.strip()}

    type_filter = {
        "creature": ["creature"],
        "artifact": ["artifact"],
        "enchantment": ["enchantment"],
        "instant": ["instant"],
        "sorcery": ["sorcery"],
        "land": ["land"],
    }.get(args.type.lower(), [])

    # Preço = MENOR entre as impressões (equivalente ao "menor preço" da LigaMagic).
    rows = conn.execute(
        "SELECT c.name, c.color_identity, c.type_line, c.oracle_text, c.edhrec_rank, c.cmc, "
        "       MIN(p.usd) "
        "FROM card c JOIN printing p ON p.oracle_id = c.oracle_id "
        "WHERE c.type_line NOT LIKE 'Token%' AND c.name NOT LIKE '%//%' AND p.usd IS NOT NULL "
        "GROUP BY c.oracle_id"
    ).fetchall()

    out = []
    for name, ci_raw, type_line, oracle, edhrec, cmc, usd in rows:
        if norm_name(name) in exclude:
            continue
        if name.lower() in banned:
            continue
        ci = set(filter(None, (ci_raw or "").split(",")))
        if not ci <= target:
            continue
        if type_filter and not any(t in (type_line or "").lower() for t in type_filter):
            continue
        if not (args.min_mana <= (cmc or 0) <= args.max_mana):
            continue
        if args.keyword and args.keyword.lower() not in (oracle or "").lower():
            continue
        usd = float(usd)
        if usd > args.max_usd:
            continue
        if index.get(name) is None:
            continue  # precisa existir na engine
        out.append(
            {
                "name": name,
                "usd": usd,
                "ci": "".join(sorted(ci)),
                "type": type_line,
                "mana": cmc,
                "oracle": (oracle or "").replace("\n", " ")[:110],
                "edback": edhrec,
            }
        )

    out.sort(key=lambda c: (c["usd"], c["edback"] if c["edback"] is not None else 99999))
    for c in out[: args.limit]:
        print(
            f"{c['usd']:>6.2f} m{c['mana']:<5} {c['ci']:<5} {c['name'][:34]:<36} "
            f"{c['type'][:38]:<40} {c['oracle'][:56]}"
        )
    print(f"\n({len(out)} candidatos)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
