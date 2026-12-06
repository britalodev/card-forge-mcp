# Mesas de agentes LLM — decks e combinações

Toda mesa é um conjunto de **4 decks**, um deck por cadeira. Cada cadeira é
jogada por um agente LLM (o modelo vem do `opencode.json`); nenhuma delas
cai na IA da engine.

## Duas fontes de configuração

| Onde | O que é |
|---|---|
| `mesas.json` | **fonte da verdade**: os 33 decks (nome → pasta + arquétipo) e as 11 mesas nomeadas |
| `scripts/gera_mesas.py` | regenera o `mesas.json` a partir de `C:\mtg32decks` |

O `scripts/agents_table.py` lê o `mesas.json` na importação (com um
fallback embutido caso o arquivo não exista). Para criar uma mesa nova,
**não precisa mexer em código** — edite o `mesas.json` ou rode o gerador.

## O arquétipo manda no prompt

O arquétipo (`aggro` / `tempo` / `midrange` / `control`) entra no prompt de
sistema do agente, então cada deck joga do jeito que o deck pede:

| Arquétipo | Diretriz |
|---|---|
| `aggro` | baixar rápido, atacar com tudo, remoção só do que bloqueia o ataque |
| `tempo` | remover o que atrapalha, contadores/dano, jogar na initiative |
| `midrange` | rampa e tokens, atacar quando favorável, proteger o Commander |
| `control` | tirar recursos, remocar para respirar, drenar a vida do oponente |

A classificação veio da análise dos 33 decks (`ANALISE_ESTRATEGICA_32_DECKS.md`),
pelos "motores" de cada lista.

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
| `cemiterio` | os 4 de cemitério-como-recurso (Anafenza exila o cemitério do rival) |
| `magias` | os 4 que vivem de instantâneas e sorceries |
| `terreno` | os 4 que fazem terreno do motor |
| `artefato` | os 4 que produzem artefatos e tokens de artefato |
| `tokens` | os 4 de matilha de tokens |
| `dreno` | os 4 que querem a mesa longe deles (vida e dreno) |
| `agressao` | quatro decks de agressão (espelho de pressão) |
| `contra` | quatro decks de controle de quatro cores |

## Validação

Antes de usar um deck novo, `scripts/valida_decks.py` confere legalidade,
cartas ausentes na engine e o veredito da própria engine:

```powershell
python scripts\valida_decks.py --json valida_decks.json
```

Resultado em 06/12/2026: **33/33 decks prontos**. Único aviso: o
`deck_check` reprova o **Sarkhan** ("illegal commander") porque ele é um
*planeswalker* — mas a engine aceita o deck na prática (`session.create`
funciona), então ele joga.

## Modo sweep

`--sweep N` gera N combinações e roda uma atrás da outra:

- `--sweep-modo arquetipos` (padrão): um deck de cada arquétipo — a mesa
  mais informativa, porque cada um joga do jeito que o deck pede
- `--sweep-modo misturado`: 4 decks quaisquer
- `--seed N`: reproduz a mesma sequência

## Ressalvas

- A IA do Forge é heurística: boa com aggro/midrange, **fraca com control**
  e ruim com combo (`docs/AI.md` da engine). Win rate contra ela não é
  previsão de resultado contra um humano.
- Rodar duas mesas ao mesmo tempo funciona, mas ambas disputam o mesmo
  Ollama local: cada decisão fica mais lenta.
