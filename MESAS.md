# Mesas de agentes LLM — decks e combinações

Toda mesa é um conjunto de **4 decks**, um deck por cadeira. Cada cadeira é
jogada por um agente LLM (o modelo vem do `opencode.json`); nenhuma delas
cai na IA da engine.

## O fluxo: jogar um deck novo

```
1. Criar C:\mtg32decks\Meu Deck - XYZ Commander 10\
        Meu Deck - XYZ Commander 10.txt   <- lista (100 linhas, comandante na 1ª)
        Meu Deck - XYZ Commander 10.md    <- guia (como pilotar)
2. python scripts\atualiza_mesas.py       <- indexa + mescla + valida
3. .\mesa.cmd combinar MeuDeck Obosh Mizzix Sengir 1
```

Sem tocar em código. O passo 2 é o **comando único**:

- lê a lista e o guia de cada pasta (`*.txt` da lista, `*.md` do guia);
- extrai o **plano** do deck (seção `## Identidade e plano`) e os
  primeiros itens do `## Como pilotar`;
- **infere o arquétipo** do deck a partir do guia;
- **mescla** no `mesas.json` — nunca apaga deck nem mesa, e nunca
  sobrescreve um arquétipo marcado como `arquetipo_manual: true`;
- **valida** cada deck contra a engine (legalidade + cartas ausentes).

O `mesas.json` é a fonte da verdade: os 33 decks (nome → pasta, arquétipo,
plano) e as 11 mesas nomeadas.

## O arquétipo sai do guia

O guia é a fonte da verdade do deck — ele diz o plano e como pilotar. O
arquétipo (`aggro` / `tempo` / `midrange` / `control`) é inferido dele por
duas camadas (`scripts/inferir_arquetipo.py`):

1. **expressões do cabeçalho** — a primeira frase do `Identidade e plano`
   é onde o guia nomeia o estilo do próprio deck:
   `"Agressao com menace e custo reduzido"` → aggro, `"Dreno e carnificina"`
   → control, `"Instantes e sorceries"` → tempo, `"Motores de valor"`
   → midrange;
2. **pontuação por termos** no plano + "como pilotar" (sinal fraco, usado
   quando o cabeçalho não é conclusivo).

Medido nos 33 guias do `mtg32decks`: **32/32 de acerto** contra os rótulos
lidos à mão nos guias (o 33º, o Vren, não tem guia — sem guia o rótulo
atual é preservado).

```powershell
python scripts\inferir_arquetipo.py     # mede o acerto
```

## O plano entra no prompt

O agente não recebe só o rótulo: recebe o **plano do deck** no prompt de
sistema (limitado a 400 caracteres, para o modelo local não raciocinar
demais e estourar o `max_tokens`).

```
SISTEMA (instruções)
+ diretriz do arquétipo ("Estilo AGGRO: baixe rápido e ataque com tudo...")
+ PLANO DESTE DECK (do guia de como pilotar, siga):
  "Agressao com menace e custo reduzido: magias baratas que o Obosh reduz
   e um tabuleiro de criaturas baratas que ele castiga."
```

Assim o deck é jogado **como o guia manda**, em vez de o LLM interpretar
"aggro" de um jeito genérico.

## Comandos

```powershell
cd C:\Users\Italo\projects\card-forge-mcp

.\mesa.cmd listar                      # mesas e decks disponíveis
.\mesa.cmd start                       # mesa 'quatro', 2 partidas
.\mesa.cmd start cemiterio 1           # outra mesa nomeada
.\mesa.cmd combinar Obosh Disa Vren Teneb 1   # mesa ad-hoc
.\mesa.cmd sweep 5 1                   # 5 variações de decks, uma após a outra
.\mesa.cmd status                      # estado + placar
.\mesa.cmd tabuleiro                   # tabuleiro ao vivo
.\mesa.cmd stop                        # para a mesa
```

## As 11 mesas

| Mesa | Conteúdo |
|---|---|
| `quatro` | um de cada arquétipo: Obosh, Mizzix, Tocasia, Sengir |
| `vren` | controle mono-preto contra três arquétipos distintos |
| `original` | a primeira mesa: mono green / sultai / esper / azorius |
| `cemiterio` | Teneb, Disa, Sin, Anafenza — inclui o conflito Anafenza × reanimação |
| `magias` | Narset, Mizzix, Kykar, PowerPack — os 4 que vivem de instantâneas |
| `terreno` | Omnath, Tazri, Raggadragga, Samut — terreno como motor |
| `artefato` | Breya, Clara, Jan, Mishra — artefatos e tokens de artefato |
| `tokens` | Cadira, Moon, Alela, Renata — matilha de tokens |
| `dreno` | Dina, Firja, Sengir, Oona — vida e dreno |
| `agressao` | Obosh, Sarkhan, Ertha, Renata — quatro decks de agressão |
| `contra` | Kykar, Mishra, Narset, Yidris — controle de quatro cores |

## Validação

`scripts/valida_decks.py` confere legalidade, cartas ausentes na engine e
o veredito da própria engine:

```powershell
python scripts\valida_decks.py --json valida_decks.json
```

Resultado em 06/12/2026: **33/33 decks jogáveis**. Único aviso: o
`deck_check` reprova o **Sarkhan** ("illegal commander") porque ele é um
*planeswalker* — mas a engine aceita o deck na prática (`session.create`
funciona e a partida joga), então ele entra no pool.

## Ressalvas

- A IA do Forge é heurística: boa com aggro/midrange, **fraca com control**
  e ruim com combo (`docs/AI.md` da engine). Win rate contra ela não é
  previsão de resultado contra um humano.
- Rodar duas mesas ao mesmo tempo funciona, mas ambas disputam o mesmo
  Ollama local: cada decisão fica mais lenta.
