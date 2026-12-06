"""Mesa de 4 agentes: um agente por deck, jogando entre si.

Cada agente e um loop que so responde as perguntas da SUA cadeira. As
decisoes sao tomadas por uma politica por arquetipo de deck (nao pela IA do
Forge, que e heuristica e fraca em control/combo).

    python scripts/agents_table.py --decks Renata Sin Sidar Kykar

As cadeiras sao todas interativas (interactive_seats=[0,1,2,3]): o
motor espera o nosso lado, entao nenhum assento joga com a IA da engine.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from card_forge_mcp.decks import resolve_deck  # noqa: E402
from card_forge_mcp.session import answer, close, create, state  # noqa: E402

DECK_ROOT = Path(r"C:\mtg32decks")

#: Configuracao das mesas (FONTE DA VERDADE). Gerada por
#: scripts/gera_mesas.py: mapeia nome do agente -> pasta do deck +
#: arquetipo (o arquetipo entra no prompt do LLM), e nome da mesa -> 4
#: agentes. Para usar um deck ou uma mesa nova, mexe no mesas.json -- nao
#: no codigo.
CONFIG_PATH = Path(__file__).resolve().parents[1] / "mesas.json"

#: nome do agente -> (pasta do deck, arquetipo)   [fallback sem mesas.json]
AGENTES_PADRAO: dict[str, tuple[str, str]] = {
    "Renata": ("Renata, Called to the Hunt - Mono Green Commander 10", "aggro"),
    "Sin": ("Sin, Spira's Punishment - Sultai Commander 10", "midrange"),
    "Sidar": ("Sidar Jabari of Zhalfir - Esper Commander 10", "tempo"),
    "Kykar": ("Kykar, Zephyr Awakener - Azorius Commander 10", "control"),
    "Vren": ("Vren, the Relentless - Commander 10", "control"),
    "Mishra": ("Mishra, Eminent One - Grixis Commander 10", "midrange"),
    "Omnath": ("Omnath, Locus of the Roil - Temur Commander 10", "midrange"),
    "Obosh": ("Obosh, the Preypiercer - Rakdos Commander 10", "aggro"),
    "Mizzix": ("Mizzix of the Izmagnus - Izzet Commander 10", "tempo"),
    "Tocasia": ("Tocasia, Dig Site Mentor - Bant Commander 10", "midrange"),
    "Sengir": ("Sengir, the Dark Baron - Mono Black Commander 10", "control"),
}

#: Mesaes nomeadas (para "--mesa N").   [fallback sem mesas.json]
MESAS_PADRAO: dict[str, list[str]] = {
    "vren": ["Vren", "Mishra", "Omnath", "Renata"],
    "original": ["Renata", "Sin", "Sidar", "Kykar"],
    "quatro": ["Obosh", "Mizzix", "Tocasia", "Sengir"],
}


def _carrega_config() -> tuple[
    dict[str, tuple[str, str]], dict[str, list[str]], dict[str, str]
]:
    """Le o mesas.json; sem ele, usa os padroes embutidos.

    Devolve (agentes, mesas, planos): o plano de cada deck (o texto do
    guia) vai no prompt do LLM, para o agente jogar o deck como o guia
    manda em vez de interpretar so o rotulo do arquetipo.
    """
    fallback = (
        dict(AGENTES_PADRAO),
        {k: list(v) for k, v in MESAS_PADRAO.items()},
        {},
    )
    if not CONFIG_PATH.exists():
        return fallback
    try:
        dados = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback

    agentes: dict[str, tuple[str, str]] = {}
    planos: dict[str, str] = {}
    for nome, spec in (dados.get("decks") or {}).items():
        if isinstance(spec, str):
            pasta, arq = spec, "midrange"
            plano = ""
        else:
            pasta = spec.get("pasta") or nome
            arq = (spec.get("arquetipo") or "midrange").lower()
            plano = (spec.get("plano") or "").strip()
        agentes[nome] = (pasta, arq)
        if plano:
            planos[nome] = plano
    if not agentes:
        return fallback

    mesas = {m: list(ag) for m, ag in (dados.get("mesas") or {}).items()}
    return agentes, mesas or fallback[1], planos


#: nome do agente -> (pasta do deck, arquetipo)
AGENTES, MESAS, PLANOS = _carrega_config()

#: cartas de terra / fixas (base de mana)
TERRAS = (
    "forest", "island", "swamp", "mountain", "plains", "wastes",
    "evolving wilds", "terramorphic expanse", "azorius chancery",
    "azorius guildgate", "dimir guildgate", "command tower", "exotic palacero",
    "ancient tomb", "mishra's factory", "strip mine", "tangle wire",
)
#: remocao / interacao (o que um agente quer usar antes de atacar)
REMOCAO = (
    "chandra's defeat", "crack the earth", "assassin's strike", "doom blade",
    "murder", "lightning bolt", "feed the cauldron", "unlicensed disintegration",
    "countermand", "swords to plowshares", "swift justice", "obliterate",
    "counterspell", "void rend", "perilous predicament", "mirage mockery",
    "kirtar's wrath", "tar snare", "wing snare", "plummet", "fear",
    "ancestral vengeance", "snapsail glider", "monk's fist", "flamewake",
    "prophetic prism", "blood servitor", "graven abomination", "time ebb",
    # Vren (controle mono-preto): remocao e counter
    "bone splinters", "clutch of currents", "cremate", "disfigure", "dispel",
    "dive down", "eaten alive", "mizzium skin", "syncopate", "ulcerate",
    "unsummon", "agony warp", "anoint with affliction", "anticipate",
    "bile blight", "blightbelly rat", "burglar rat", "devour flesh", "disperse",
    "eliminate", "essence scatter", "eth's verdict", "grasp of darkness",
    "heartless act", "into the roil", "nausea", "negate", "nezumi cutthroat",
    "omenspeaker", "power word kill", "ravenous rats", "shrivel",
    "strategic planning", "walk the plank", "winds of rebuke", "cancel",
    "convolute", "debt to the kami", "flay essence", "fleshbag marauder",
)
#: valor, token, draw, ramp
VALOR = (
    "academic ascent", "eyes of gitaxias", "feast of resistance", "profane tutor",
    "brainstorm", "optic neuron", "mulldrifter", "cenn's tactician",
    "case of the filched falcon", "air elemental", "cloud elemental",
    "djinn of the fountain", "elder historian", "omen of the sun", "opt",
    "phalanx vanguard", "thopter mechanic", "proven combatant", "hunted witness",
    "avacynian priest", "stahlwart aven", "reluctant dounguard", "dawn gryff",
    "deputy of detention", "bane alley blackguard", "undead minotaur",
    "vampire cutthroat", "serra angel", "steadfast cathar", "cavalry drillmaster",
    "torch gauntlet", "monumental war Titan", "tribute to the wild",
    "wild hypothesis", "path of the animist", "seton's desire", "roaring earth",
    "gelatinous genesis", "tumble magnet", "snapsail glider", "alchemist's retrieval",
    "smoke teller", "erratic mutation", "defiant salvager", "colossal dreadmaw",
    "craw wurm", "shaper parasite", "mosscoat goriak", "night market guard",
    "crossroads watcher", "nantuko shaman", "centaur courser", "beetleform mage",
    "mardu skullhunter", "cloud crusader", "kree commandos", "welkin tern",
    "floodhound", "plated seastrider", "azorius skyguard", "callous inspector",
    "dromar's charm", "serra angel", "tumble magnet",
    # Vren: draw/recursao
    "compulsive research", "think twice", "mulldrifter", "elder historian",
    # Mishra: value/engenharia
    "etched champion", "chrome replicator", "perilous vault", "barter in blood",
    "tanglebloom", "pithing needle", "marut",
    # Omnath: poder/ramp
    "stormcrag elemental", "highland game", "roc hunter", "sprite dragon",
    "gruul turf", "reckless cohort", "grand ball guest",
)
#: cartas que produzem token (prioridade para control)
TOKENS = (
    "kykar, zephyr awakener", "thopter mechanic", "cenn's tactician",
    "proven combatant", "elvish mystic", "kithkin ranger", "minalc's warcaster",
)


@dataclass
class Cadeira:
    """Estado que o agente guarda sobre a sua propria cadeira."""

    seat: int
    nome: str
    arquetipo: str
    vida: int = 40
    mao: list[str] = field(default_factory=list)
    Permanentes: list[str] = field(default_factory=list)
    opponent_vida: int = 40
    turno: int = 0
    fase: str = ""
    #: cartas que este agente ja usou (para nao repetir remocao)
    gastas: set[str] = field(default_factory=set)

    def atualizar(self, estado: dict[str, Any]) -> None:
        assentos = estado.get("seats") or []
        for s in assentos:
            if s.get("seat") == self.seat:
                self.vida = s.get("life", self.vida)
                self.mao = [c.get("name", "?") for c in (s.get("hand") or [])]
                self.permanentes = [c.get("name", "?") for c in (s.get("battlefield") or [])]
            elif not s.get("interactive"):
                self.opponent_vida = s.get("life", self.opponent_vida)
        self.turno = estado.get("turn", self.turno)
        self.fase = estado.get("phase", self.fase)


def _label(q: dict[str, Any], i: int) -> str:
    opts = q.get("options") or []
    if i < len(opts):
        return str(opts[i].get("label") or "")
    return ""


def _nome_da_carta(label: str) -> str:
    """'Gingerbrute (1/1)' -> 'Gingerbrute'."""
    return label.rsplit(" (", 1)[0].strip() if " (" in label else label.strip()


def decidir_mulligan(c: Cadeira, q: dict[str, Any]) -> list[int]:
    """Mantem a mao, salvo mao sem nenhuma carta util (aggro exige terra)."""
    cartas = [str(c.get("name", "")) for c in (q.get("context") or {}).get("hand") or []]
    if not cartas:
        return [0]
    tem_terras = any(
        x in ("Forest", "Island", "Swamp", "Mountain", "Plains") for x in cartas
    )
    tem_criatura = any("(0/0)" not in label for label in cartas) or len(cartas) > 3
    if c.arquetipo == "aggro" and not tem_terras and not tem_criatura:
        return [1]  # mulligan
    return [0]


def decidir_spell(c: Cadeira, q: dict[str, Any]) -> list[int]:
    """Escolhe qual spell conjurar (ou passa prioridade).

    A engine so oferece o que ela aceita; o agente decide QUAL conjurar.
    Prioridade por arquetipo, considerando quantas terras ja estao no
    tabuleiro (proxy de mana disponivel -- o agente nao ve a mana direto).
    """
    opts = q.get("options") or []
    if not opts:
        return []
    nomes = [_nome_da_carta(_label(q, i)).lower() for i in range(len(opts))]

    def primeiro(substrings: tuple[str, ...]) -> int | None:
        for i, n in enumerate(nomes):
            if any(r in n for r in substrings):
                return i
        return None

    i_terra = next((i for i, n in enumerate(nomes) if n in TERRAS), None)
    i_remocao = primeiro(REMOCAO)
    i_valor = primeiro(VALOR)
    i_token = primeiro(TOKENS)
    i_criatura = next(
        (i for i, n in enumerate(nomes)
         if n not in TERRAS and not any(r in n for r in REMOCAO + VALOR + TOKENS)),
        None,
    )
    # proxy de mana: terras no tabuleiro (cada terra = 1 mana)
    terras_no_tabuleiro = sum(1 for p in c.permanentes if p.lower() in TERRAS)
    tem_mana = terras_no_tabuleiro >= 2

    # 1) remocao: o oponente tem tabuleiro? (control/tempo priorizam sempre)
    if i_remocao is not None and (c.arquetipo in ("control", "tempo") or c.opponent_vida <= 25):
        return [i_remocao]

    # 2) token (control): multiplica o tabuleiro
    if i_token is not None and c.arquetipo == "control" and tem_mana:
        return [i_token]

    # 3) valor/draw
    if i_valor is not None and tem_mana:
        return [i_valor]

    # 4) criatura: com mana, joga. Aggro sempre; os outros quando ha terra.
    if i_criatura is not None and (c.arquetipo == "aggro" or tem_mana):
        return [i_criatura]

    # 5) terra: sem mana nao ha nada (e o motor pergunta terra de novo)
    if i_terra is not None:
        return [i_terra]

    # 6) remocao que sobrou
    if i_remocao is not None:
        return [i_remocao]

    # 7) qualquer criatura
    return [0]


def decidir_alvo(c: Cadeira, q: dict[str, Any]) -> list[int]:
    """Escolhe o alvo: prioriza criatura/permanente inimigo; senao o jogador."""
    opts = q.get("options") or []
    for i in range(len(opts)):
        lbl = _label(q, i).lower()
        if lbl and not lbl.startswith("ai(") and "(" in lbl:
            return [i]  # criatura/permanente
    for i in range(len(opts)):
        if _label(q, i).lower().startswith("ai("):
            return [i]  # jogador
    return [0] if opts else []


def decidir_atacantes(c: Cadeira, q: dict[str, Any]) -> list[int]:
    """Ataca com tudo (aggro) ou com o que tiver (outros)."""
    opts = q.get("options") or []
    criaturas = [
        i for i in range(len(opts))
        if "(" in _label(q, i) and not _label(q, i).lower().startswith("ai(")
    ]
    if not criaturas:
        return []
    if c.arquetipo == "aggro":
        return criaturas
    if c.arquetipo == "control":
        return criaturas[:1] if len(criaturas) > 1 else criaturas
    return criaturas


def decidir_bloqueadores(c: Cadeira, q: dict[str, Any]) -> list[int]:
    opts = q.get("options") or []
    criaturas = [
        i for i in range(len(opts))
        if "(" in _label(q, i) and not _label(q, i).lower().startswith("ai(")
    ]
    return criaturas if c.arquetipo != "control" else criaturas[:1]


def decidir_dano(c: Cadeira, q: dict[str, Any]) -> list[int]:
    """Um indice por ponto de dano (base 0)."""
    opts = q.get("options") or []
    return [0] * int(q.get("max", 1) or 1) if opts else []


def decidir_generico(c: Cadeira, q: dict[str, Any]) -> list[int]:
    opts = q.get("options") or []
    return [0] if opts else []


def escolher(c: Cadeira, q: dict[str, Any]) -> list[int]:
    kind = q.get("kind")
    if kind == "mulligan":
        return decidir_mulligan(c, q)
    if kind == "spell":
        return decidir_spell(c, q)
    if kind == "target":
        return decidir_alvo(c, q)
    if kind == "attackers":
        return decidir_atacantes(c, q)
    if kind == "blockers":
        return decidir_bloqueadores(c, q)
    if kind == "damage":
        return decidir_dano(c, q)
    return decidir_generico(c, q)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesa", choices=sorted(MESAS), help="mesa nomeada")
    ap.add_argument("--decks", nargs="+", help="agentes (sobrescreve --mesa)")
    ap.add_argument("--format", default="Commander")
    ap.add_argument("--clock", type=int, default=900)
    ap.add_argument("--answer-timeout", type=int, default=45)
    ap.add_argument("--max-turns", type=int, default=120)
    ap.add_argument("--games", type=int, default=1, help="numero de partidas a jogar")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    if args.decks:
        nomes = args.decks
    elif args.mesa:
        nomes = MESAS[args.mesa]
    else:
        nomes = MESAS["vren"]
    desconhecidos = [n for n in nomes if n not in AGENTES]
    if desconhecidos:
        print(f"agentes desconhecidos: {desconhecidos}", file=sys.stderr)
        print(f"disponiveis: {list(AGENTES)}", file=sys.stderr)
        return 2
    if len(nomes) < 2 or len(nomes) > 4:
        print(f"a mesa precisa de 2 a 4 agentes (recebido: {len(nomes)})", file=sys.stderr)
        return 2

    decks = [resolve_deck(str(DECK_ROOT / AGENTES[n][0])) for n in nomes]
    cadeiras = [
        Cadeira(seat=i, nome=n, arquetipo=AGENTES[n][1]) for i, n in enumerate(nomes)
    ]
    for c, d in zip(cadeiras, decks):
        print(f"  seat{c.seat} {c.nome:<8} [{c.arquetipo:<8}] {d.commander} ({d.total_count} cartas)")

    placar: dict[str, int] = {n: 0 for n in nomes}
    for partida in range(1, args.games + 1):
        if args.games > 1:
            print(f"\n{'=' * 68}\nPARTIDA {partida}/{args.games}\n{'=' * 68}")
        # SOMA as vitorias: dict.update() sobrescreveria os contadores.
        for agente, v in jogar_partida(decks, cadeiras, args).items():
            placar[agente] = placar.get(agente, 0) + v
    if args.games > 1:
        print(f"\n{'=' * 68}\nPLACAR ({args.games} partidas)\n{'=' * 68}")
        for n, v in sorted(placar.items(), key=lambda kv: -kv[1]):
            print(f"  {n:<8} [{AGENTES[n][1]:<8}] {v} vitoria(s)")
    return 0


def _nome_vencedor(resultado: dict[str, Any]) -> str | None:
    """'Ai(1)-Vren, the Relentless - Commander 10' -> 'Vren'."""
    bruto = resultado.get("winner")
    if not bruto:
        return None
    for nome in AGENTES:
        if nome.lower() in str(bruto).lower():
            return nome
    return None


def jogar_partida(decks: list[Any], cadeiras: list[Cadeira], args: Any) -> dict[str, int]:
    """Joga UMA partida e devolve {agente: vitorias}."""
    sessao = create(
        decks,
        interactive_seats=list(range(len(decks))),
        fmt=args.format,
        clock_s=args.clock,
        answer_timeout_s=args.answer_timeout,
    )
    sid = sessao["session_id"]
    print(f"\nsessao {sid} -- todas as cadeiras interativas (nenhum assento joga com a IA)")

    respostas = {c.seat: 0 for c in cadeiras}
    try:
        for _ in range(args.max_turns * 8):
            r = state(sid)
            if not r.get("ok"):
                print("erro:", r.get("error"))
                break
            est = r.get("state") or {}
            if est.get("status") != "running":
                print(f"\npartida encerrada: {est.get('status')} (turno {est.get('turn')})")
                break
            q = est.get("question")
            if not q:
                time.sleep(0.15)
                continue
            for c in cadeiras:
                c.atualizar(est)
            seat = q.get("seat")
            c = next((x for x in cadeiras if x.seat == seat), None)
            if c is None:
                time.sleep(0.1)
                continue
            ch = escolher(c, q)
            answer(sid, q["id"], choice=ch)
            respostas[seat] = respostas.get(seat, 0) + 1
            if args.verbose:
                print(f"  seat{seat} {q.get('kind'):<10} -> {ch}  {[_label(q, i) for i in ch][:2]}")
            time.sleep(0.05)
        else:
            print("\nlimite de turnos atingido")

        r = state(sid)
        est = r.get("state") or {}
        resultado = est.get("result") or {}
        print("\n=== resultado ===")
        print(f"status={est.get('status')} turno={est.get('turn')} resultado={resultado}")
        vencedor = resultado.get("winner")
        for s in est.get("seats", []):
            c = next((x for x in cadeiras if x.seat == s.get("seat")), None)
            nome = c.nome if c else "?"
            arq = c.arquetipo if c else "?"
            marca = " <-- VENCEDOR" if s.get("name") == vencedor else ""
            if s.get("in_game") is False:
                marca += " [derrotado]"
            print(
                f"  seat{s.get('seat')} {nome:<8} [{arq:<8}] vida={s.get('life'):<4} "
                f"permanentes={len(s.get('battlefield') or []):<3} "
                f"decisoes={respostas.get(s.get('seat'), 0):<4}{marca}"
            )
        if vencedor:
            for s in est.get("seats", []):
                if s.get("name") == vencedor:
                    pers = sorted(
                        f"{p.get('name')} ({p.get('current_pt')})"
                        for p in (s.get("battlefield") or [])
                    )
                    print(f"\n  tabuleiro do vencedor ({len(pers)}):")
                    for p in pers:
                        print(f"    - {p}")
    finally:
        try:
            close(sid)
        except Exception:  # noqa: BLE001
            pass
    venceu = _nome_vencedor(resultado)
    return {venceu: 1} if venceu else {}


if __name__ == "__main__":
    sys.exit(main())
