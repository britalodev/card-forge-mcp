"""Verifica uma lista de cartas: Scryfall (CI, legalidade, USD) + engine Card-Forge."""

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

SF_DB = Path.home() / ".cache" / "scryfall-bulk" / "scryfall.sqlite3"


def norm_name(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower().replace("’", "'"))
    without = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", without)).strip()


def main() -> int:
    names = [n.strip() for n in " ".join(sys.argv[1:]).split("|") if n.strip()]
    cfg = settings()
    conn = sqlite3.connect(f"file:{SF_DB}?mode=ro", uri=True)
    index = CardIndex.load_or_build(cfg)
    formats = load_formats(cfg.formats_dir)
    banned = {b.lower() for b in formats["commander"].banned}

    for name in names:
        rows = conn.execute(
            "SELECT c.oracle_id, c.name, c.color_identity, c.legalities, c.type_line, c.cmc, "
            "       (SELECT MIN(p.usd) FROM printing p WHERE p.oracle_id = c.oracle_id AND p.usd IS NOT NULL) "
            "FROM card c WHERE c.name_norm = ?",
            (norm_name(name),),
        ).fetchall()
        if not rows:
            print(f"{name[:38]:<40} NAO ENCONTRADO NO SCRYFALL")
            continue
        rows = [r for r in rows if not (r[4] or "").lower().startswith("token")] or rows
        row = rows[0]
        ci = "".join(sorted(set(filter(None, (row[2] or "").split(",")))))
        legal = json.loads(row[3] or "{}")
        usd = row[6]
        in_engine = index.get(row[1]) is not None
        flags = []
        if row[1].lower() in banned:
            flags.append("BANIDA")
        if legal.get("commander") != "legal":
            flags.append(f"CMD={legal.get('commander')}")
        if not in_engine:
            flags.append("FORA-ENGINE")
        print(
            f"{row[1][:36]:<38} CI={ci:<6} m{row[5] or 0:<5} usd={str(usd):<6} "
            f"{(row[4] or '')[:34]:<36} {','.join(flags) or 'ok'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
