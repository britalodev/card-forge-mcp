"""Normaliza a formatacao dos guias/precos: decimal pt-BR e identidade de cor vazia."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(r"C:\mtg32decks")

#: Commander incolor -> rotulo proprio
CI_FIX = {
    "Clara Oswald - Colorless Commander 10": "incolor",
    "Mishra, Eminent One - Grixis Commander 10": "UBR",
}


def ptbr(value: str) -> str:
    """'6.80' -> '6,80' (mantem inteiros como '7')."""
    if "." not in value:
        return value
    return value.replace(".", ",")


def fix_numbers(text: str) -> str:
    # "R$ 6.80" -> "R$ 6,80" (sem mexer em "R$ 10,00" nem em datas)
    text = re.sub(r"R\$ (\d+)\.(\d{2})", lambda m: f"R$ {m.group(1)},{m.group(2)}", text)
    # "TOTAL geral do deck: R$ 8.87" -> virgula
    text = re.sub(r"(R\$ [\d,]+)\.(\d{2})", lambda m: f"{m.group(1)},{m.group(2)}", text)
    # coluna de preco: "Carta\t0.05\t" -> "0,05"
    text = re.sub(r"\t(\d+)\.(\d{2})\t", lambda m: f"\t{m.group(1)},{m.group(2)}\t", text)
    # totais em linha "TOTAL das 99 ...: R$ 6.80" (ja tratado acima)
    return text


def main() -> int:
    changed = 0
    for folder in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        for path in folder.iterdir():
            if path.suffix.lower() not in {".md", ".txt"} or "Precos" not in path.name and path.suffix.lower() == ".md":
                if path.suffix.lower() not in {".md", ".txt"}:
                    continue
            if path.name.lower().startswith("precos") and path.suffix.lower() == ".txt":
                # arquivo de precos: normaliza so a coluna numerica
                lines = path.read_text(encoding="utf-8").splitlines()
                out = []
                for line in lines:
                    parts = line.split("\t")
                    if len(parts) >= 2 and re.fullmatch(r"\d+\.\d{2}", parts[1].strip()):
                        parts[1] = parts[1].replace(".", ",")
                    out.append("\t".join(parts))
                new = "\n".join(out) + "\n"
            else:
                new = fix_numbers(path.read_text(encoding="utf-8"))

            # identidade de cor vazia
            if folder.name in CI_FIX and path.suffix.lower() == ".md":
                new = re.sub(
                    r"\*\*Identidade de cor:\*\*\s*",
                    f"**Identidade de cor:** {CI_FIX[folder.name]}  ",
                    new,
                    count=1,
                )

            if new != path.read_text(encoding="utf-8"):
                path.write_text(new, encoding="utf-8")
                changed += 1
                print(f"normalizado: {path.name} ({folder.name[:36]})")
    print(f"\n{changed} arquivos ajustados")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
