"""Cliente LLM do agente: Ollama (PC de casa), OpenAI-compatible.

O modelo vem do opencode.json -- o agente `jogador` la define qual modelo
joga. Nada de hardcode: trocar o modelo e trocar uma linha no config.

Por que Ollama e nao a API do opencode serve nem o MiniMax na nuvem:
  - o opencode serve ignora agent/model no prompt, e o modelo default dele
    (opencode/subq-savant-1.4-free) tem cota que minhas chamadas de teste
    esgotaram;
  - o MiniMax (plano do usuario) tem cota de tokens que o proprio teste
    esgotou -- e, mesmo reposta, e dinheiro do usuario;
  - o Ollama e local: sem cota, sem custo, sem latencia de fila.

Endpoints:
  ollama: http://100.67.86.84:11434/v1 (openai-compatible)
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CONFIG_OPENCODE = Path.home() / ".config" / "opencode" / "opencode.json"


class ErroLLM(RuntimeError):
    """O provedor recusou a chamada."""


def _config() -> dict[str, Any]:
    """Le o opencode.json.

    O arquivo tem COMENTARIOS (JSONC) -- o json do Python nao aceita. Tiramos
    os comentarios de linha antes de parsear.
    """
    try:
        bruto = CONFIG_OPENCODE.read_text(encoding="utf-8")
    except OSError:
        return {}
    # remove //... (fora de string) e /*...*/, e tira trailing commas
    sem_bloco = re.sub(r"/\*.*?\*/", "", bruto, flags=re.S)
    sem_linha = re.sub(r"(^|\s)//[^\n]*", r"\1", sem_bloco)
    sem_virgula = re.sub(r",(\s*[}\]])", r"\1", sem_linha)
    try:
        return json.loads(sem_virgula)
    except json.JSONDecodeError:
        return {}


def modelo_do_jogador() -> tuple[str, str, str]:
    """(provider, modelo, base_url) do agente `jogador` no opencode.json.

    O agent define o modelo; o provider define o baseURL. Se o agent nao
    existir, cai no primeiro provider configurado.
    """
    cfg = _config()
    providers = cfg.get("provider") or {}
    agent = ((cfg.get("agent") or {}).get("jogador") or {})
    modelo = agent.get("model") or ""
    if not modelo:
        # sem agent: usa o primeiro provider com modelo
        for pid, p in providers.items():
            mods = (p.get("models") or {})
            if mods:
                modelo = f"{pid}/{next(iter(mods))}"
                break
    if "/" in modelo:
        pid, mod = modelo.split("/", 1)
    else:
        pid, mod = "", modelo
    prov = providers.get(pid) or {}
    base = ((prov.get("options") or {}).get("baseURL") or "").rstrip("/")
    return pid, mod, base


class ClienteOllama:
    def __init__(self, timeout: float = 180.0) -> None:
        self.timeout = timeout
        self.provider, self.modelo, self.base = modelo_do_jogador()
        if not self.base:
            raise ErroLLM(
                "sem baseURL para o modelo do jogador: defina agent.jogador.model "
                "e provider.<id>.options.baseURL no opencode.json"
            )
        self.ultimo_stop = ""
        #: o Ollama pode reiniciar e ficar inacessivel por um instante
        #: (a conexao cai com timeout): espera antes de desistir.
        self.espera_reconexao = 30.0

    def perguntar(
        self,
        prompt: str,
        sistema: str = "",
        max_tokens: int = 400,
        tentativas: int = 5,
    ) -> str:
        """Envia o prompt e devolve o texto da resposta."""
        msgs: list[dict[str, Any]] = []
        if sistema:
            msgs.append({"role": "system", "content": sistema})
        msgs.append({"role": "user", "content": prompt})
        corpo = {
            "model": self.modelo,
            "messages": msgs,
            "max_tokens": max_tokens,
            "temperature": 0.3,
            "stream": False,
        }
        ultimo = ""
        for tentativa in range(tentativas):
            req = urllib.request.Request(
                f"{self.base}/chat/completions",
                data=json.dumps(corpo).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    dados = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                ultimo = f"HTTP {exc.code}: " + exc.read().decode("utf-8", "replace")[:200]
                time.sleep(2.0 * (tentativa + 1))
                continue
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                # o Ollama reiniciou / ficou sem responder: espera e tenta de novo
                ultimo = f"{type(exc).__name__}: {exc}"
                time.sleep(self.espera_reconexao * (tentativa + 1))
                continue
            escolha = (dados.get("choices") or [{}])[0]
            txt = (escolha.get("message") or {}).get("content") or ""
            self.ultimo_stop = str(escolha.get("finish_reason") or "")
            return txt.strip()
        raise ErroLLM(ultimo or "sem resposta")


if __name__ == "__main__":
    c = ClienteOllama()
    print(f"provider={c.provider} modelo={c.modelo} base={c.base}")
    for i in range(3):
        t0 = time.monotonic()
        try:
            r = c.perguntar(
                'Responda APENAS com JSON, sem mais nada: {"escolha":[%d],"motivo":"x"}' % i
            )
            print(f"  {time.monotonic() - t0:5.1f}s -> {r[:80]!r}")
        except ErroLLM as exc:
            print("  ERRO:", str(exc)[:200])
