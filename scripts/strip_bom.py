"""Remove BOM UTF-8 de todos os arquivos de texto em uma arvore de pastas."""

from __future__ import annotations

import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\mtg32decks")
fixed = 0
for path in root.rglob("*"):
    if not path.is_file() or path.suffix.lower() not in {".txt", ".md", ".csv"}:
        continue
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        path.write_bytes(raw[3:])
        fixed += 1
        print("BOM removido:", path)
print(f"\n{fixed} arquivos ajustados")
