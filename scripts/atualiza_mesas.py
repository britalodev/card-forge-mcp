"""Atualiza o mesas.json a partir dos decks em C:\\mtg32decks.

Este e o COMANDO UNICO para adicionar um deck novo:

  1. joga a pasta do deck em C:\\mtg32decks (lista .txt + guia .md/.txt)
  2. python scripts\\atualiza_mesas.py
  3. python scripts\\valida_decks.py   (ou o --validar daqui)

O que ele faz:
 - indexa cada pasta: lista, guia, comandante, plano ("Identidade e
   plano") e "como pilotar";
 - infere o ARQUETIPO a partir do guia (scripts/inferir_arquetipo.py);
 - MESCLA no mesas.json: nunca apaga deck nem mesa, nunca sobrescreve um
   arquetipo marcado como manual;
 - valida cada deck contra a engine (legalidade + cartas ausentes).

Opcoes:
  --raiz DIR      onde estao as pastas de deck (default C:\\mtg32decks)
  --sem-validar   nao roda a checagem na engine (mais rapido)
  --json ARQ      salva o relatorio em JSON
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))

from inferir_arquetipo import (  # noqa: E402
    _curto,
    arquivos_deck,
    cabecalho_do_plano,
    como_pilotar,
    comandante_da_lista,
    inferir,
    ler_texto,
    plano_do_guia,
    resumir,
)

CONFIG = RAIZ / "mesas.json"
RAIZ_DECKS = Path(r"C:\mtg32decks")
LIMITE_PLANO = 400


def indexar(raiz_decks: Path) -> list[dict]:
    """Le todas as pastas de deck e devolve o indice."""
    indice = []
    for pasta in sorted(p for p in raiz_decks.iterdir() if p.is_dir()):
        lista, guia = arquivos_deck(pasta)
        if lista is None:
            indice.append({"pasta": pasta.name, "erro": "sem lista .txt"})
            continue

        comandante = comandante_da_lista(lista)
        nome = _curto(comandante) if comandante else pasta.name.split(",")[0].split(" ")[0]

        plano = ""
        pilotar: list[str] = []
        if guia is not None:
            texto = ler_texto(guia)
            plano = plano_do_guia(texto)
            pilotar = como_pilotar(texto, 4)

        if plano or pilotar:
            arq, pontos = inferir(plano, pilotar)
        else:
            # sem guia nao da para inferir: None = "nao mexe no rotulo atual"
            arq, pontos = None, {}

        indice.append(
            {
                "nome": nome,
                "pasta": pasta.name,
                "guia": guia.name if guia else None,
                "comandante": comandante,
                "plano": resumir(plano, LIMITE_PLANO),
                "pilotar": pilotar,
                "arquetipo": arq,
                "pontos": pontos,
                "tem_guia": guia is not None,
            }
        )
    return indice


def mesclar(indice: list[dict]) -> tuple[dict, dict]:
    """Mescla o indice no mesas.json. Devolve (resumo, dados)."""
    if CONFIG.exists():
        try:
            dados = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            dados = {}
    else:
        dados = {}

    decks = dados.get("decks")
    if not isinstance(decks, dict):
        decks = {}
    mesas = dados.get("mesas")
    if not isinstance(mesas, dict):
        mesas = {}

    novos: list[str] = []
    arquetipos_mudaram: list[tuple[str, str, str]] = []
    sem_guia: list[str] = []
    planos_mudaram: list[str] = []

    for item in indice:
        if item.get("erro"):
            continue
        nome = item["nome"]
        if not item["tem_guia"]:
            sem_guia.append(nome)

        spec = decks.get(nome)
        if not isinstance(spec, dict):
            spec = {}
            decks[nome] = spec
            novos.append(nome)
        else:
            spec.setdefault("pasta", item["pasta"])

        # arquetipo: o inferido entra, a menos que o usuario tenha fixado
        # ou o deck nao tenha guia (aí o rotulo atual e preservado)
        if item["arquetipo"] and not spec.get("arquetipo_manual"):
            antes = spec.get("arquetipo")
            if antes and antes != item["arquetipo"]:
                arquetipos_mudaram.append((nome, antes, item["arquetipo"]))
            spec["arquetipo"] = item["arquetipo"]
        spec.setdefault("arquetipo", "midrange")

        if item.get("guia"):
            spec["guia"] = item["guia"]
        if item.get("comandante"):
            spec["comandante"] = item["comandante"]
        if item.get("plano"):
            if spec.get("plano") != item["plano"]:
                planos_mudaram.append(nome)
            spec["plano"] = item["plano"]
        if item.get("pilotar"):
            spec["pilotar"] = item["pilotar"]
        spec.setdefault("arquetipo_manual", False)

    dados["decks"] = decks
    dados["mesas"] = mesas
    dados.setdefault(
        "_comentario",
        "Fonte da verdade das mesas. 'decks' mapeia nome do agente -> pasta "
        "em C:\\mtg32decks + arquetipo + o plano do deck (vai no prompt do "
        "LLM). 'mesas' mapeia nome da mesa -> 4 agentes. Gerado por "
        "scripts/atualiza_mesas.py.",
    )

    resumo = {
        "novos": novos,
        "arquetipos_mudaram": arquetipos_mudaram,
        "sem_guia": sem_guia,
        "planos_mudaram": planos_mudaram,
    }
    return resumo, dados


def validar(raiz_decks: Path, indice: list[dict]) -> list[dict]:
    """Checa legalidade e cartas ausentes na engine."""
    sys.path.insert(0, str(RAIZ / "src"))
    from card_forge_mcp.server import forge_deck_check  # noqa: PLC0415

    linhas = []
    for item in indice:
        if item.get("erro"):
            continue
        pasta = raiz_decks / item["pasta"]
        try:
            check = forge_deck_check(str(pasta), format="Commander")
        except Exception as exc:  # noqa: BLE001
            linhas.append({"deck": item["nome"], "erro": str(exc)})
            continue
        faltando = check.get("cards_not_in_engine") or []
        engine = check.get("engine_conformance") or {}
        linhas.append(
            {
                "deck": item["nome"],
                "cartas": check.get("total_cards"),
                "legal": bool(check.get("legal")),
                "fora_da_engine": faltando,
                "problemas": [p.get("code") for p in (check.get("problems") or [])],
                "engine_legal": engine.get("legal"),
                "engine_problemas": [
                    (p.get("code") or "") + ": " + (p.get("message") or "").split("\n")[0]
                    for p in (engine.get("problems") or [])
                ],
                "usavel": bool(check.get("legal")) and not faltando,
            }
        )
    return linhas


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raiz", default=str(RAIZ_DECKS))
    ap.add_argument("--sem-validar", action="store_true")
    ap.add_argument("--json", default="", help="salva o relatorio em JSON")
    args = ap.parse_args()

    raiz_decks = Path(args.raiz)
    if not raiz_decks.is_dir():
        print(f"pasta de decks nao encontrada: {raiz_decks}")
        return 1

    print(f"indexando {raiz_decks}...")
    indice = indexar(raiz_decks)
    ok = [i for i in indice if not i.get("erro")]
    print(f"  {len(ok)} decks indexados")

    resumo, dados = mesclar(indice)
    CONFIG.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nmesas.json atualizado ({len(dados['decks'])} decks, {len(dados['mesas'])} mesas)")
    if resumo["novos"]:
        print(f"  decks novos      : {', '.join(resumo['novos'])}")
    if resumo["arquetipos_mudaram"]:
        print("  arquetipo mudou  :")
        for nome, antes, depois in resumo["arquetipos_mudaram"]:
            print(f"    {nome:<14} {antes} -> {depois}")
    if resumo["planos_mudaram"]:
        print(f"  plano atualizado : {len(resumo['planos_mudaram'])} deck(s)")
    if resumo["sem_guia"]:
        print(f"  SEM GUIA (mantido o arquetipo atual): {', '.join(resumo['sem_guia'])}")

    relatorio = {"resumo": {k: v for k, v in resumo.items()}, "decks": indice}

    if not args.sem_validar:
        print("\nvalidando contra a engine...")
        linhas = validar(raiz_decks, indice)
        jogaveis = [l for l in linhas if l.get("usavel")]
        problemas = [l for l in linhas if not l.get("usavel")]
        print(f"  {len(jogaveis)}/{len(linhas)} decks jogaveis")
        for l in problemas:
            detalhe = ", ".join(l.get("fora_da_engine") or []) or ", ".join(
                l.get("problemas") or []
            )
            print(f"    {l['deck']:<14} {detalhe[:70]}")
        for l in linhas:
            if l.get("engine_legal") is False:
                print(
                    f"    {l['deck']:<14} [engine reprova, mas o jogo aceita] "
                    f"{'; '.join(l.get('engine_problemas') or [])[:60]}"
                )
        relatorio["validacao"] = linhas

    if args.json:
        Path(args.json).write_text(
            json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\nrelatorio: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
