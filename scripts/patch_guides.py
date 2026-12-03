"""Atualiza os guias (.md) dos decks corrigidos: ramp, interacao e win condition."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(r"C:\mtg32decks")

PATCHES: dict[str, list[tuple[str, str]]] = {
    "Alela, Artful Provocateur - Three Color WUB Commander 10": [
        (
            "Quatro cores de Esper: Alela cria tokens de faerie voadora a cada artefato ou encantamento, e o deck combina artefatos, encantamentos e controle com ramp barato.",
            "Tres cores (branco, azul, preto): Alela cria tokens de faerie voadora a cada artefato ou encantamento, e o deck combina artefatos, encantamentos e controle com ramp barato.",
        ),
        (
            "1. Quatro cores de Esper. Alela cria um token de faerie voadora a cada artefato ou encantamento que voce joga.",
            "1. Tres cores (WUB). Alela cria um token de faerie voadora a cada artefato ou encantamento que voce joga.",
        ),
        (
            "- **Ramp direto:** Prophetic Prism, Urza, Lord High Artificer, Fallaji Excavation, Evolving Wilds, Azorius Chancery, Selesnya Guildgate, Command Tower",
            "- **Ramp direto:** Prophetic Prism, Urza, Lord High Artificer, Evolving Wilds, Azorius Chancery, Tranquil Cove, Command Tower",
        ),
        (
            "- **Interacao/remocao:** Uktabi Faerie, Obscura Ascendancy, Kree Commandos, Feed the Cauldron, Prescient Chimera, Surging Aether, Lumengrid Drake, Merciless Repurposing",
            "- **Interacao/remocao:** Isolation Zone, Obscura Ascendancy, Kree Commandos, Feed the Cauldron, Prescient Chimera, Surging Aether, Lumengrid Drake, Merciless Repurposing, D'Avenant Trapper",
        ),
        (
            "- **Wipe(s):** Cleansing Nova, Rising Miasma, Slum Reaper",
            "- **Wipe(s):** Cleansing Nova, Rising Miasma, Slum Reaper\n- **Criaturas-artefato (cada uma gera faerie extra):** Pewter Golem, Cloudheath Drake",
        ),
    ],
    "Teneb, the Harvester - Three Color WBG Commander 10": [
        (
            "reviva corpos grandes (Colossal Dreadmaw, Thundering Spineback).",
            "reviva corpos grandes (Siege Mastodon, Thundering Spineback).",
        ),
        (
            "reviva corpos grandes (Colossal Dreadmaw, Thundering Spineback)",
            "reviva corpos grandes (Siege Mastodon, Thundering Spineback)",
        ),
        (
            "3. O que volta precisa valer a mana: reviva Colossal Dreadmaw, Grave Titan e Thundering Spineback, nao cartas de 1 mana.",
            "3. O que volta precisa valer a mana: reviva Siege Mastodon, Grave Titan, Iron Giant e Thundering Spineback, nao cartas de 1 mana.",
        ),
        (
            "- **Ramp direto:** Prophetic Prism, Fallaji Excavation, Evolving Wilds, Orzhov Basilica, Gruul Turf, Command Tower",
            "- **Ramp direto:** Prophetic Prism, Fallaji Excavation, Evolving Wilds, Orzhov Basilica, Tranquil Expanse, Command Tower",
        ),
        (
            "- **Interacao/remocao:** Soul Separator, Ruinous Gremlin, Kree Commandos, Feed the Cauldron, Demolish, Ogre Gatecrasher, Merciless Repurposing",
            "- **Interacao/remocao:** Soul Separator, Screeching Buzzard, Kree Commandos, Feed the Cauldron, Solemn Offering, Broken Wings, Topple the Statue, Merciless Repurposing",
        ),
        (
            "- **Wipe(s):** Barter in Blood, Slum Reaper",
            "- **Wipe(s):** Barter in Blood, Slum Reaper\n- **Corpos grandes para reanimar:** Siege Mastodon, Alpine Grizzly, Frontier Mastodon, First-Sphere Gargantua, Iron Giant, Thundering Spineback",
        ),
    ],
    "Clara Oswald - Colorless Commander 10": [
        (
            "- **Ramp direto:** Prophetic Prism, Traveler's Amulet, Campus Guide, Ticket Turbotubes, Astrolabe, Seer's Lantern, Altar of the Lost, Pilgrim's Eye, Evolving Wilds, Gold Mine",
            "- **Ramp direto:** Prophetic Prism, Traveler's Amulet, Campus Guide, Ticket Turbotubes, Astrolabe, Seer's Lantern, Altar of the Lost, Pilgrim's Eye, Evolving Wilds, Command Tower",
        ),
    ],
    "Mishra, Eminent One - Grixis Commander 10": [
        (
            "- **Interacao/remocao:** Ruinous Gremlin, Countervailing Winds, Feed the Cauldron, Prescient Chimera, Surging Aether, Lumengrid Drake, Demolish, Merciless Repurposing, Djinn of the Fountain, Assassin's Strike, Molten Frame",
            "- **Interacao/remocao:** Ruinous Gremlin, Countervailing Winds, Feed the Cauldron, Prescient Chimera, Surging Aether, Lumengrid Drake, Demolish, Merciless Repurposing, Djinn of the Fountain, Assassin's Strike, Molten Frame, Terminate",
        ),
    ],
}


def main() -> int:
    for folder, pairs in PATCHES.items():
        md = next((p for p in (ROOT / folder).glob("*.md")), None)
        if md is None:
            print(f"AVISO: sem .md em {folder}")
            continue
        text = md.read_text(encoding="utf-8")
        applied = 0
        for old, new in pairs:
            if old in text:
                text = text.replace(old, new, 1)
                applied += 1
            else:
                print(f"  (nao encontrado em {folder}): {old[:60]}")
        md.write_text(text, encoding="utf-8")
        print(f"{folder}: {applied}/{len(pairs)} patches aplicados")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
