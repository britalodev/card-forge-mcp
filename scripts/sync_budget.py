"""Reescreve as linhas de orcamento do .md a partir dos totais do arquivo de precos.

Substitui a LINHA INTEIRA (prefixo), em vez de casar o conteudo — assim tambem
repara linhas que ficaram corrompidas por uma substituicao anterior.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(r"C:\mtg32decks")


def main() -> int:
    alterados = 0
    for folder in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        pf = folder / "Precos por carta.txt"
        md = next((p for p in folder.glob("*.md")), None)
        if not pf.is_file() or md is None:
            continue
        txt = pf.read_text(encoding="utf-8")
        m99 = re.search(r"TOTAL das 99 cartas nao-comandante \(nao-basicas\): R\$ ([\d.,]+)", txt)
        mcmd = re.search(r"^Comandante \((.+?)\): R\$ ([\d.,]+)", txt, re.M)
        if not (m99 and mcmd):
            print(f"  AVISO: nao li totais de {folder.name}")
            continue
        v99, vcmd = m99.group(1), mcmd.group(2)

        linhas = md.read_text(encoding="utf-8").splitlines()
        novo = []
        mudou = False
        for linha in linhas:
            if linha.startswith("**Orcamento:**"):
                novo.append(
                    f"**Orcamento:** R$ {v99} de R$ 10,00 (as 99 cartas) "
                    f"+ R$ {vcmd} de R$ 5,00 (comandante)  "
                )
                mudou = linha != novo[-1]
            elif linha.startswith("- [x] Orcamento R$") or linha.startswith("Orcamento R$"):
                novo.append(
                    f"- [x] Orcamento R$ {v99}/R$ 10,00 + comandante R$ {vcmd}/R$ 5,00"
                )
                mudou = linha != novo[-1]
            else:
                novo.append(linha)
        if mudou:
            md.write_text("\n".join(novo) + "\n", encoding="utf-8")
            alterados += 1
            print(f"orçamento reescrito: {folder.name[:44]} (R$ {v99} + R$ {vcmd})")
    print(f"\n{alterados} guias ajustados")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
