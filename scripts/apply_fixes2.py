"""Segunda rodada de correcoes: terra com verde no deck da Alela, nome completo de
carta dividida no deck da Moon Girl e renomeacao do folder da Anafenza
(a Anafenza hoje custa {W}{B}{G} — a identidade mudou em 2023)."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(r"C:\mtg32decks")
SRC_FMT = "LigaMagic (menor preco entre as impressoes, variante Normal)"
BASICS = {"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes"}

SWAPS = {
    "Alela, Artful Provocateur - Three Color WUB Commander 10": {
        "Tranquil Expanse": ("Tranquil Cove", 0.09),
    },
    "Moon Girl and Devil Dinosaur - Simic Commander 10": {
        "Binding Geist": ("Binding Geist // Spectral Binding", None),  # so renome; preco mantido
    },
}

RENAME = {
    "Anafenza, the Foremost - Abzan Commander 10":
        "Anafenza, the Foremost - Three Color WBG Commander 10",
}


def main() -> int:
    for folder_name, spec in SWAPS.items():
        folder = ROOT / folder_name
        list_file = next(p for p in folder.glob("*.txt") if "Precos" not in p.name)
        price_file = folder / "Precos por carta.txt"

        lines = list_file.read_text(encoding="utf-8").splitlines()
        plines = price_file.read_text(encoding="utf-8").splitlines()

        new_lines = []
        for line in lines:
            qty, _, name = line.partition(" ")
            name = name.strip()
            if name in spec:
                replacement, price = spec[name]
                new_lines.append(f"{qty} {replacement}")
                # atualiza a linha de preco correspondente
                for i, pl in enumerate(plines):
                    if pl.startswith(name + "\t"):
                        if price is None:
                            plines[i] = pl.replace(name, replacement, 1)
                        else:
                            plines[i] = f"{replacement}\t{price:.2f}\t{SRC_FMT}"
                        break
                continue
            new_lines.append(line)

        list_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        price_file.write_text("\n".join(plines) + "\n", encoding="utf-8")
        print(f"corrigido: {folder_name}")

        # recalcula os totais do arquivo de precos
        recompute_totals(price_file, new_lines)

    for old, new in RENAME.items():
        old_dir = ROOT / old
        if not old_dir.is_dir():
            print(f"AVISO: {old} nao existe")
            continue
        for f in old_dir.iterdir():
            if old in f.name:
                f.rename(f.with_name(f.name.replace(old, new)))
        old_dir.rename(ROOT / new)
        # atualiza a identidade de cor no guia
        md = next((p for p in (ROOT / new).glob("*.md")), None)
        if md:
            text = md.read_text(encoding="utf-8")
            text = re.sub(r"\*\*Identidade de cor:\*\*\s*\S+", "**Identidade de cor:** WBG", text, count=1)
            text = re.sub(r"Nenhuma carta fora da identidade de cor \S+",
                          "Nenhuma carta fora da identidade de cor WBG", text)
            md.write_text(text, encoding="utf-8")
        print(f"renomeado: {old} -> {new}")
    return 0


def recompute_totals(price_file: Path, deck_lines: list[str]) -> None:
    lines = price_file.read_text(encoding="utf-8").splitlines()
    prices: dict[str, float] = {}
    for line in lines:
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0] not in {"Carta", ""}:
            try:
                prices[parts[0].strip()] = float(parts[1].replace(",", "."))
            except ValueError:
                pass
    commander = ""
    total = 0.0
    cmd_price = 0.0
    basics = 0
    for line in deck_lines:
        qty, _, name = line.partition(" ")
        name = name.strip()
        if not commander:
            commander = name
        if name in BASICS:
            basics += int(qty)
            continue
        price = prices.get(name, 0.0)
        if name == commander:
            cmd_price = price
        else:
            total += price
    out = []
    for line in lines:
        if line.startswith("TOTAL das 99"):
            out.append(f"TOTAL das 99 cartas nao-comandante (nao-basicas): R$ {total:.2f}   |  teto: R$ 10,00")
        elif line.startswith("Comandante ("):
            out.append(f"Comandante ({commander}): R$ {cmd_price:.2f}   |  teto: R$ 5,00")
        elif line.startswith("TOTAL geral"):
            out.append(f"TOTAL geral do deck: R$ {total + cmd_price:.2f}")
        elif line.startswith("Terrenos basicos:"):
            out.append(f"Terrenos basicos: {basics} (de graca no orcamento, mas contam nas 100 cartas)")
        else:
            out.append(line)
    price_file.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"   totais: 99 = R$ {total:.2f} | comandante = R$ {cmd_price:.2f} | basics = {basics}")


if __name__ == "__main__":
    raise SystemExit(main())
