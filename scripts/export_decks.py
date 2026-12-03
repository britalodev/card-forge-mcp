"""Exporta os 32 decks corrigidos para C:\\mtgdecks (convenção da skill).

Pasta: <Comandante> - <Formato>
  - <Comandante> - <Formato>.txt  lista pura, pronta para o Moxfield
  - <Comandante> - <Formato>.md   guia de pilotagem
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

SRC = Path(r"C:\mtg32decks")
DST = Path(r"C:\mtgdecks")
FORMATO = "Commander 10"


def main() -> int:
    DST.mkdir(parents=True, exist_ok=True)
    exportados = []
    for folder in sorted(p for p in SRC.iterdir() if p.is_dir()):
        list_file = next((p for p in folder.glob("*.txt") if "Precos" not in p.name), None)
        md_file = next((p for p in folder.glob("*.md")), None)
        if list_file is None:
            continue
        comandante = list_file.read_text(encoding="utf-8").splitlines()[0].split(" ", 1)[1].strip()
        nome = f"{comandante} - {FORMATO}"
        destino = DST / nome
        destino.mkdir(parents=True, exist_ok=True)

        # lista pura (sem alteracoes de cor, como a pasta original)
        shutil.copy2(list_file, destino / f"{nome}.txt")
        if md_file:
            texto = md_file.read_text(encoding="utf-8")
            texto = re.sub(rf"^# .*$", f"# {nome}", texto, count=1, flags=re.M)
            (destino / f"{nome}.md").write_text(texto, encoding="utf-8")
        exportados.append({"comandante": comandante, "pasta": nome, "origem": folder.name})

    print(f"{len(exportados)} decks exportados para {DST}")
    for e in exportados:
        print(f"  {e['pasta']}")
    Path(__file__).resolve().parents[1].joinpath("export_decks.json").write_text(
        json.dumps(exportados, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
