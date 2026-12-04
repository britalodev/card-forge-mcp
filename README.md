# card-forge-mcp

Servidor **MCP** para a engine de regras **Card-Forge** (o [Forge](https://github.com/Card-Forge/forge),
rules engine open-source de Magic: The Gathering).

Diferente de um catálogo de cartas, aqui a engine **executa as regras**: roda partidas
de verdade (IA x IA), monta o tabuleiro, resolve a stack e aplica identidade de cor.

Roda no seu homelab (k3s + Traefik) e é acessado por qualquer cliente MCP via
**Streamable HTTP** com token Bearer.

> ## 📦 Instalação
>
> **Guia completo: [`docs/INSTALL.md`](docs/INSTALL.md)** — 4 caminhos
> (Docker Compose, Python local, Kubernetes, systemd), configuração de todos os
> clientes MCP e troubleshooting.
>
> ```bash
> git clone https://github.com/britalodev/card-forge-mcp.git
> cd card-forge-mcp
> cp .env.example .env
> export MCP_TOKEN="$(openssl rand -hex 32)"
> sed -i "s|^MCP_TOKEN=.*|MCP_TOKEN=$MCP_TOKEN|" .env
>
> docker compose -f docker/docker-compose.yml up -d
> curl http://localhost:8000/healthz
> ```

## O que ele faz

| Tool | Função |
|---|---|
| `forge_engine_status` | estado da instalação: versão, catálogo, formatos, perfis de IA, bridge |
| `forge_card_lookup` | ficha da carta no catálogo da engine (implementada? tipos, mana, oracle) |
| `forge_card_script` | o **script real** da carta — como a engine implementa o comportamento |
| `forge_deck_check` | legalidade: tamanho, singleton, banidos, identidade de cor |
| `forge_deck_from_list` | lista de texto → `.dck` que a engine lê |
| `forge_simulate_match` | N partidas IA x IA entre dois decks → win rate |
| `forge_simulate_tournament` | mesa com N decks (round-robin, N jogos por par) |
| `forge_game_create` | **partida interativa**: uma cadeira é jogada por você, as outras pela IA |
| `forge_game_state` | estado da mesa + a **pergunta pendente** (o que a engine espera de você) |
| `forge_game_answer` | responde a pergunta (qual carta conjurar, quem atacar, como dividir dano…) |
| `forge_game_advance` | espera a próxima pergunta (ou o fim da partida) |
| `forge_game_close` | encerra a partida |

> **Cuidado ao reportar win rate:** a IA do Forge é heurística — boa com
> Aggro e midrange, fraca com control, ruim com combo (é o que diz o `docs/AI.md`
> da própria engine). Win rate contra a IA **não** é previsão de resultado
> contra humano.

---

## Arquitetura

```
┌─ card-forge-mcp   MIT    Python 3.12+ / FastMCP / stdio ou HTTP
│                          │ executa processos externos
├─ forge-bridge     GPL    Java 17+ / Maven  │→ linka o Forge, logo é GPL
│                          │ carrega
├─ Card-Forge/forge GPL    upstream, intocável
```

O wrapper MIT nunca embute bytecode GPL: ele **executa** o jar e fala com ele por
JSON-RPC em localhost. O bridge é distribuído como artefato GPL separado.

### Camadas de acesso

| Camada | Como | Latência | Cobre |
|---|---|---|---|
| 0 | leitura direta de `res/` (Python) | ~ms | script de carta, formatos, legalidade estrutural |
| 1 | CLI `java -jar forge.jar sim` | ~25 s de boot + ~9 s/jogo | simulação de partidas |
| 2 | bridge Java (JVM quente) | ~0 s de boot + ~9 s/jogo | simulação, conformidade autoritativa, lookup |

O MCP prefere a Camada 2 e cai para a Camada 1 se o bridge não estiver disponível.

### Detalhe que costuma morder

`ForgeConstants.RES_DIR` sai de `GuiDesktop.getAssetsDir()`, que em build de release
devolve string vazia — ou seja, `res/` (os 34 mil scripts de carta) é procurado
**relativo ao diretório de trabalho do processo**. Por isso:

* a CLI `sim` precisa ser disparada com `cwd = <dir de instalação do Forge>`;
* o bridge precisa ser iniciado com o mesmo `cwd`.

### O Java no container

A engine foi compilada com **JDK 17** e roda em **headless** (o modo `sim` não
precisa de tela). No cluster, onde não há registry de imagens, o JRE é instalado
no container principal a partir de um cache de `.deb` no PVC — veja o
[INSTALL.md](docs/INSTALL.md#o-java-no-container) para o porquê de não "copiar o
/usr/lib/jvm" entre containers.

---

## Arquitetura no homelab

```
IA (Claude Desktop, Cursor, opencode, n8n, agente próprio)
   │  MCP Streamable HTTP + Bearer token
   ▼
┌───────────── k3s · namespace "cardforge" ──────────────┐
│  Deployment card-forge-mcp   (1 réplica)                │
│      FastMCP · JVM quente (bridge) · modo sim          │
│         │                                               │
│  initContainers: install · jre-cache · engine           │
│         │ 287 MB da engine + .deb do JDK, no PVC       │
└───────────────────────┬─────────────────────────────────┘
                        ▼
              Card-Forge/forge (GitHub releases)
```

---

## Instalação local (stdio)

### 1. A engine (automática)

Na primeira chamada o MCP baixa o release oficial (`forge-installer-<versão>.tar.bz2`,
~287 MB) e extrai em `~/.local/share/card-forge/<versão>/`:

```
~/.local/share/card-forge/
├── 2.0.16/
│   ├── forge-gui-desktop-2.0.16-jar-with-dependencies.jar
│   └── res/            # 34.482 scripts de carta, formats, lists, ai/*.ai
└── state.json
```

As imagens (`assets`) não vêm no payload e não são necessárias para rodar headless.

Variáveis de ambiente:

| Var | Padrão | Para quê |
|---|---|---|
| `CARDFORGE_HOME` | `~/.local/share/card-forge` | raiz da instalação |
| `CARDFORGE_VERSION` | `2.0.16` | versão do Card-Forge |
| `CARDFORGE_JAVA` | `java` | executável Java |
| `CARDFORGE_JAVA_OPTS` | `-Xmx2g` | flags do JVM |
| `CARDFORGE_JAVA_HEADLESS` | `1` | roda sem display |
| `CARDFORGE_AUTOINSTALL` | `1` | baixar a engine se faltar |
| `CARDFORGE_BRIDGE_JAR` | — | caminho do `forge-bridge.jar` |
| `CARDFORGE_BRIDGE_JAR_URL` | — | URL para baixar o bridge |
| `CARDFORGE_GAME_CLOCK_S` | `120` | segundos antes de declarar empate |
| `CARDFORGE_SIM_TIMEOUT_S` | `3600` | timeout do processo de simulação |

### 2. O MCP

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Registro no `~/.config/opencode/opencode.json`:

```json
"card-forge": {
  "type": "local",
  "command": ["python", "-m", "card_forge_mcp.server"],
  "environment": { "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1" },
  "timeout": { "startup": 120000, "catalog": 30000, "execution": 600000 }
}
```

### 3. O bridge (opcional, mas recomendado)

O bridge vive no repo separado
[`britalodev/forge-bridge`](https://github.com/britalodev/forge-bridge) (GPL-3.0):

```bash
# 1. publica o forge.jar do release como artefato Maven local
mvn -f forge-bridge/pom.xml install:install-file \
  -Dfile=<install_dir>/forge-gui-desktop-2.0.16-jar-with-dependencies.jar \
  -DpomFile=forge-bridge/forge-all.pom \
  -DgroupId=net.cardforge -DartifactId=forge-all -Dversion=2.0.16 -Dpackaging=jar

# 2. compila a ponte
mvn -f forge-bridge/pom.xml package
```

O bridge é encontrado automaticamente em `~/projects/forge-bridge/target/forge-bridge.jar`
ou em `$CARDFORGE_HOME/bridge/forge-bridge.jar`.

---

## Uso direto (sem MCP)

```python
from card_forge_mcp.decks import resolve_deck
from card_forge_mcp.sim import run_simulation

deck = resolve_deck("C:\\mtg32decks\\Obosh, the Preypiercer - Rakdos Commander 10")
print(deck.commander, deck.total_count)
```

## Estrutura

```
src/card_forge_mcp/
├─ server.py     FastMCP: tools, auth, transporte
├─ bridge.py     cliente do bridge Java (JSON-RPC em localhost)
├─ sim.py        Camada 1: `java -jar forge.jar sim` + parser da saída
├─ installer.py  download e extração do release da engine
├─ cards.py      índice de cartas e formatos (leitura direta de res/)
├─ decks.py      leitura/escrita de .dck e checagem de legalidade
└─ config.py     settings (env)
```

## Licença

O wrapper MCP é **MIT**. O Card-Forge e o `forge-bridge` são **GPL-3.0** — artefatos
separados, nunca embutidos no wrapper.
