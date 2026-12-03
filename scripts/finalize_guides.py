"""Ajustes finais nos guias + verificacao de sincronia entre a lista e o .md."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(r"C:\mtg32decks")

EXTRA = {
    "Teneb, the Harvester - Three Color WBG Commander 10": [
        (
            "reviva corpos grandes (Siege Mastodon, Thundering Spineback).",
            "reviva corpos grandes (Colossal Dreadmaw, Siege Mastodon, Thundering Spineback).",
        ),
        (
            "reviva corpos grandes (Siege Mastodon, Thundering Spineback)",
            "reviva corpos grandes (Colossal Dreadmaw, Siege Mastodon, Thundering Spineback)",
        ),
        (
            "reviva Siege Mastodon, Grave Titan, Iron Giant e Thundering Spineback",
            "reviva Colossal Dreadmaw, Siege Mastodon, Grave Titan, Iron Giant e Thundering Spineback",
        ),
    ],
}


def sync_lists() -> int:
    """Regenera o bloco de lista do .md a partir do .txt (fonte da verdade)."""
    problemas = 0
    for folder in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        list_file = next((p for p in folder.glob("*.txt") if "Precos" not in p.name), None)
        md_file = next((p for p in folder.glob("*.md")), None)
        if list_file is None or md_file is None:
            continue
        lista = [l.strip() for l in list_file.read_text(encoding="utf-8").splitlines() if l.strip()]
        texto = md_file.read_text(encoding="utf-8")
        novo, n = re.subn(r"```\n.*?\n```", "```\n" + "\n".join(lista) + "\n```", texto, flags=re.S)
        if n == 0:
            print(f"  {folder.name}: SEM BLOCO DE LISTA")
            problemas += 1
            continue
        if novo != texto:
            md_file.write_text(novo, encoding="utf-8")
            print(f"  lista sincronizada: {folder.name}")
    return problemas


def sync_check() -> int:
    """Confere que o bloco de lista do .md bate com o .txt."""
    problemas = 0
    for folder in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        list_file = next((p for p in folder.glob("*.txt") if "Precos" not in p.name), None)
        md_file = next((p for p in folder.glob("*.md")), None)
        if list_file is None or md_file is None:
            continue
        lista = [l.strip() for l in list_file.read_text(encoding="utf-8").splitlines() if l.strip()]
        texto = md_file.read_text(encoding="utf-8")
        bloco = re.search(r"```\n(.*?)\n```", texto, re.S)
        if not bloco:
            print(f"  {folder.name}: SEM BLOCO DE LISTA")
            problemas += 1
            continue
        md_lista = [l.strip() for l in bloco.group(1).splitlines() if l.strip()]
        if md_lista != lista:
            print(f"  {folder.name}: DIVERGE ({len(lista)} no txt vs {len(md_lista)} no md)")
            for a, b in zip(lista, md_lista):
                if a != b:
                    print(f"      txt: {a!r}  md: {b!r}")
                    break
            problemas += 1
    return problemas


def main() -> int:
    for folder, pairs in EXTRA.items():
        md = next((p for p in (ROOT / folder).glob("*.md")), None)
        if md is None:
            continue
        texto = md.read_text(encoding="utf-8")
        for old, new in pairs:
            texto = texto.replace(old, new, 1)
        md.write_text(texto, encoding="utf-8")
        print(f"ajustado: {folder}")

    print("\n=== sincronia lista <-> guia ===")
    sync_lists()
    p = sync_check()
    print(f"{'TODOS SINCRONIZADOS' if p == 0 else str(p) + ' DIVERGENCIAS'}")
    return 0 if p == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
