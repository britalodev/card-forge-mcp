"""Monta a tabela comparativa dos 32 decks: identidade, plano, orcamento e resultado
na liga rodada na engine Card-Forge."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(r"C:\mtg32decks")
BASE = Path(__file__).resolve().parents[1]
LEAGUE = BASE / "liga_result.json"
RR = BASE / "round_robin_result.json"
OUT = BASE / "tabela_32_decks.md"


def read_md(folder: Path) -> dict:
    md = next((p for p in folder.glob("*.md")), None)
    if md is None:
        return {}
    text = md.read_text(encoding="utf-8")
    out: dict = {}
    m = re.search(r"\*\*Identidade de cor:\*\*\s*(\S+)", text)
    out["ci"] = m.group(1) if m else "?"
    m = re.search(r"\*\*Orcamento:\*\* R\$ ([\d.,]+) de R\$ 10,00 \(as 99 cartas\) \+ R\$ ([\d.,]+)", text)
    if m:
        out["orc99"] = float(m.group(1).replace(",", "."))
        out["orccmd"] = float(m.group(2).replace(",", "."))
    m = re.search(r"\*\*Terrenos:\*\* (\d+) \((\d+) basicos", text)
    if m:
        out["terras"] = int(m.group(1))
        out["basicas"] = int(m.group(2))
    m = re.search(r"\*\*Bracket:\*\*\s*(\d+)\s*-\s*([A-Za-z ]+)", text)
    out["bracket"] = f"{m.group(1)} - {m.group(2).strip()}" if m else ""
    # plano: primeira frase depois de "## Identidade e plano"
    m = re.search(r"## Identidade e plano\n\n(.+?)\n", text)
    out["plano"] = m.group(1).strip() if m else ""
    # ramp / interacao
    m = re.search(r"\*\*Ramp direto:\*\*(.+)", text)
    out["ramp"] = m.group(1).strip() if m else ""
    m = re.search(r"\*\*Interacao/remocao:\*\*(.+)", text)
    out["interacao"] = m.group(1).strip() if m else ""
    return out


def main() -> int:
    # o round-robin completo tem prioridade: e o unico metodo comparavel
    fonte, rotulo = LEAGUE, "liga rotativa (3 adversarios/deck, metodo NAO comparavel)"
    if RR.is_file():
        rr = json.loads(RR.read_text(encoding="utf-8"))
        if rr.get("tabela"):
            fonte, rotulo = RR, f"round-robin completo ({len(rr['tabela'])} decks)"
    liga = json.loads(fonte.read_text(encoding="utf-8")) if fonte.is_file() else {"tabela": []}
    por_nome = {r["deck"]: r for r in liga.get("tabela", [])}
    print(f"fonte dos resultados: {rotulo} ({fonte.name})\n")

    linhas = []
    for folder in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        info = read_md(folder)
        comandante = folder.name.split(" - ")[0]
        res = por_nome.get(folder.name, {})
        linhas.append(
            {
                "pasta": folder.name,
                "comandante": comandante,
                "ci": info.get("ci", "?"),
                "orc99": info.get("orc99"),
                "orccmd": info.get("orccmd"),
                "terras": info.get("terras"),
                "bracket": info.get("bracket", ""),
                "plano": info.get("plano", ""),
                "ramp": info.get("ramp", ""),
                "interacao": info.get("interacao", ""),
                "vitorias": res.get("vitorias"),
                "derrotas": res.get("derrotas"),
                "empates": res.get("empates"),
                "jogos": res.get("jogos"),
                "win_rate": res.get("win_rate"),
                "turnos_medios": res.get("turnos_medios"),
            }
        )

    # ordena por win rate (quando houver) e depois por nome
    linhas.sort(key=lambda r: (-(r["win_rate"] if r["win_rate"] is not None else -1), r["pasta"]))

    md = []
    md.append("| # | Deck | CI | Terrenos | Orçamento 99 | Cmd | Bracket | V-D-E | J | Win % | Turnos |")
    md.append("|---|------|----|----------|--------------|-----|---------|-----|---|-------|--------|")
    for i, r in enumerate(linhas, 1):
        vde = (
            f"{r['vitorias']}-{r['derrotas']}-{r['empates']}" if r["vitorias"] is not None else "—"
        )
        md.append(
            f"| {i} | {r['comandante']} | {r['ci']} | {r['terras'] or '—'} | "
            f"R$ {r['orc99']:.2f} | R$ {r['orccmd']:.2f} | {r['bracket'] or '—'} | {vde} | "
            f"{r['jogos'] or '—'} | {str(r['win_rate']) + '%' if r['win_rate'] is not None else '—'} | "
            f"{r['turnos_medios'] or '—'} |"
        )

    OUT.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\n-> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
