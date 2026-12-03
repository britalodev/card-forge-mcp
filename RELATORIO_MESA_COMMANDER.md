# Relatório — Mesa Commander com 4 decks do `mtg32decks`

**Engine:** Card-Forge/forge 2.0.16 (98.490 cartas carregadas)
**Formato:** Commander (variante `GameType.Commander`)
**Metodologia:** round-robin completo, 5 partidas por confronto, IA `Default` nos dois lados,
semente `20261203` — **60 partidas**, 193,95 s de simulação (bridge com JVM quente).
**Data:** 2026-12-03

> **Ressalva obrigatória:** win rate medido pela IA heurística da engine. O próprio
> `docs/AI.md` do Forge diz que a IA é boa com Aggro e midrange, fraca com control e
> ruim com combo. Estes números são **simulação da engine**, não previsão de resultado
> contra humano. Nenhum empate.

## Classificação

| # | Deck | Comandante | V | D | E | J | Win % | Turnos médios |
|---|------|-------------|---|---|---|---|-------|----------------|
| 1 | Rakdos | **Obosh, the Preypiercer** | 10 | 5 | 0 | 15 | **66,7%** | 23,7 |
| 2 | Abzan | **Anafenza, the Foremost** | 7 | 8 | 0 | 15 | **46,7%** | 25,0 |
| 3 | UBRG | **Yidris, Maelstrom Wielder** | 7 | 8 | 0 | 15 | **46,7%** | 22,9 |
| 4 | Jeskai | **Narset, Jeskai Waymaster** | 6 | 9 | 0 | 15 | **40,0%** | 22,5 |

## Confrontos diretos

| Deck A | | Deck B | |
|---|---|---|---|
| Obosh (Rakdos) | **3 × 2** | Anafenza (Abzan) | |
| Obosh (Rakdos) | **3 × 2** | Narset (Jeskai) | |
| Obosh (Rakdos) | **4 × 1** | Yidris (UBRG) | |
| Anafenza (Abzan) | **4 × 1** | Narset (Jeskai) | |
| Anafenza (Abzan) | **1 × 4** | Yidris (UBRG) | |
| Narset (Jeskai) | **3 × 2** | Yidris (UBRG) | |

## Leitura dos resultados

1. **Liderança isolada do Obosh (66,7%).** Rakdos agressivo com sacrifice/impacts é
   exatamente o perfil que a IA do Forge executa melhor (aggro/midrange). O deck de
   Obosh ganha de todos, e sua vantagem é maior contra os dois decks mais lentos
   (Yidris 4×1, Anafenza e Narset 3×2). É o resultado **mais enviesado pela IA** da
   mesa: um aggro puro é o match ideal contra uma IA que não bloqueia direito.
2. **Anafenza x Yidris: 1 × 4.** Único resultado com margem 4. Yidris (UBRG, cinco
   cores, mais cartas de valor) derruba o Abzan de controle com folga. Sugere que o
   motor de efeitos do Anafenza (uma carta por vez, lentidão) é explorado pela engine
   contra um deck de variância maior.
3. **Yidris e Anafenza empatados em win % (46,7%)** apesar de confrontos opostos:
   Yidris 4×1 contra Anafenza, Anafenza 4×1 contra Narset.
4. **Narset em último (40,0%)** e com a maior taxa de derrota (9 de 15). Jeskai de
   controle/ritmo depende de antecipação e bloqueio, que é justamente onde a IA do
   Forge é fraca. **Esse resultado é o menos informativo da mesa** — pode refletir
   mais a IA do que o deck.
5. **Duração.** Média de 22,5 a 25,0 turnos por jogo — partidas longas de Commander,
   consistentes com o formato (40 de vida, tabuleiro de 5 cartas, sem agressão
   inicial suficiente para fechar rápido).

## Conclusões práticas

- **A engine é utilizável como filtro objetivo**, mas para **aggro/midrange ela
  confirma o que já se sabe** e para **control/combo ela penaliza decks que jogam
  bem contra humano**. Narset é o exemplo: 40% na engine não significa 40% contra
  um humano.
- **Recomendação de uso:** rodar a mesa como *smoke test* — pega engine que trava
  em loop infinito (o `-c 120` marca empate), deck que a engine não carrega, carta
  não implementada — e usar o win rate como **sinal fraco**, nunca como veredito.
- **Para medir força de deck de verdade** seria preciso um baralho de referência
  ("goldfish") ou o modo `mc` (Flat Monte Carlo) com a IA no perfil máximo.

## Legalidade dos 4 decks (conferência por regra + veredito da engine)

| Deck | Cartas | Regra oficial | Veredito da engine |
|------|--------|---------------|--------------------|
| Obosh, the Preypiercer | 100 | ✅ legal | ✅ legal |
| Anafenza, the Foremost | 100 | ✅ legal | ✅ legal |
| Narset, Jeskai Waymaster | 100 | ✅ legal | ✅ legal |
| Yidris, Maelstrom Wielder | 100 | ✅ legal | ✅ legal |

Os quatro estão legais: 100 cartas, singleton, nada na ban list de Commander
(97 cartas) e identidade de cor respeitada.

## Achados colaterais na coleção inteira (32 decks)

A varredura dos 32 decks de `C:\mtg32decks` encontrou **três problemas reais**:

1. **Alela, Artful Provocateur — "Four Color WUBG"**: **13 cartas verdes** fora da
   identidade de cor do comandante (Alela é WUB, sem verde). Confirmado pela engine e
   pelo Scryfall: `Alela` tem CI `WUB`. A pasta promete "Four Color WUBG", mas o
   comandante não tem verde — a lista deveria ser WUB.
   - Ofensores: Beetleform Mage, Centaur Courser, Colossal Dreadmaw, Craw Wurm,
     Fallaji Excavation, Festerhide Boar, Highland Game, Maze Skullbomb, Mosscoat
     Goriak, Selesnya Guildgate, Uktabi Faerie, Zoo Escapees, Forest.
2. **Teneb, the Harvester — "Four Color WBRG"**: **18 cartas vermelhas** fora da
   identidade de cor. Teneb tem custo `{3}{W}{B}{G}` → CI `WBG`, **sem vermelho**.
   A pasta está errada quanto ao comandante.
3. **Clara Oswald — "Colorless Commander 10"**: a carta **"Gold Mine" não existe no
   build 2.0.16** da engine (é mais nova que o release). A engine reporta
   "contains the nonexisting card Gold Mine". Fora isso o deck é legal e
   incolorido — atenção: a engine permite **um** tipo de terra básica em comandante
   incolorido, e o deck usa 36 Wastes (incolor).

## Detalhe técnico descoberto sobre a engine

- **Identidade de cor da engine** = cor do custo de mana + **símbolos de mana**
  (`{W}`, `{U}`…) no texto Oracle, ignorando texto entre parênteses (lembrete).
  Palavras de cor avulsas ("crie um token 1/1 branco") **não** contam.
  A implementação em Python do `card-forge-mcp` foi validada em **250 cartas
  sorteadas contra a engine: 0 divergências**, e confere com o Scryfall.
- **Cartas divididas** (`Twining Twins // Swift Spiral`) somam a CI das duas faces.
- **Quirk da engine:** ela conta a cor das terras básicas na identidade de cor e
  marca como ilegal um deck de comandante negro que tenha Plains. A regra oficial
  de Commander não restringe isso. O `forge_deck_check` reporta os dois vereditos
  separadamente (`legal` pela regra oficial e `engine_conformance` cru).
- **`-f` da CLI** escolhe a *variante* de jogo, não a lista de banidos do formato
  sancionado — por isso o MCP checa banidos lendo `res/formats/`.

## Reprodução

```bash
python scripts/table_report.py --games 5 --out table_result.json
```
