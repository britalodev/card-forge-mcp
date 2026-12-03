"""Aplica as correcoes de legalidade/identidade de cor nos decks do mtx32decks.

Trocas definidas em FIXES. Cada entrada:
    "pasta": {"sai": "entra", ...}          troca de carta (mesma posicao na lista)
    "pasta": {"__basicas__": {...}}         redistribuicao de terras basicas
Precos novos vem de PRICE_NEW (LigaMagic, menor preco entre impressoes, variante Normal).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(r"C:\mtg32decks")
BACKUP = Path(r"C:\mtg32decks_backup_antes_das_trocas")
SRC_FMT = "LigaMagic (menor preco entre as impressoes, variante Normal)"

# --------------------------------------------------------------- trocas
FIXES: dict[str, dict] = {
    "Alela, Artful Provocateur - Four Color WUBG Commander 10": {
        "__basicas__": {"Forest": ["Plains", "Plains", "Plains", "Island", "Island", "Island", "Swamp", "Swamp"]},
        "Selesnya Guildgate": "Tranquil Expanse",
        "Uktabi Faerie": "Cloud Manta",
        "Maze Skullbomb": "Pewter Golem",
        "Highland Game": "D'Avenant Trapper",
        "Zoo Escapees": "Abzan Skycaptain",
        "Beetleform Mage": "Nimbus of the Isles",
        "Mosscoat Goriak": "Cloudheath Drake",
        "Centaur Courser": "Sandsower",
        "Festerhide Boar": "Silumgar Butcher",
        "Fallaji Excavation": "Isolation Zone",
        "Colossal Dreadmaw": "Benthic Criminologists",
        "Craw Wurm": "Elite Instructor",
    },
    "Teneb, the Harvester - Four Color WBRG Commander 10": {
        "__basicas__": {"Mountain": ["Plains", "Plains", "Plains", "Plains", "Swamp", "Swamp", "Forest", "Forest"]},
        "Gruul Turf": "Tranquil Expanse",
        "Ruinous Gremlin": "Screeching Buzzard",
        "Torpid Moloch": "Sun Sentinel",
        "Precise Strike": "Mighty Leap",
        "Reckless Cohort": "Cavalry Drillmaster",
        "Nef-Crop Entangler": "Phyrexian Rager",
        "Bloodrock Cyclops": "Frontier Mastodon",
        "Deputized Protester": "Alpine Grizzly",
        "Kathari Bomber": "Abzan Skycaptain",
        "Ferrovore": "Cleric of the Forward Order",
        "Balduvian Barbarians": "Topple the Statue",
        "Fearless Halberdier": "Siege Mastodon",
        "Wrecking Crew": "Moorland Inquisitor",
        "Borderland Minotaur": "Warchanter of Mogis",
        "Ill-Tempered Cyclops": "Sultai Scavenger",
        "Demolish": "Solemn Offering",
        "Ogre Gatecrasher": "Broken Wings",
    },
    "Clara Oswald - Colorless Commander 10": {
        "Gold Mine": "Command Tower",
    },
    "Mishra, Eminent One - Grixis Commander 10": {
        "Red Herring": "Terminate",
    },
}

#: Precos confirmados na LigaMagic (BRL, menor preco entre impressoes, variante Normal).
PRICE_NEW: dict[str, float] = {
    "Tranquil Expanse": 0.14, "Cloud Manta": 0.05, "Pewter Golem": 0.05,
    "D'Avenant Trapper": 0.03, "Abzan Skycaptain": 0.06, "Nimbus of the Isles": 0.03,
    "Cloudheath Drake": 0.05, "Sandsower": 0.09, "Silumgar Butcher": 0.05,
    "Isolation Zone": 0.05, "Benthic Criminologists": 0.09, "Elite Instructor": 0.04,
    "Screeching Buzzard": 0.03, "Sun Sentinel": 0.03, "Mighty Leap": 0.03,
    "Cavalry Drillmaster": 0.05, "Phyrexian Rager": 0.08, "Frontier Mastodon": 0.05,
    "Alpine Grizzly": 0.05, "Cleric of the Forward Order": 0.05, "Topple the Statue": 0.03,
    "Siege Mastodon": 0.05, "Moorland Inquisitor": 0.03, "Warchanter of Mogis": 0.02,
    "Sultai Scavenger": 0.05, "Solemn Offering": 0.03, "Broken Wings": 0.04,
    "Command Tower": 1.24, "Terminate": 1.39,
}

#: Renomeacao de pasta (a combinacao de cores do nome era impossivel para o comandante).
RENAME = {
    "Alela, Artful Provocateur - Four Color WUBG Commander 10":
        "Alela, Artful Provocateur - Three Color WUB Commander 10",
    "Teneb, the Harvester - Four Color WBRG Commander 10":
        "Teneb, the Harvester - Three Color WBG Commander 10",
}

BASICS = {"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes"}


def read_list(path: Path) -> list[str]:
    return [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def parse_price_file(path: Path) -> tuple[list[str], list[str], dict[str, float]]:
    """Devolve (cabecalho, linhas de dados, precos por carta)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    header: list[str] = []
    rows: list[str] = []
    prices: dict[str, float] = {}
    in_table = False
    for line in lines:
        if line.startswith("Carta\t"):
            in_table = True
            rows.append(line)
            continue
        if in_table:
            if not line.strip():
                in_table = False
                continue
            rows.append(line)
            parts = line.split("\t")
            if len(parts) >= 2:
                try:
                    prices.setdefault(parts[0].strip(), float(parts[1].replace(",", ".")))
                except ValueError:
                    pass
            continue
        if not rows and not line.startswith("TOTAL"):
            header.append(line)
    return header, rows, prices


def apply_to_deck(folder: Path, spec: dict) -> tuple[list[str], dict[str, float]]:
    """Aplica as trocas na lista; devolve (linhas, precos)."""
    list_file = next(p for p in folder.glob("*.txt") if "Precos" not in p.name)
    price_file = folder / "Precos por carta.txt"
    header, rows, prices = parse_price_file(price_file)

    lines = read_list(list_file)
    out: list[str] = []
    basics_spec = spec.get("__basicas__", {})
    basic_queue = {k: list(v) for k, v in basics_spec.items()}

    for line in lines:
        qty, _, name = line.partition(" ")
        name = name.strip()
        if name in basic_queue and basic_queue[name]:
            new = basic_queue[name].pop(0)
            out.append(f"{qty} {new}")
            continue
        replacement = spec.get(name)
        if replacement:
            out.append(f"{qty} {replacement}")
            prices.pop(name, None)
            prices[replacement] = PRICE_NEW.get(replacement, 0.0)
            continue
        out.append(line)

    # reconstroi a tabela de precos na nova ordem
    new_rows: list[str] = ["Carta\tPreco (R$)\tFonte"]
    commander = ""
    total = 0.0
    cmd_price = 0.0
    basic_count = 0
    for line in out:
        qty, _, name = line.partition(" ")
        name = name.strip()
        if not commander:
            commander = name
        if name in BASICS:
            basic_count += int(qty)
            new_rows.append(f"{name}\t0.00\tbasico (nao entra no orcamento)")
            continue
        price = prices.get(name, 0.0)
        if name == commander:
            cmd_price = price
        else:
            total += price
        new_rows.append(f"{name}\t{price:.2f}\t{SRC_FMT}")

    tail = [
        "",
        f"TOTAL das 99 cartas nao-comandante (nao-basicas): R$ {total:.2f}   |  teto: R$ 10,00",
        f"Comandante ({commander}): R$ {cmd_price:.2f}   |  teto: R$ 5,00",
        f"TOTAL geral do deck: R$ {total + cmd_price:.2f}",
        f"Terrenos basicos: {basic_count} (de graca no orcamento, mas contam nas 100 cartas)",
    ]
    new_header = []
    for line in header:
        if line.startswith("Data da consulta:"):
            new_header.append(f"Data da consulta: {date.today().isoformat()}")
        else:
            new_header.append(line)
    price_file.write_text("\n".join(new_header + new_rows + tail) + "\n", encoding="utf-8")
    list_file.write_text("\n".join(out) + "\n", encoding="utf-8")
    return out, {"total99": round(total, 2), "cmd": round(cmd_price, 2), "basics": basic_count}


def update_md(folder: Path, deck_lines: list[str], ci: str, budget: dict, rename_to: str | None) -> None:
    md = next((p for p in folder.glob("*.md")), None)
    if md is None:
        return
    text = md.read_text(encoding="utf-8")

    # titulo
    if rename_to:
        text = text.replace(f"# {folder.name}\n", f"# {rename_to}\n", 1)
    # identidade de cor
    text = re.sub(r"\*\*Identidade de cor:\*\*\s*\S+", f"**Identidade de cor:** {ci}", text, count=1)
    # orcamento
    text = re.sub(
        r"\*\*Orcamento:\*\* R\$ [\d.]+ de R\$ 10,00 \(as 99 cartas\) \+ R\$ [\d.]+ de R\$ 5,00 \(comandante\)",
        f"**Orcamento:** R$ {budget['total99']:.2f} de R$ 10,00 (as 99 cartas) "
        f"+ R$ {budget['cmd']:.2f} de R$ 5,00 (comandante)",
        text,
        count=1,
    )
    # checklist de identidade de cor
    text = re.sub(r"Nenhuma carta fora da identidade de cor \S+", f"Nenhuma carta fora da identidade de cor {ci}", text)
    text = re.sub(r"Orcamento R\$ [\d.]+/R\$ 10,00 \+ comandante R\$ [\d.]+/R\$ 5,00",
                  f"Orcamento R$ {budget['total99']:.2f}/R$ 10,00 + comandante R$ {budget['cmd']:.2f}/R$ 5,00", text)
    # lista embutida
    text = re.sub(r"```\n1 .*?\n```", "```\n" + "\n".join(deck_lines) + "\n```", text, flags=re.S)
    md.write_text(text, encoding="utf-8")


def main() -> int:
    if BACKUP.exists():
        print(f"backup ja existe em {BACKUP} — nada alterado")
        return 1
    print(f"criando backup em {BACKUP} ...")
    shutil.copytree(ROOT, BACKUP)
    print("backup ok\n")

    report = []
    for folder_name, spec in FIXES.items():
        folder = ROOT / folder_name
        if not folder.is_dir():
            print(f"AVISO: pasta nao encontrada: {folder}")
            continue
        lines, budget = apply_to_deck(folder, spec)
        new_name = RENAME.get(folder_name)
        ci = "WUB" if folder_name.startswith("Alela") else ("WBG" if folder_name.startswith("Teneb") else "")
        update_md(folder, lines, ci, budget, new_name)
        print(f"{folder_name}")
        print(f"   {len(lines)} cartas | orcamento 99 = R$ {budget['total99']:.2f} | "
              f"comandante = R$ {budget['cmd']:.2f} | basics = {budget['basics']}")
        report.append({"pasta": folder_name, "nova_pasta": new_name, **budget})

    # renomeia as pastas (e os arquivos internos)
    for old, new in RENAME.items():
        old_dir = ROOT / old
        if not old_dir.is_dir():
            continue
        for f in old_dir.iterdir():
            if old in f.name:
                f.rename(f.with_name(f.name.replace(old, new)))
        old_dir.rename(ROOT / new)
        print(f"renomeado: {old} -> {new}")

    Path(__file__).resolve().parents[1].joinpath("fixes_aplicados.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
