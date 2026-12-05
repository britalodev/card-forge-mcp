"""Cliente LLM do agente: MiniMax direto (Anthropic-compatible).

Por que direto e nao pela API do opencode serve:
  - o modelo default do serve (opencode/subq-savant-1.4-free) tem cota
    limitada ("provider.quota") e o servidor ignora agent/model no prompt,
    entao nao da para trocar de modelo por sessao;
  - a chave do MiniMax esta em ~/.local/share/opencode/auth.json e o
    endpoint e https://api.minimax.io/anthropic/v1/messages.

A resposta traz blocos "thinking" e "text"; o texto util e o bloco text.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

AUTH = Path.home() / ".local" / "share" / "opencode" / "auth.json"
URL = "https://api.minimax.io/anthropic/v1/messages"
MODELO_PADRAO = os.environ.get("AGENT_MODEL", "MiniMax-M3.1-Flash")


class ErroLLM(RuntimeError):
    """O provedor recusou a chamada."""


class ClienteMiniMax:
    def __init__(self, modelo: str = MODELO_PADRAO, timeout: float = 90.0) -> None:
        self.modelo = modelo
        self.timeout = timeout
        self.chave = self._chave()

    @staticmethod
    def _chave() -> str:
        env = os.environ.get("MINIMAX_API_KEY")
        if env:
            return env
        try:
            return json.loads(AUTH.read_text(encoding="utf-8"))["minimax"]["key"]
        except (OSError, KeyError, json.JSONDecodeError) as exc:
            raise ErroLLM(
                "sem chave do MiniMax: defina MINIMAX_API_KEY ou "
                "~/.local/share/opencode/auth.json"
            ) from exc

    def perguntar(self, prompt: str, sistema: str = "", max_tokens: int = 400) -> str:
        """Envia o prompt e devolve o texto da resposta."""
        msgs: list[dict[str, Any]] = []
        if sistema:
            msgs.append({"role": "user", "content": sistema})
        msgs.append({"role": "user", "content": prompt})
        corpo = {
            "model": self.modelo,
            "max_tokens": max_tokens,
            "messages": msgs,
        }
        req = urllib.request.Request(
            URL,
            data=json.dumps(corpo).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.chave}",
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                dados = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detalhe = exc.read().decode("utf-8", "replace")[:200]
            raise ErroLLM(f"HTTP {exc.code}: {detalhe}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ErroLLM(f"{type(exc).__name__}: {exc}") from exc
        textos = [
            c.get("text")
            for c in (dados.get("content") or [])
            if c.get("type") == "text"
        ]
        return "\n".join(t for t in textos if t).strip()


if __name__ == "__main__":
    c = ClienteMiniMax()
    for i in range(3):
        t0 = time.monotonic()
        try:
            r = c.perguntar(
                'Responda APENAS com JSON, sem mais nada: {"escolha":[%d]}' % i
            )
            print(f"  {time.monotonic() - t0:5.1f}s -> {r!r}")
        except ErroLLM as exc:
            print("  ERRO:", exc)
