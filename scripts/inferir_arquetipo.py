"""Le o guia de um deck e infere o arquetipo de como ele deve ser pilotado.

O guia (o `.md`/`.txt` ao lado da lista) e a fonte da verdade do deck:
ele diz o plano do deck e como pilotar. O arquetipo (aggro / tempo /
midrange / control) sai de la -- e e o que entra no prompt do LLM.

Como o arquetipo e decidido
---------------------------
O guia tem um cabecalho: a primeira frase da secao "Identidade e plano",
antes dos dois-pontos. E o proprio guia que nomeia o estilo do deck:

    "Agressao com menace e custo reduzido: ..."      -> aggro
    "Dreno e carnificina: ..."                         -> control
    "Instantes e sorceries: ..."                       -> tempo
    "Motores de valor: ..."                            -> midrange
    "Velocidade: ..."                                  -> aggro
    "Deck de midrange com finalizadores de trample"    -> midrange

Entao a inferencia usa DOIS sinais:
 1. FRASES -- expressoes do cabecalho que o guia usa para nomear o estilo
    (peso alto). Calibrado nos 33 guias do mtg32decks; um deck novo cai
    no sinal 2.
 2. TERMOS -- pontuacao por palavra no plano + "como pilotar" (peso baixo).

O casamento e por PALAVRA INTEIRA (limite de palavra): sem isso,
"contadores" casaria com "contador" E com "counter", inflando o placar.

    python scripts/inferir_arquetipo.py          # mede o acerto em todos os decks
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

ARQUETIPOS = ("aggro", "tempo", "midrange", "control")

#: Expressoes do CABECALHO do plano -> (arquetipo, peso). Sao as palavras com
#: que o proprio guia nomeia o estilo do deck. Peso alto: quando o guia
#: chama o deck de "Velocidade", ele e um deck de velocidade.
FRASES: dict[str, tuple[str, int]] = {
    # --- aggro
    "agressao": ("aggro", 7),
    "velocidade": ("aggro", 7),
    "evasao": ("aggro", 7),
    "planeswalkers": ("aggro", 6),
    "contadores e criaturas": ("aggro", 6),
    "copia de habilidades": ("aggro", 3),
    # --- tempo
    "instantes e sorceries": ("tempo", 7),
    "motor de magias": ("tempo", 7),
    "cavalaria": ("tempo", 7),
    "jogue muitas magias": ("tempo", 7),
    "magias do cemiterio": ("tempo", 7),
    "no inicio do combate": ("tempo", 6),
    "copia um artefato": ("tempo", 6),
    "exilia o topo": ("tempo", 5),
    "cascata": ("tempo", 2),
    "cascade": ("tempo", 2),
    # --- midrange
    "motores de valor": ("midrange", 7),
    "tokens e trample": ("midrange", 6),
    "incolorado": ("midrange", 6),
    "vida e escolha": ("midrange", 6),
    "artefatos baratos": ("midrange", 6),
    "reanimacao": ("midrange", 6),
    "thopters e sacrificios": ("midrange", 6),
    "a virgem lua": ("midrange", 6),
    "terrenos como criaturas": ("midrange", 6),
    "mana-ability": ("midrange", 6),
    "cada criatura sua vira uma rocha": ("midrange", 6),
    "copia um permanente": ("midrange", 6),
    "lhurgoyfs": ("midrange", 6),
    "contadores + exilacao": ("midrange", 6),
    "tres cores": ("midrange", 2),
    # --- control
    "dreno": ("control", 7),
    "carnificina": ("control", 7),
    "estase": ("control", 7),
    "sacrificar para drenar": ("control", 6),
}

#: Termos por arquetipo, com peso (sinal 2). Palavras mecanicas que
#: aparecem em todo mundo (trample, barato, remocao) tem peso 1.
TERMOS: dict[str, dict[str, int]] = {
    "aggro": {
        "agressao": 5, "agressivo": 5, "agressiva": 5, "agressar": 4,
        "castiga": 3, "castigar": 3,
        "custo reduzido": 3,
        "pressao": 3, "pressiona": 3, "pressionar": 3,
        "velocidade": 5, "speed": 4,
        "atacar cedo": 4, "ataque cedo": 4, "manda o bixo": 3,
        "matilha": 3,
        "dano direto": 2, "burn": 2,
        "barato": 1, "barata": 1, "baratas": 1, "baratos": 1,
        "curva baixa": 3, "1-3 manas": 2, "1-2 manas": 1, "2-3 manas": 2,
        "matar rapido": 3, "mata rapido": 3,
        "atropela": 3, "enxame": 2,
        "trample": 1, "haste": 1,
        "ataque constante": 2, "ataque": 1,
        "volume": 2,
    },
    "control": {
        "controle": 5, "controlar": 4,
        "dreno": 5, "drena": 5, "drenar": 5, "drenagem": 5,
        "carnificina": 5,
        "ressurreicao": 2, "ressurreitar": 2,
        "ciclo de mortes": 4, "morte por turno": 3,
        "negacao": 4, "negar": 2,
        "estase": 5, "travar": 3, "travam": 3, "atrasa": 2, "clock": 2,
        "espaco": 2, "respirar": 3, "esperar": 2,
        "tempo do oponente": 3,
        "atacar so quando": 3, "troca boa": 3,
        "perde vida": 2, "vida do oponente": 2,
        "devolve": 2, "devolver": 2,
        "remocao": 1, "remover": 1,
        "nao ataca": 4, "impedir": 2,
        "lifegain": 1, "travado": 2,
    },
    "tempo": {
        "instante": 4, "instantes": 4, "instantanea": 3, "instantaneas": 3,
        "sorceries": 4, "sorcery": 3,
        "em resposta": 4, "responde": 3, "responder": 2, "respostas": 3,
        "resposta": 2,
        "experience counter": 4,
        "initiative": 4,
        "antes do oponente": 3, "surpreende": 2,
        "finalizador": 1,
        "combo": 2, "sequencia": 2,
        "remocao instantanea": 4,
        "magia barata": 2, "magias baratas": 2,
        "blink": 3,
        "cavaleiro": 3, "cavaleiros": 3,
        "primeiro golpe": 2,
        "magias": 1,
        "contadores": 1, "contador": 1,
    },
    "midrange": {
        "motores de valor": 5, "motor de valor": 5, "valor": 2,
        "midrange": 8,
        "rampa": 3, "terrenos": 2,
        "token": 1, "tokens": 1,
        "contadores +1/+1": 4, "+1/+1": 1,
        "surveil": 2, "curva": 2,
        "avalanche": 3, "criaturas grandes": 2, "criaturas constantes": 3,
        "acumula": 2, "acumular": 2, "equilibrado": 3, "equilibrada": 3,
        "devolvem mais cartas": 3,
        "cada criatura que voce joga": 2,
        "contadores": 3, "contador": 3,
        "exilacao": 2,
        "lifelink": 2,
        "artefato": 1, "artefatos": 1, "equipamento": 1,
        "producao de mana": 2,
        "tesouro": 2, "tesouros": 2,
        "reanimacao": 3,
    },
}

#: desempate quando da empate (ordem de preferencia)
PREFERENCIA = ("aggro", "tempo", "midrange", "control")


# ----------------------------------------------------------------- leitura
def ler_texto(caminho: Path) -> str:
    """Le um arquivo detectando o encoding.

    Os guias do mtg32decks sao cp1252 (Windows): em UTF-8 eles viram
    'Agress<FFFD>o'. Tenta UTF-8 estrito e cai para cp1252.
    """
    bruto = caminho.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return bruto.decode(enc)
        except UnicodeDecodeError:
            continue
    return bruto.decode("latin-1", errors="replace")


def arquivos_deck(pasta: Path) -> tuple[Path | None, Path | None]:
    """(lista, guia) de uma pasta de deck.

    A lista e o .txt que nao comeca com 'precos'; o guia e o .md se
    houver, senao o .txt da lista (quando ele tiver o guia dentro).
    """
    txts = sorted(p for p in pasta.glob("*.txt") if not p.name.lower().startswith("precos"))
    lista = txts[0] if txts else None
    mds = sorted(pasta.glob("*.md"))
    guia = mds[0] if mds else None
    if guia is None:
        for t in txts:
            try:
                if "Como pilotar" in ler_texto(t):
                    guia = t
                    break
            except OSError:
                continue
    return lista, guia


def secao(texto: str, titulo: str) -> str:
    """Conteudo da secao '## titulo' (ate o proximo '## ')."""
    padrao = re.compile(
        r"^#{1,3}\s*" + re.escape(titulo) + r".*?$(.*?)(?=^#{1,3}\s|\Z)",
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    )
    m = padrao.search(texto)
    if not m:
        return ""
    return m.group(1).strip()


def plano_do_guia(texto: str) -> str:
    """O paragrafo de 'Identidade e plano' (o resumo do deck)."""
    bruto = secao(texto, "Identidade e plano")
    if not bruto:
        return ""
    return " ".join(l.strip() for l in bruto.splitlines() if l.strip())


def cabecalho_do_plano(plano: str) -> str:
    """A primeira frase do plano, antes dos dois-pontos.

    E onde o guia nomeia o estilo do deck ('Agressao com menace e custo
    reduzido', 'Dreno e carnificina', 'Motores de valor'...).
    """
    if not plano:
        return ""
    return re.split(r"[:.]", plano, maxsplit=1)[0].strip()


def como_pilotar(texto: str, limite: int = 4) -> list[str]:
    """Os primeiros itens numerados da secao 'Como pilotar'."""
    bruto = secao(texto, "Como pilotar")
    itens: list[str] = []
    for linha in bruto.splitlines():
        linha = linha.strip()
        if re.match(r"^\d+[.)]\s+", linha):
            itens.append(re.sub(r"^\d+[.)]\s+", "", linha))
        if len(itens) >= limite:
            break
    return itens


def comandante_da_lista(caminho: Path) -> str:
    """O comandante e a primeira linha da lista (convencao mtg32decks)."""
    try:
        for linha in ler_texto(caminho).splitlines():
            m = re.match(r"^\s*\d+\s+(.+?)\s*$", linha)
            if m:
                return m.group(1)
    except OSError:
        pass
    return ""


# ------------------------------------------------------------- inferencia
def _normaliza(texto: str) -> str:
    """Minusculas sem acento, para casar os termos com o texto do guia."""
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    return " ".join(
        "".join(c for c in decomposto if not unicodedata.combining(c)).split()
    )


def _conta(alvo: str, termo: str) -> int:
    """Occorrencias do termo por PALAVRA INTEIRA."""
    return len(re.findall(r"(?<![a-z0-9])" + re.escape(termo) + r"(?![a-z0-9])", alvo))


def _pontua_termos(alvo: str) -> dict[str, int]:
    pontos = {a: 0 for a in ARQUETIPOS}
    for arq, termos in TERMOS.items():
        for termo, peso in termos.items():
            if peso <= 0:
                continue
            n = _conta(alvo, termo)
            if n:
                pontos[arq] += peso * min(n, 3)
    return pontos


def _pontua_frases(cabecalho: str) -> dict[str, int]:
    pontos = {a: 0 for a in ARQUETIPOS}
    for frase, (arq, peso) in FRASES.items():
        if _conta(cabecalho, frase):
            pontos[arq] += peso
    return pontos


def inferir(plano: str, pilotar: list[str] | None = None) -> tuple[str, dict[str, int]]:
    """Infere o arquetipo do deck a partir do guia.

    Devolve (arquetipo, pontos por arquetipo).
    """
    corpo = _normaliza((plano or "") + " " + " ".join(pilotar or []))
    cabecalho = _normaliza(cabecalho_do_plano(plano or ""))

    pontos = _pontua_termos(corpo)
    cab = _pontua_frases(cabecalho)
    for arq, v in cab.items():
        pontos[arq] += v

    melhor = max(PREFERENCIA, key=lambda a: pontos[a])
    if pontos[melhor] == 0:
        return "midrange", pontos
    return melhor, pontos


def resumir(texto: str, limite: int = 400) -> str:
    """Corta o texto no limite, na quebra de frase mais proxima."""
    texto = " ".join(texto.split())
    if len(texto) <= limite:
        return texto
    corte = texto[:limite]
    for sep in (". ", "; ", ", "):
        pos = corte.rfind(sep)
        if pos > limite * 0.5:
            return corte[: pos + 1].rstrip()
    return corte.rstrip() + "..."


# ------------------------------------------------------------------- CLI
def _curto(comandante: str) -> str:
    """Nome curto do agente: a PRIMEIRA PALAVRA do nome do comandante.

    Os guias usam formatos diferentes de nome ('Mizzix of the Izmagnus',
    'Sarkhan the Masterless', 'Ertha Jo, Frontier Mentor', 'Moon Girl and
    Devil Dinosaur') e nao ha regra de epiteto confiavel. A primeira
    palavra e estavel e unica nos 33 decks.
    """
    base = comandante.split(",")[0].strip()
    return base.split()[0] if base.split() else ""


def nome_curto(pasta: Path) -> str:
    """Nome curto do agente: primeiro nome do comandante da lista."""
    for txt in sorted(p for p in pasta.glob("*.txt") if not p.name.lower().startswith("precos")):
        cmd = comandante_da_lista(txt)
        if cmd:
            return _curto(cmd)
    return pasta.name.split(",")[0].split(" ")[0]


def main() -> int:
    import json
    import sys

    raiz = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\mtg32decks")
    manual: dict[str, str] = {}
    config = Path(__file__).resolve().parents[1] / "mesas.json"
    if config.exists():
        try:
            dados = json.loads(config.read_text(encoding="utf-8"))
            for nome, spec in (dados.get("decks") or {}).items():
                if isinstance(spec, dict):
                    manual[nome] = spec.get("arquetipo") or ""
        except (OSError, json.JSONDecodeError):
            pass

    print(f"{'deck':<22}{'inferido':<11}{'manual':<11}{'cabecalho do plano'}")
    print("-" * 100)
    acertos = 0
    total = 0
    divergencias = []
    for pasta in sorted(p for p in raiz.iterdir() if p.is_dir()):
        _lista, guia = arquivos_deck(pasta)
        if guia is None:
            continue
        texto = ler_texto(guia)
        plano = plano_do_guia(texto)
        itens = como_pilotar(texto)
        arq, pontos = inferir(plano, itens)
        nome = nome_curto(pasta)
        ref = manual.get(nome, "")
        if ref:
            total += 1
            if ref == arq:
                acertos += 1
            else:
                divergencias.append((nome, ref, arq, pontos))
        print(f"{nome[:21]:<22}{arq:<11}{ref or '-':<11}{cabecalho_do_plano(plano)[:52]}")

    if total:
        print()
        print(f"acerto: {acertos}/{total} ({100 * acertos // total}%)")
        if divergencias:
            print("\ndivergencias:")
            for nome, ref, obt, pontos in divergencias:
                print(f"  {nome:<22} manual={ref:<10} inferido={obt:<10} {pontos}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
