"""Gera o mesas.json: a fonte da verdade das mesas e dos arquetipos.

Cada deck recebe um nome curto de agente, a pasta em C:\\mtg32decks e o
ARQUETIPO -- que e o que manda no prompt do LLM (aggro/control/tempo/
midrange). A classificacao vem da analise dos 33 decks
(ANALISE_ESTRATEGICA_32_DECKS.md), pelos "motores" de cada deck:

  cemiterio -> valor com recurso do cemiterio
  tokens    -> matilha de tokens
  magias    -> instantes/sorceries como moeda
  artefato  -> producao de artefatos e recurrencia
  terreno   -> terreno como motor
  dreno     -> vida e dreno
  agressao  -> pressao e ataque
  artefato/valor generico -> midrange

Uso: python scripts/gera_mesas.py [--raiz C:\\mtg32decks] [--saida mesas.json]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

RAIZ_PADRAO = Path(r"C:\mtg32decks")

#: nome curto -> (prefixo da pasta, arquetipo)
DECKS: dict[str, tuple[str, str]] = {
    # --- agressao: pressao e ataque direto
    "Obosh": ("Obosh, the Preypiercer", "aggro"),
    "Sarkhan": ("Sarkhan the Masterless", "aggro"),
    "ErthaJo": ("Ertha Jo, Frontier Mentor", "aggro"),
    "Renata": ("Renata, Called to the Hunt", "aggro"),
    # --- tempo: remover, contar e jogar na initiative
    "Mizzix": ("Mizzix of the Izmagnus", "tempo"),
    "Kykar": ("Kykar, Zephyr Awakener", "tempo"),
    "Narset": ("Narset, Jeskai Waymaster", "tempo"),
    "PowerPack": ("Power Pack", "tempo"),
    "Mishra": ("Mishra, Eminent One", "tempo"),
    "JanJansen": ("Jan Jansen, Chaos Crafter", "tempo"),
    "Clara": ("Clara Oswald", "tempo"),
    "Sidar": ("Sidar Jabari of Zhalfir", "tempo"),
    "Thalia": ("Thalia, the Survivor", "tempo"),
    # --- controle: tirar recursos, respirar, drenar
    "Sengir": ("Sengir, the Dark Baron", "control"),
    "Vren": ("Vren, the Relentless", "control"),
    "Tetsuko": ("Tetsuko Umezawa, Fugitive", "control"),
    "Dina": ("Dina, Soul Steeper", "control"),
    "Firja": ("Firja, Judge of Valor", "control"),
    "Oona": ("Oona, Queen of the Fae", "control"),
    "Teneb": ("Teneb, the Harvester", "control"),
    # --- midrange: valor, rampa, tokens
    "Tocasia": ("Tocasia, Dig Site Mentor", "midrange"),
    "Omnath": ("Omnath, Locus of the Roil", "midrange"),
    "Raggadragga": ("Raggadragga, Goreguts Boss", "midrange"),
    "Samut": ("Samut, the Driving Force", "midrange"),
    "Tazri": ("Tazri, Stalwart Survivor", "midrange"),
    "Yidris": ("Yidris, Maelstrom Wielder", "midrange"),
    "MoonGirl": ("Moon Girl and Devil Dinosaur", "midrange"),
    "Cadira": ("Cadira, Caller of the Small", "midrange"),
    "Breya": ("Breya, Etherium Shaper", "midrange"),
    "Alela": ("Alela, Artful Provocateur", "midrange"),
    "Anafenza": ("Anafenza, the Foremost", "midrange"),
    "Disa": ("Disa the Restless", "midrange"),
    "Sin": ("Sin, Spira's Punishment", "midrange"),
}

#: mesa -> 4 agentes
MESAS: dict[str, list[str]] = {
    "quatro": ["Obosh", "Mizzix", "Tocasia", "Sengir"],
    "vren": ["Vren", "Mishra", "Omnath", "Renata"],
    "original": ["Renata", "Sin", "Sidar", "Kykar"],
    # as mesas por "motor" da analise
    "cemiterio": ["Teneb", "Disa", "Sin", "Anafenza"],
    "magias": ["Narset", "Mizzix", "Kykar", "PowerPack"],
    "terreno": ["Omnath", "Tazri", "Raggadragga", "Samut"],
    "artefato": ["Breya", "Clara", "JanJansen", "Mishra"],
    "tokens": ["Cadira", "MoonGirl", "Alela", "Renata"],
    "dreno": ["Dina", "Firja", "Sengir", "Oona"],
    "agressao": ["Obosh", "Sarkhan", "ErthaJo", "Renata"],
    "contra": ["Kykar", "Mishra", "Narset", "Yidris"],
}

DESCRICOES = {
    "quatro": "um de cada arquetipo (aggro / tempo / midrange / controle)",
    "vren": "controle mono-preto contra tres arquetipos distintos",
    "original": "a primeira mesa montada (mono green / sultai / esper / azorius)",
    "cemiterio": "os 4 de cemiterio-como-recurso (Anafenza exila o cemiterio do rival)",
    "magias": "os 4 que vivem de instantaneas e sorceries",
    "terreno": "os 4 que fazem terreno do motor",
    "artefato": "os 4 que produzem artefatos e tokens de artefato",
    "tokens": "os 4 de matilha de tokens",
    "dreno": "os 4 que querem a mesa longe deles (vida e dreno)",
    "agressao": "quatro decks de agressao (espelho de pressao)",
    "contra": "quatro decks de controle de quatro cores",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raiz", default=str(RAIZ_PADRAO))
    ap.add_argument("--saida", default=str(Path(__file__).resolve().parents[1] / "mesas.json"))
    args = ap.parse_args()

    raiz = Path(args.raiz)
    pastas = {p.name: p for p in raiz.iterdir() if p.is_dir()}

    decks: dict[str, dict[str, str]] = {}
    faltando: list[str] = []
    for nome, (prefixo, arq) in DECKS.items():
        achado = next((n for n in pastas if n.startswith(prefixo)), None)
        if achado is None:
            faltando.append(f"{nome} ({prefixo})")
            continue
        decks[nome] = {"pasta": achado, "arquetipo": arq}

    if faltando:
        print("pastas nao encontradas:")
        for f in faltando:
            print("  -", f)
        return 1

    mesas = {m: [a for a in ag if a in decks] for m, ag in MESAS.items()}
    mesas = {m: ag for m, ag in mesas.items() if len(ag) >= 2}

    dados = {
        "_comentario": (
            "Fonte da verdade das mesas. 'decks' mapeia nome do agente -> "
            "pasta em C:\\mtg32decks + arquetipo (o arquetipo entra no prompt "
            "do LLM). 'mesas' mapeia nome da mesa -> 4 agentes."
        ),
        "decks": decks,
        "mesas": mesas,
        "descricoes": DESCRICOES,
    }
    Path(args.saida).write_text(
        json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"{len(decks)} decks e {len(mesas)} mesas -> {args.saida}")
    for m, ag in mesas.items():
        print(f"  {m:<12} {', '.join(ag)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
