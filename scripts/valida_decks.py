"""Valida todos os decks de uma pasta contra a engine Card-Forge.

Antes de uma mesa com decks novos, precisa-se saber:
 - a lista e legal no formato (tamanho, singleton, banidos, cor);
 - TODAS as cartas existem na engine (carta fora da engine = partida
   quebra no meio, como ja aconteceu);
 - a engine aceita a lista como legal.

Uso:
    python scripts/valida_decks.py [--raiz C:\\mtg32decks] [--json saida.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from card_forge_mcp.decks import resolve_deck  # noqa: E402
from card_forge_mcp.server import forge_deck_check  # noqa: E402

RAIZ_PADRAO = Path(r"C:\mtg32decks")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raiz", default=str(RAIZ_PADRAO))
    ap.add_argument("--formato", default="Commander")
    ap.add_argument("--json", default="", help="salva o resultado em JSON")
    args = ap.parse_args()

    raiz = Path(args.raiz)
    pastas = sorted(p for p in raiz.iterdir() if p.is_dir())
    if not pastas:
        print(f"nenhuma pasta de deck em {raiz}")
        return 1

    print(f"validando {len(pastas)} decks em {raiz} (formato {args.formato})\n")
    print(f"{'deck':<44}{'cartas':>7}  {'legal':<6}{'engine':<8}{'fora da engine':<16}problemas")
    print("-" * 130)

    linhas = []
    bons = []
    for pasta in pastas:
        try:
            deck = resolve_deck(str(pasta))
            check = forge_deck_check(str(pasta), format=args.formato)
        except Exception as exc:  # noqa: BLE001
            print(f"{pasta.name[:43]:<44}{'ERRO':>7}  {str(exc)[:40]}")
            linhas.append({"deck": pasta.name, "erro": str(exc)})
            continue

        faltando = check.get("cards_not_in_engine") or []
        problemas = [p.get("code") for p in (check.get("problems") or [])]
        engine = check.get("engine_conformance") or {}
        legal = bool(check.get("legal"))
        engine_legal = engine.get("legal")
        veredito = "OK" if (legal and not faltando) else "FALHA"
        if veredito == "OK":
            bons.append(pasta.name)

        print(
            f"{deck.commander[:43]:<44}{check.get('total_cards', 0):>7}  "
            f"{('sim' if legal else 'NAO'):<6}"
            f"{('sim' if engine_legal else ('nao' if engine_legal is False else '?')): <8}"
            f"{(str(len(faltando)) if faltando else '-'):<16}"
            f"{','.join(problemas[:3])}"
        )
        if faltando:
            print(f"{'':<44}fora da engine: {', '.join(faltando[:6])}")
        linhas.append(
            {
                "deck": pasta.name,
                "commander": deck.commander,
                "cartas": check.get("total_cards"),
                "legal": legal,
                "problemas": problemas,
                "fora_da_engine": faltando,
                "engine_legal": engine_legal,
                "engine_problemas": [
                    (p.get("code") or "") + ": " + (p.get("message") or "").split("\n")[0]
                    for p in (engine.get("problems") or [])
                ],
                "usavel": veredito == "OK",
            }
        )

    print()
    print(f"{len(bons)}/{len(pastas)} decks prontos para jogar")
    if args.json:
        Path(args.json).write_text(
            json.dumps(linhas, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"JSON: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
