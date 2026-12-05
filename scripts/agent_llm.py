"""Agente que joga UMA cadeira de Commander, decidindo com um LLM.

Fluxo:
  1. espera a pergunta da SUA cadeira (filtra por `question.seat`);
  2. monta o contexto (minha mao, tabuleiro, vida dos adversarios, turno,
     fase) e as opcoes oferecidas;
  3. pergunta ao LLM qual indice escolher;
  4. responde a pergunta.

O LLM e chamado pela API do opencode serve (HTTP + Basic auth). Cada agente
tem sua propria sessao na API, para as conversas nao se misturarem.

    python scripts/agent_llm.py --session sess-1 --seat 0 --nome Vren
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent_ctx  # noqa: E402

CFG_OPENCODE = Path.home() / ".config" / "opencode" / "service.json"
BASE_OPENCODE = "http://127.0.0.1:49374"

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


class ClienteLLM:
    """Cliente da API do opencode serve."""

    def __init__(self, base: str = BASE_OPENCODE) -> None:
        self.base = base.rstrip("/")
        self.sessao: str | None = None

    def _auth(self) -> str:
        senha = json.loads(CFG_OPENCODE.read_text(encoding="utf-8"))["password"]
        par = base64.b64encode(f"opencode:{senha}".encode("utf-8")).decode("ascii")
        return f"Basic {par}"

    def _req(self, method: str, path: str, corpo: dict[str, Any] | None = None) -> Any:
        dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
        req = urllib.request.Request(
            f"{self.base}{path}",
            data=dados,
            headers={
                "Content-Type": "application/json",
                "Authorization": self._auth(),
            },
            method=method,
        )
        with urllib.request.urlopen(req, timeout=240) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def criar_sessao(self, titulo: str) -> str:
        r = self._req("POST", "/api/session", {"title": titulo})
        self.sessao = (r.get("data") or r)["id"]
        return self.sessao

    def mensagens(self) -> list[dict[str, Any]]:
        r = self._req("GET", f"/api/session/{self.sessao}/message")
        return r.get("data") or []

    def perguntar(self, texto: str, timeout: float = 120.0) -> str:
        antes = {m.get("id") for m in self.mensagens()}
        self._req("POST", f"/api/session/{self.sessao}/prompt", {"text": texto})
        limite = time.monotonic() + timeout
        while time.monotonic() < limite:
            novas = [
                m
                for m in self.mensagens()
                if m.get("id") not in antes and m.get("type") == "assistant"
            ]
            for m in reversed(novas):
                t = "\n".join(
                    c.get("text") or ""
                    for c in (m.get("content") or [])
                    if c.get("type") == "text"
                ).strip()
                if t:
                    return t
            time.sleep(0.35)
        raise TimeoutError(f"sem resposta do LLM em {timeout}s")


def extrair_escolha(texto: str) -> list[int] | None:
    """Extrai a lista de indices do JSON do LLM."""
    if not texto:
        return None
    i = texto.find("{")
    j = texto.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        dados = json.loads(texto[i : j + 1])
    except json.JSONDecodeError:
        return None
    escolha = dados.get("escolha")
    if escolha is None:
        escolha = dados.get("choice", dados.get("indices"))
    if isinstance(escolha, int):
        return [escolha]
    if isinstance(escolha, list):
        out = []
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


def montar_prompt(ctx: dict[str, Any], nome: str) -> str:
    """Monta o prompt: estado da mesa + pergunta + opcoes."""
    p = ctx.get("pergunta") or {}
    linhas = [
        f"Voce e {nome}. Turno {ctx.get('turno')}, fase {ctx.get('fase')}, "
        f"sua cadeira {ctx.get('minha_cadeira')}.",
        "",
        "MESA:",
    ]
    for s in ctx.get("mesa", []):
        tag = "SUA" if s.get("eu") else f"oponente seat{s.get('seat')}"
        mao = ", ".join(s.get("mao") or []) if s.get("eu") else "(oculta)"
        pers = ", ".join(s.get("tabuleiro") or []) or "(vazio)"
        linhas.append(
            f"  seat{s.get('seat')} [{tag}] vida={s.get('vida')} "
            f"em_jogo={s.get('em_jogo')} | sua mao: {mao} | tabuleiro: {pers}"
        )
    linhas += ["", f"PERGUNTA ({p.get('kind')}) id={p.get('id')} min={p.get('min')} max={p.get('max')}"]
    extra = p.get("contexto") or {}
    if "hand" in extra:
        nomes = [c.get("name") for c in extra["hand"] if c.get("name")]
        linhas.append(f"  sua mao: {', '.join(nomes)}")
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
    ap.add_argument("--max-decisoes", type=int, default=500)
    ap.add_argument("--log", default="")
    args = ap.parse_args()

    llm = ClienteLLM()
    llm.criar_sessao(f"agente-{args.nome}-seat{args.seat}")

    def registrar(msg: str) -> None:
        if args.log:
            with open(args.log, "a", encoding="utf-8") as fh:
                fh.write(f"[seat{args.seat}] {msg}\n")

    registrar(f"inicio: sessao partida={args.session} nome={args.nome}")
    decidir = 0
    falhas_llm = 0
    sem_escolha = 0
    while decidir < args.max_decisoes:
        ctx = agent_ctx.contexto(args.session, args.seat)
        if ctx.get("fim"):
            registrar(f"FIM {ctx.get('status')} turno={ctx.get('turn')}")
            break
        if ctx.get("esperando") or ctx.get("pergunta_de_outro"):
            time.sleep(0.2)
            continue
        p = ctx.get("pergunta") or {}
        prompt = montar_prompt(ctx, args.nome)
        escolha: list[int] | None = None
        try:
            texto = llm.perguntar(prompt, timeout=120.0)
            escolha = extrair_escolha(texto)
            if escolha is None:
                sem_escolha += 1
                registrar(f"LLM sem JSON: {texto[:100]!r}")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            falhas_llm += 1
            registrar(f"LLM falhou: {str(exc)[:120]}")
            time.sleep(1.0)
            continue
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

    registrar(f"total={decidir} falhas_llm={falhas_llm} sem_escolha={sem_escolha}")
    print(f"[seat{args.seat}] total={decidir} falhas_llm={falhas_llm} sem_escolha={sem_escolha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
