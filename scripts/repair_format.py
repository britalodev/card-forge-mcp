"""Repara as linhas juntadas pela normalizacao e aplica o decimal pt-BR nos totais."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(r"C:\mtg32decks")


def main() -> int:
    for folder in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        # --- .md: desfaz a juncao de linhas do campo "Identidade de cor"
        md = next((p for p in folder.glob("*.md")), None)
        if md:
            t = md.read_text(encoding="utf-8")
            novo = re.sub(
                r"(\*\*Identidade de cor:\*\*\s*\S+)\s{2}(\*\*Terrenos:\*\*)",
                r"\1  \n\2",
                t,
            )
            # decimal pt-BR em todo o resto
            novo = re.sub(r"R\$ (\d+)\.(\d{2})", lambda m: f"R$ {m.group(1)},{m.group(2)}", novo)
            if novo != t:
                md.write_text(novo, encoding="utf-8")
                print(f"reparado: {md.name}")

        # --- Precos: totais em decimal pt-BR
        pf = folder / "Precos por carta.txt"
        if pf.is_file():
            t = pf.read_text(encoding="utf-8")
            novo = re.sub(r"R\$ (\d+)\.(\d{2})", lambda m: f"R$ {m.group(1)},{m.group(2)}", t)
            if novo != t:
                pf.write_text(novo, encoding="utf-8")
                print(f"reparado: {pf.name} ({folder.name[:34]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
