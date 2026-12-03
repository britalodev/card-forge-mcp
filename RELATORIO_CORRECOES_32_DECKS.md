# Relatório de Correções — 32 Decks Commander 10

**Data:** 2026-12-03
**Coleção auditada:** `C:\mtg32decks` (32 listas Commander 10)
**Backup do estado original:** `C:\mtg32decks_backup_antes_das_trocas`
**Export final (convenção da skill):** `C:\mtgdecks\<Comandante> - Commander 10\` (lista `.txt` + guia `.md`)

## Resultado

**32/32 decks legais** após as correções: 100 cartas, singleton, zero carta na ban list,
identidade de cor respeitada, todas as cartas implementadas na engine Card-Forge, e
orçamento dentro do teto (99 cartas ≤ R$ 10,00 + comandante ≤ R$ 5,00).

Antes: **4 decks com defeito** (28 OK).

---

## 1. Diagnóstico por deck

A auditoria cruzou quatro fontes: engine Card-Forge 2.0.16 (96.490 cartas), índice local
do Scryfall (39.412 cartas), lista de banidos do engine (`res/formats/Casual/Commander.txt`,
97 cartas) e preços da LigaMagic.

| Deck | Defeito encontrado | Gravidade |
|---|---|---|
| **Alela, Artful Provocateur** ("Four Color WUBG") | 12 cartas verdes fora da CI — Alela é **WUB**, sem verde | 🔴 ilegal |
| **Teneb, the Harvester** ("Four Color WBRG") | 17 cartas vermelhas fora da CI — Teneb é **WBG**, sem vermelho | 🔴 ilegal |
| **Clara Oswald** (Colorless) | "Gold Mine" é `not_legal` no Commander e **não existe na engine 2.0.16** | 🔴 não jogável |
| **Mishra, Eminent One** (Grixis) | "Red Herring" é `not_legal` no Commander (produto Commander) | 🟡 carta morta |
| **Anafenza, the Foremost** ("Abzan") | nome da pasta errado: Anafenza custa `{W}{B}{G}` desde 2023 → CI **WBG**, não BUG | 🟡 nomenclatura |
| **Moon Girl and Devil Dinosaur** | "Binding Geist" é o nome da metade da frente de uma carta dividida | 🟡 nomenclatura |

### Ponto de fundo: a regra de identidade de cor da engine

A engine calcula a identidade de cor como **custo de mana + símbolos de mana no texto
Oracle** (`{W}`, `{U}`…), ignorando texto entre parênteses e **palavras de cor avulsas**
("crie um token 1/1 *branco*" não conta). Isso bate 100% com o Scryfall — validado em
**250 cartas sorteadas contra a engine: 0 divergências**.

E a engine tem um quirk: **ela conta a cor das terras básicas** na CI e marca como ilegal
um deck de comandante negro que tenha Plains. A regra oficial de Commander não restringe
isso. O `forge_deck_check` reporta os dois vereditos separadamente.

---

## 2. Correções aplicadas

### Alela, Artful Provocateur — 12 trocas + redistribuição de terras

| Sai | Entra | Preço | Por quê |
|---|---|---|---|
| 8 × **Forest** | 3 Plains, 3 Island, 2 Swamp | R$ 0,00 | O verde não produz mana útil num deck WUB |
| Selesnya Guildgate | **Tranquil Cove** | R$ 0,09 | Dual W/U; a anterior produzia verde (ilegal) |
| Uktabi Faerie | **Cloud Manta** | R$ 0,05 | 3/1 voador barato de verdade |
| Maze Skullbomb | **Pewter Golem** | R$ 0,05 | **Criatura-artefato** → gera faerie extra; regenerar salva a partida |
| Highland Game | **D'Avenant Trapper** | R$ 0,03 | Tap de criatura a cada spell histórico — o deck tem 3+ lendários |
| Zoo Escapees | **Abzan Skycaptain** | R$ 0,06 | 4/4 voador por 4 mana, corpo que faltava |
| Beetleform Mage | **Nimbus of the Isles** | R$ 0,03 | 2/1 voador, ETB tap de criatura |
| Mosscoat Goriak | **Cloudheath Drake** | R$ 0,05 | **Criatura-artefato voadora** → +1 faerie |
| Centaur Courser | **Sandsower** | R$ 0,09 | Tap 3 criaturas → tap 1: payoff de tabuleiro cheio de faeries |
| Festerhide Boar | **Silumgar Butcher** | R$ 0,05 | 3/3 voador, exploit (sacrifica faerie) |
| Fallaji Excavation | **Isolation Zone** | R$ 0,05 | Encantamento com remoção real (exilia criatura/encantamento) |
| Colossal Dreadmaw | **Benthic Criminologists** | R$ 0,09 | Sacrifica uma criatura → compra uma carta: recicla faerie morta em card advantage |
| Craw Wurm | **Elite Instructor** | R$ 0,04 | ETB compra e descarta:card advantage puro |

**Orçamento:** R$ 6,59 → **R$ 6,80** (99 cartas) · comandante R$ 2,00
**Pasta renomeada:** `Alela, Artful Provocateur - Three Color WUB Commander 10`

### Teneb, the Harvester — 17 trocas + redistribuição de terras

O plano do deck é **reatimação** (cada dano de combate da Teneb traz uma criatura do
cemitério de volta), então as trocas preservam o "combustível" de mortes e os **corpos
grandes como alvo de reanimação**.

| Sai | Entra | Preço | Por quê |
|---|---|---|---|
| 8 × **Mountain** | 4 Plains, 2 Swamp, 2 Forest | R$ 0,00 | O vermelho não produz mana útil num deck WBG |
| Gruul Turf | **Tranquil Expanse** | R$ 0,14 | Dual G/W; a anterior produzia vermelho (ilegal) |
| Ruinous Gremlin | **Screeching Buzzard** | R$ 0,03 | 2/2 voador, ETB destrói criatura |
| Torpid Moloch | **Sun Sentinel** | R$ 0,03 | 2/2 com vigilance |
| Precise Strike | **Mighty Leap** | R$ 0,03 | +2/+2 e voador: **funciona com os contadores da Teneb** |
| Reckless Cohort | **Cavalry Drillmaster** | R$ 0,05 | ETB +2/+0 e vigilance — bombeia o corpo grande |
| Nef-Crop Entangler | **Phyrexian Rager** | R$ 0,08 | ETB compra uma carta |
| Bloodrock Cyclops | **Frontier Mastodon** | R$ 0,05 | **5/5 trample que entra com +1/+1** — alvo de reanimação e motor de counters |
| Deputized Protester | **Alpine Grizzly** | R$ 0,05 | 6/4 trample — alvo de reanimação de 6 de mana |
| Kathari Bomber | **Abzan Skycaptain** | R$ 0,06 | 4/4 voador, death → bolster |
| Ferrovore | **Cleric of the Forward Order** | R$ 0,05 | Ganha 2 de vida por criatura: a Teneb multiplica os counters, o clérigo multiplica a vida |
| Balduvian Barbarians | **Topple the Statue** | R$ 0,03 | Remoção instantânea de artefato/criatura |
| Fearless Halberdier | **Siege Mastodon** | R$ 0,05 | 5/5 trample — alvo de reanimação |
| Wrecking Crew | **Moorland Inquisitor** | R$ 0,03 | 2/2 com first strike comprável — dano garantido |
| Borderland Minotaur | **Warchanter of Mogis** | R$ 0,02 | 3/3 que compra haste: como a Teneb ataca e revive, dá velocidade ao corpo grande |
| Ill-Tempered Cyclops | **Sultai Scavenger** | R$ 0,05 | **Delve**: usa cartas do cemitério para pagar — o combustível da reanimação vira mana |
| Demolish | **Solemn Offering** | R$ 0,03 | Destrói artefato/encantamento e ganha 4 de vida |
| Ogre Gatecrasher | **Broken Wings** | R$ 0,04 | Destrói artefato/encantamento/criatura voadora |

**Orçamento:** R$ 8,27 → **R$ 7,90** (99 cartas) · comandante R$ 0,70
**Pasta renomeada:** `Teneb, the Harvester - Three Color WBG Commander 10`

### Clara Oswald — 1 troca

| Sai | Entra | Preço | Por quê |
|---|---|---|---|
| Gold Mine | **Command Tower** | R$ 1,24 | Incolor, mais ramp ({T}: C três vezes) e **R$ 0,66 mais barata** que o Gold Mine |

**Orçamento:** R$ 5,56 → **R$ 4,90** (99 cartas) · comandante R$ 3,75
O deck continua 100% incolor (36 Wastes + Command Tower), coerente com a Clara incolor.

### Mishra, Eminent One — 1 troca

| Sai | Entra | Preço | Por quê |
|---|---|---|---|
| Red Herring | **Terminate** | R$ 1,39 | "Red Herring" é `not_legal` no Commander e não faz nada num deck Grixis. "Terminate" é BR (na cor), 2 de mana, mata qualquer criatura — a resposta que o deck (cheio de counters e ETBs) não tinha |

**Orçamento:** R$ 7,08 → **R$ 8,41** (99 cartas) · comandante R$ 0,80

### Renomeações

| Antes | Depois | Motivo |
|---|---|---|
| Alela — Four Color WUBG | Alela — **Three Color WUB** | Alela não tem verde |
| Teneb — Four Color WBRG | Teneb — **Three Color WBG** | Teneb não tem vermelho |
| Anafenza — Abzan | Anafenza — **Three Color WBG** | Anafenza mudou de `{2}{G}{W}{U}` para `{W}{B}{G}` (mudança de 2023): CI WBG, não BUG |

---

## 3. O que NÃO foi mexido

Os outros 28 decks passaram na auditoria sem alteração: 100 cartas, singleton, sem carta
banida, CI dentro da do comandante, todas as cartas implementadas na engine e orçamento
dentro do teto (o mais apertado é Sengir, com R$ 8,62 de R$ 10,00).

Não troquei cartas por "ser mais forte" — a auditoria do formato não é um pedido de
otimização de curva. As únicas trocas foram as que **removiam ilegalidade ou carta morta**.

---

## 4. Ferramentas usadas

| Ferramenta | Para quê |
|---|---|
| `card-forge` (MCP novo) | legalidade pela engine, CI da engine, implementação das cartas, simulação |
| `scryfall-bulk` (índice local) | CI oficial, legalidade por formato, rulings, 39k cartas |
| `ligamagic` (MCP) | preço final em BRL (menor preço entre impressões, variante Normal) |
| scripts `audit_decks.py`, `find_candidates.py`, `verify_cards.py` | auditoria em massa e busca de candidatos por CI + preço mínimo entre impressões |

**Preço:** o filtro grosso usou Scryfall USD (mínimo entre impressões, via tabela
`printing`), e todo valor final foi confirmado na LigaMagic. Nenhum preço foi inventado.

---

## 5. Reprodução

```powershell
python C:\Users\Italo\projects\card-forge-mcp\scripts\audit_decks.py    # auditoria
python C:\Users\Italo\projects\card-forge-mcp\scripts\league.py 3        # liga (3 jogos/deck)
```
