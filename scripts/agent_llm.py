"""Agente que joga UMA cadeira de Commander, decidindo com um LLM.

Fluxo:
  1. espera a pergunta da SUA cadeira (filtra por `question.seat`);
  2. monta o contexto (minha mao, tabuleiro, vida dos adversarios, turno,
     fase) e as opcoes oferecidas;
  3. pergunta ao LLM qual indice escolher;
  4. responde a pergunta.

O LLM e o Ollama do PC de casa, com o modelo definido no `opencode.json`
(agent `jogador`). Cada agente tem seu proprio historico de conversa, para as
decisoes nao se misturarem entre cadeiras.

    python scripts/agent_llm.py --session sess-1 --seat 0 --nome Vren
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent_ctx  # noqa: E402
from llm_ollama import ClienteOllama, ErroLLM  # noqa: E402

SISTEMA = """\
Voce joga Magic: The Gathering numa mesa Commander de 4 jogadores. Voce
controla UMA cadeira e suas decisoes definem o resultado.

Leia o estado e responda APENAS com JSON: {"escolha":[indices],"motivo":"curto"}
Os indices sao BASE 0 (0 = primeira opcao da lista "opcoes"). Se nao quiser
fazer nada agora, responda {"escolha":[],"motivo":"..."}.

Regras por tipo de pergunta:
- "spell": escolha a melhor carta para conjurar AGORA entre as opcoes, ou
  passe prioridade (escolha []) se nada valer a pena. Prefira remocao de
  permanente importante do oponente; senao terra se precisa de mana; senao
  criatura/valor que melhore seu tabuleiro. Nao gaste remocao em alvo fraco.
- "target": escolha o alvo. Prefira permanente do oponente (o mais
  importante: construtor de tokens, criatura grande) a jogador. Se so houver
  jogador, aponte para o mais fraco.
- "attackers": ataque com as criaturas que VALE a pena: poder de trade,
  pressao, bloquear o oponente. Pode responder [] (nao atacar).
- "blockers": bloqueie o que ameaca seu Commander ou suas criaturas-chave.
  Pode responder [] (nao bloqueia).
- "block_target": escolha o atacante que o bloqueador vai bloquear.
- "damage": um indice por ponto de dano, distribute nos bloqueadores.
- "mulligan": [0] mantem a mao; [1] faz mulligan (so se a mao for ruim).
- "sacrifice"/"cards"/"discard": escolha a carta mais irrelevante.
- "number"/"value": escolha um valor razoavel.
- "binary"/"confirm": [0] e sim, [1] e nao.

Seja concreto e rapido: responda so o JSON, sem explicacao longa.
"""


#: Diretriz de estilo por arquetipo. CURTA de proposito: prompt longo faz o
#: modelo raciocinar demais e estourar o max_tokens (a resposta volta vazia).
ESTRATEGIAS: dict[str, str] = {
    "aggro": (
        "Estilo AGGRO: baixe o mais rapido possivel e ataque com tudo. "
        "Use remocao so em permanente que realmente bloqueie seu ataque; "
        "remover o Commander do oponente e o objetivo final."
    ),
    "tempo": (
        "Estilo TEMPO: remova o que atrapalha, use contadores e golpes por "
        "dano, e jogue na initiative para atacar antes do oponente se "
        "recuperar. Remova a criatura mais importante do tabuleiro."
    ),
    "midrange": (
        "Estilo MIDRANGE: value cada carta pelo custo, use rampa e tokens "
        "para manter presenca no tabuleiro, e ataque quando estiver "
        "favoravel. Remova o que ameaca o seu Commander."
    ),
    "control": (
        "Estilo CONTROLE: tire recursos do oponente, use remocao quando "
        "precisar respirar e drene a vida dele com fadiga. Ataque so "
        "quando for uma troca boa."
    ),
}


def sistema_para(arquetipo: str, plano: str = "") -> str:
    """Prompt de sistema: instrucoes + diretriz do arquetipo + plano do deck.

    O plano vem do guia do deck (secao 'Identidade e plano') e diz COMO
    aquele deck deve ser pilotado. Sem ele, o agente so tem o rotulo
    ('aggro') e joga de um jeito generico; com ele, joga o deck como o
    guia manda.

    O plano entra no prompt de SISTEMA (persistente: nao cresce a cada
    decisao) e vem limitado a 400 caracteres, para o modelo local nao
    raciocinar demais e estourar o max_tokens.
    """
    partes = [SISTEMA]
    estilo = ESTRATEGIAS.get((arquetipo or "").strip().lower())
    if estilo:
        partes.append(estilo)
    if plano:
        partes.append(
            "PLANO DESTE DECK (do guia de como pilotar, siga):\n" + plano[:400]
        )
    return "\n\n".join(partes)


def extrair_escolha(texto: str) -> list[int] | None:
    """Extrai a lista de indices do JSON do LLM.

    Tolerante: o modelo pode devolver o JSON surrounded de texto, com
    trailing, ou truncado (quando max_tokens acaba no meio). Tenta varios
    cortes.
    """
    if not texto:
        return None
    for bloco in _blocos_json(texto):
        try:
            dados = json.loads(bloco)
        except json.JSONDecodeError:
            continue
        if not isinstance(dados, dict):
            continue
        escolha = dados.get("escolha")
        if escolha is None:
            escolha = dados.get("choice", dados.get("indices"))
        if isinstance(escolha, bool):
            return []
        if isinstance(escolha, int):
            return [escolha]
        if isinstance(escolha, list):
            out: list[int] = []
            for x in escolha:
                if isinstance(x, bool):
                    continue
                if isinstance(x, int):
                    out.append(x)
                elif isinstance(x, str) and re.fullmatch(r"-?\d+", x.strip()):
                    out.append(int(x.strip()))
            return out
        if escolha is None:
            return []
    return None


def _blocos_json(texto: str) -> list[str]:
    """Cortes candidatos do texto para achar um JSON."""
    blocos = [texto.strip()]
    # cada objeto JSON balanceado no texto
    profundidade = 0
    inicio = -1
    for i, ch in enumerate(texto):
        if ch == "{":
            if profundidade == 0:
                inicio = i
            profundidade += 1
        elif ch == "}":
            profundidade -= 1
            if profundidade == 0 and inicio >= 0:
                blocos.append(texto[inicio : i + 1])
                inicio = -1
    # do primeiro '{' ate o fim (JSON truncado)
    i = texto.find("{")
    if i >= 0:
        blocos.append(texto[i:])
    return blocos


def _resumir(lista: list[str], limite: int = 8) -> str:
    """Primeiros N itens + '(+N)' para o resto."""
    if not lista:
        return "(vazio)"
    if len(lista) <= limite:
        return ", ".join(lista)
    return ", ".join(lista[:limite]) + f" (+{len(lista) - limite})"


def montar_prompt(ctx: dict[str, Any], nome: str, arquetipo: str = "") -> str:
    """Monta o prompt: estado da mesa + pergunta + opcoes.

    Curto de proposito: prompt longo faz o modelo raciocinar demais e
    estourar o max_tokens (a resposta volta vazia).
    """
    p = ctx.get("pergunta") or {}
    linhas = [
        f"Voce e {nome}. Turno {ctx.get('turno')}, fase {ctx.get('fase')}, "
        f"sua cadeira {ctx.get('minha_cadeira')}.",
    ] + (
        [f"Seu estilo de jogo e {arquetipo.upper()}."]
        if arquetipo
        else []
    ) + [
        "",
        "MESA:",
    ]
    for s in ctx.get("mesa", []):
        tag = "SUA" if s.get("eu") else f"oponente seat{s.get('seat')}"
        if s.get("eu"):
            mao = _resumir(s.get("mao") or [], 12)
        else:
            mao = "(oculta)"
        pers = _resumir(s.get("tabuleiro") or [], 8)
        linhas.append(
            f"  seat{s.get('seat')} [{tag}] vida={s.get('vida')} "
            f"em_jogo={s.get('em_jogo')} | mao: {mao} | tabuleiro: {pers}"
        )
    linhas += [
        "",
        f"PERGUNTA ({p.get('kind')}) id={p.get('id')} min={p.get('min')} max={p.get('max')}",
    ]
    extra = p.get("contexto") or {}
    if "hand" in extra:
        nomes = [f"{c.get('name')} ({c.get('current_pt')})" for c in extra["hand"] if c.get("name")]
        linhas.append(f"  sua mao: {_resumir(nomes, 12)}")
    linhas.append("  OPCOES:")
    for o in p.get("opcoes") or []:
        linhas.append(f"    [{o.get('indice')}] {o.get('label')}")
    linhas += ["", "Responda so com JSON."]
    return "\n".join(linhas)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True, help="id da sessao da partida")
    ap.add_argument("--seat", type=int, required=True)
    ap.add_argument("--nome", default="Agente")
    ap.add_argument("--arquetipo", default="", help="aggro|control|tempo|midrange")
    ap.add_argument("--max-decisoes", type=int, default=1200)
    ap.add_argument("--log", default="")
    args = ap.parse_args()

    llm = ClienteOllama()

    def registrar(msg: str) -> None:
        if args.log:
            with open(args.log, "a", encoding="utf-8") as fh:
                fh.write(f"[seat{args.seat}] {msg}\n")

    registrar(f"inicio: sessao={args.session} nome={args.nome}")
    decidir = 0
    falhas = 0
    sem_escolha = 0
    while decidir < args.max_decisoes:
        ctx = agent_ctx.contexto(args.session, args.seat)
        if ctx.get("fim"):
            registrar(f"FIM {ctx.get('status')} turno={ctx.get('turn')}")
            break
        if ctx.get("esperando") or ctx.get("pergunta_de_outro"):
            time.sleep(0.15)
            continue
        p = ctx.get("pergunta") or {}
        prompt = montar_prompt(ctx, args.nome)
        escolha: list[int] | None = None
        # max_tokens pequeno demais: o modelo gasta tudo no bloco "thinking" e o
        # "text" sai vazio. Com 800+ a resposta vem. Se vier vazia, sobe.
        for tokens in (800, 1600):
            try:
                texto = llm.perguntar(prompt, sistema=SISTEMA, max_tokens=tokens)
            except ErroLLM as exc:
                falhas += 1
                registrar(f"LLM falhou: {str(exc)[:160]}")
                time.sleep(2.0)
                if falhas > 40:
                    registrar("abandonando: LLM indisponivel")
                    return 1
                break
            escolha = extrair_escolha(texto)
            if escolha is not None:
                break
            sem_escolha += 1
            registrar(f"sem JSON (max_tokens={tokens}): {texto[:120]!r}")
        if escolha is None:
            continue
        n_opcoes = len(p.get("opcoes") or [])
        validos = [i for i in escolha if 0 <= i < n_opcoes]
        minimo = int(p.get("min") or 0)
        maximo = p.get("max")
        if len(validos) < minimo:
            for i in range(n_opcoes):
                if len(validos) >= minimo:
                    break
                if i not in validos:
                    validos.append(i)
        if maximo is not None:
            validos = validos[: int(maximo)]
        agent_ctx.responder(args.session, int(p["id"]), validos)
        decidir += 1
        rotulos = [
            str((p.get("opcoes") or [])[i].get("label")) for i in validos[:3] if i < n_opcoes
        ]
        registrar(
            f"decisao {decidir}: {p.get('kind')} id={p.get('id')} -> {validos} {rotulos}"
        )

    registrar(f"total={decidir} falhas_llm={falhas} sem_escolha={sem_escolha}")
    print(f"[seat{args.seat}] total={decidir} falhas_llm={falhas} sem_escolha={sem_escolha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
