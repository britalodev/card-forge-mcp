# Instalação do `card-forge-mcp`

Guia completo de instalação do servidor MCP do Card-Forge, do zero até o
cliente MCP conectado — com partidas simuladas de verdade.

## Índice

1. [Como funciona](#como-funciona)
2. [Pré-requisitos](#pré-requisitos)
3. [O token (a chave da API)](#o-token-a-chave-da-api)
4. [O bridge](#o-bridge)
5. [Escolha o seu caminho](#escolha-o-seu-caminho)
   - [Caminho A — Docker Compose (recomendado)](#caminho-a--docker-compose-recomendado)
   - [Caminho B — Python local, sem Docker](#caminho-b--python-local-sem-docker)
   - [Caminho C — Kubernetes (k3s)](#caminho-c--kubernetes-k3s)
   - [Caminho D — Servidor Linux com systemd](#caminho-d--servidor-linux-com-systemd)
6. [O Java no container](#o-java-no-container)
7. [Conectar seu cliente MCP](#conectar-seu-cliente-mcp)
8. [Configuração](#configuração)
9. [Troubleshooting](#troubleshooting)
10. [Testes](#testes)
11. [Operação](#operação)

---

## Como funciona

O Card-Forge é a engine de regras do Forge. Ela não é um catálogo: ela
**simula partidas de verdade** (IA x IA), resolve o stack, aplica identidade de
cor e consulta os 34.482 scripts de carta.

O MCP expõe essa engine em 7 tools. Por baixo há três camadas de acesso:

| Camada | Como | Latência | Cobre |
|---|---|---|---|
| 0 | leitura direta de `res/` (Python) | ~ms | script de carta, formatos, legalidade estrutural |
| 1 | CLI `java -jar forge.jar sim` | ~25 s de boot + ~9 s/jogo | simulação de partidas |
| 2 | bridge Java (JVM quente) | ~0 s de boot + ~9 s/jogo | simulação, conformidade autoritativa, lookup |

O MCP prefere a Camada 2 e cai para a Camada 1 se o bridge não estiver
disponível.

### O detalhe que costuma morder

`ForgeConstants.RES_DIR` sai de `GuiDesktop.getAssetsDir()`, que em build de
release devolve string vazia — ou seja, `res/` (os scripts de carta) é
procurado **relativo ao diretório de trabalho do processo**. Por isso:

* a CLI `sim` é disparada com `cwd = <dir de instalação do Forge>`;
* o bridge é iniciado com o mesmo `cwd`.

Se esse `cwd` estiver errado, a engine sobe mas não acha as cartas — e a
simulação falha com "Could not load deck".

```
cliente MCP
   │  HTTP POST /mcp  (Bearer token)
   ▼
FastMCP ──▶ bridge Java (JSON-RPC em 127.0.0.1)
   │            │
   │            └──▶ JVM quente com a engine carregada
   │                    └──▶ res/ (34.482 scripts) + AI
   └──(fallback)──▶ java -jar forge.jar sim
```

---

## Pré-requisitos

| Caminho | O que precisa |
|---|---|
| Docker Compose | Docker + Compose v2. **8 GB de RAM** (a engine roda com `-Xmx2g`). ~1,5 GB de disco. |
| Python local | Python 3.12+ + **Java 17+**. ~1,5 GB de disco. |
| Kubernetes | um cluster k8s + kubectl. StorageClass `local-path` (padrão do k3s). |
| systemd | Python 3.12, Java 17+, um usuário de serviço. ~1,5 GB de disco. |

### De onde vem o Java

A engine (`forge-gui-desktop-2.0.16-jar-with-dependencies.jar`) foi compilada
com **JDK 17** e roda em **headless** — o modo `sim` não abre janela.

| Ambiente | Java |
|---|---|
| Windows | [Eclipse Temurin 17](https://adoptium.net/) ou superior (a engine também roda em 21 e 24) |
| Linux | `apt install openjdk-17-jdk-headless` |
| Docker | já vem na imagem (`docker/Dockerfile`) |
| k3s | instalado no container principal, a partir do cache de `.deb` no PVC |

> **O JDK e não o JRE:** o `openjdk-17-jre-headless` do Debian não traz o
> `javac`, e sem ele o `fontconfig` do AWT não resolve as fontes — o
> `java.awt.Font` estoura com `InternalError`. O `jdk-headless` traz o
> `fontconfig` e o `fonts-dejavu-core` junto.

---

## O token (a chave da API)

O endpoint HTTP exige um header `Authorization: Bearer <token>`. O token é uma
senha que **você inventa** — não existe cadastro.

```bash
# gere UMA vez e anote:
openssl rand -hex 32
# ou: python -c "import secrets;print(secrets.token_hex(32))"
```

| Caminho | Onde o token vai |
|---|---|
| Docker Compose | no `.env`: `MCP_TOKEN=...` |
| Python local | no ambiente ou no `.env` |
| Kubernetes | num Secret: `kubectl -n cardforge create secret generic card-forge-mcp --from-literal=token=SEU_TOKEN` |
| systemd | em `/etc/card-forge-mcp.env` (modo `0600`) |

Esqueceu o token? Dá para ler de volta:

```bash
kubectl -n cardforge get secret card-forge-mcp -o jsonpath='{.data.token}' | base64 -d; echo
```

Testar se o token está certo:

```bash
curl -i http://localhost:8000/mcp \
  -H "Authorization: Bearer $MCP_TOKEN" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}'
```

* **200** = token ok
* **401** = token não bate

---

## O bridge

O bridge é um processo JVM separado que carrega a engine **uma vez** e fica
quente. Sem ele, cada simulação paga ~25 s de boot de JVM.

Ele é um artefato **GPL-3.0** separado (o
[`forge-bridge`](https://github.com/britalodev/forge-bridge)), porque linka a
engine, que é GPL.

### Compilar (necessário uma vez)

```bash
git clone https://github.com/britalodev/forge-bridge.git
cd forge-bridge

# 1. publica o forge.jar do release como artefato Maven local
mvn install:install-file \
  -Dfile=<install_dir>/forge-gui-desktop-2.0.16-jar-with-dependencies.jar \
  -DpomFile=forge-all.pom \
  -DgroupId=net.cardforge -DartifactId=forge-all -Dversion=2.0.16 -Dpackaging=jar

# 2. compila a ponte
mvn package
# -> target/forge-bridge.jar
```

O MCP procura o jar em:

1. `$CARDFORGE_BRIDGE_JAR` (caminho explícito)
2. `$CARDFORGE_HOME/bridge/forge-bridge.jar`
3. `~/projects/forge-bridge/target/forge-bridge.jar`

### Baixar em vez de compilar

O jar também está publicado como release:

```bash
curl -L -o forge-bridge.jar \
  https://github.com/britalodev/forge-bridge/releases/download/v0.1.0/forge-bridge.jar
```

No cluster, é isso que o initContainer faz (`CARDFORGE_BRIDGE_JAR_URL`).

### O que acontece se o bridge não estiver lá

O MCP **não quebra**: ele cai para a Camada 1 (CLI `java -jar forge.jar sim`).
As simulações ficam ~25 s mais lentas por invocação. O `forge_engine_status`
mostra `bridge_running: false`.

---

## Escolha o seu caminho

| Caminho | Quando usar |
|---|---|
| **A — Docker Compose** | máquina local, homelab sem k8s, teste rápido |
| **B — Python local** | desenvolvimento, depurar o código |
| **C — Kubernetes** | o homelab (k3s) — é o que está rodando aqui |
| **D — systemd** | servidor Linux sem Docker e sem k8s |

---

## Caminho A — Docker Compose (recomendado)

### 1. Clone e configure

```bash
git clone https://github.com/britalodev/card-forge-mcp.git
cd card-forge-mcp
cp .env.example .env

export MCP_TOKEN="$(openssl rand -hex 32)"
echo "$MCP_TOKEN"
sed -i "s|^MCP_TOKEN=.*|MCP_TOKEN=$MCP_TOKEN|" .env

# Windows (PowerShell):
#   $env:MCP_TOKEN = python -c "import secrets;print(secrets.token_hex(32))"
#   (Get-Content .env) -replace '^MCP_TOKEN=.*', "MCP_TOKEN=$env:MCP_TOKEN" | Set-Content .env
```

### 2. Suba

```bash
docker compose -f docker/docker-compose.yml up -d
```

Na **primeira** subida o MCP baixa a engine (287 MB) e extrai: **5 a 10
minutos**. Acompanhe:

```bash
docker compose -f docker/docker-compose.yml logs -f card-forge
```

### 3. Verifique

```bash
curl http://localhost:8000/healthz
# {"status":"ok","service":"card-forge","version":"2.0.16","installed":true,...}
```

### 4. Teste de ponta a ponta

```bash
curl http://localhost:8000/mcp \
  -H "Authorization: Bearer $MCP_TOKEN" \
  -H "Accept: application/json, text/event-stream" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"forge_engine_status","arguments":{}}}'
```

### Comandos do dia a dia

```bash
docker compose -f docker/docker-compose.yml logs -f
docker compose -f docker/docker-compose.yml restart
docker compose -f docker/docker-compose.yml down         # o volume fica
docker compose -f docker/docker-compose.yml down -v      # APAGA a engine
```

---

## Caminho B — Python local, sem Docker

### Instale

```bash
git clone https://github.com/britalodev/card-forge-mcp.git
cd card-forge-mcp

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

cp .env.example .env             # e troque o MCP_TOKEN
```

### Java

```bash
# Debian/Ubuntu
sudo apt install -y openjdk-17-jdk-headless
java -version                    # deve ser 17+
```

### Baixe a engine

```bash
python -c "from card_forge_mcp.config import Settings; from card_forge_mcp.installer import ensure_installed; print(ensure_installed(Settings()).install_dir)"
```

### Rode

```bash
# stdio (cliente local)
python -m card_forge_mcp.server

# http (mesma config do cluster)
export MCP_TRANSPORT=http
export MCP_HOST=127.0.0.1
export MCP_PORT=8000
export MCP_TOKEN="$(grep '^MCP_TOKEN=' .env | cut -d= -f2)"
python -m card_forge_mcp.server
```

---

## Caminho C — Kubernetes (k3s)

Este é o caminho usado no homelab. O cluster **não tem registry de imagens**,
então o código vai num Secret (tarball base64 — ConfigMap não aceita chaves
com `/`) e as dependências são instaladas por um initContainer.

### 1. Prepare o namespace e os secrets

```bash
kubectl apply -f k8s/namespace.yaml

# 1) token: gere UMA vez e anote - o mesmo valor vai no cliente MCP
export MCP_TOKEN="$(openssl rand -hex 32)"
echo "$MCP_TOKEN"

# 2) código-fonte: o cluster não tem registry, então vai num Secret como tarball
tar -czf card-forge-mcp-src.tar.gz -C src card_forge_mcp
base64 -w0 card-forge-mcp-src.tar.gz > card-forge-mcp-src.tar.gz.b64
kubectl -n cardforge create secret generic card-forge-mcp-src \
  --from-file=src.b64=card-forge-mcp-src.tar.gz.b64 --dry-run=client -o yaml | kubectl apply -f -

# 3) o token no Secret (usa o mesmo $MCP_TOKEN de cima)
kubectl -n cardforge create secret generic card-forge-mcp \
  --from-literal=token="$MCP_TOKEN" --dry-run=client -o yaml | kubectl apply -f -
```

### 2. Aplique

```bash
kubectl apply -f k8s/mcp.yaml
```

### 3. Exponha (Ingress)

O `k8s/mcp.yaml` já traz o Ingress com o host `mcp-cardforge.britalodev.com`.
Esse host precisa existir no DNS:

| Onde | O quê |
|---|---|
| Cloudflare | registro `A`/`CNAME` `mcp-cardforge.britalodev.com` → o IP público do cluster (ou o do Traefik) |
| Cloudflare | "Proxy status": **Proxied** |

```bash
kubectl -n cardforge get ingress
```

### 4. Um script faz tudo isso

```powershell
# Windows (a partir de um clone do repo)
.\scripts\deploy.ps1                    # rotaciona o token
.\scripts\deploy.ps1 -Token "meu-token" # fixa o token
.\scripts\deploy.ps1 -SkipTokenRotation # mantém o token atual
```

```bash
# Linux/macOS — o mesmo script, com pwsh:
pwsh ./scripts/deploy.ps1
```

O script empacota o código, cria/atualiza os Secrets, aplica os manifests,
**força o rollout** (o Secret sozinho não reinicia o pod) e espera o pod ficar
pronto. **Na primeira subida ele baixa 287 MB**: conte 5-10 minutos.

### 5. O que cada initContainer faz

| initContainer | O quê | Tempo |
|---|---|---|
| `install` | venv Python + dependências + código do Secret | ~20 s |
| `jre-cache` | baixa os `.deb` do JDK 17 para o PVC | ~30 s |
| `engine` | baixa e extrai a engine (287 MB) + o `forge-bridge.jar` | ~3-5 min |

Acompanhe:

```bash
kubectl -n cardforge get pods
kubectl -n cardforge logs -f deploy/card-forge-mcp -c engine
```

### Notas do cluster

- **Volume**: a engine (~420 MB), o tarball (287 MB) e o cache de `.deb`
  (~200 MB) vivem num PVC de 4 Gi (`local-path`, `ReadWriteOnce`). O PV fica
  amarrado a um nó — se aquele nó cair, o pod fica `Pending` até o nó voltar.
- **1 réplica**: a engine é pesada (JVM com `-Xmx2g`) e o bridge Java guarda
  estado em arquivo (`bridge-state.json`).
- **Sem registry**: quando houver um, troque a imagem por
  `ghcr.io/britalodev/card-forge-mcp:0.1.0` e apague o initContainer
  `install` e o volume `src` — o JDK já vem assado na imagem.

---

## Caminho D — Servidor Linux com systemd

### 1. Dependências

```bash
sudo apt install -y python3.12 python3.12-venv openjdk-17-jdk-headless fonts-dejavu-core
sudo useradd --system --create-home --home-dir /var/lib/card-forge cardforge
```

### 2. Código

```bash
sudo -u cardforge git clone https://github.com/britalodev/card-forge-mcp.git /opt/card-forge-mcp
sudo -u cardforge python3.12 -m venv /opt/card-forge-mcp/.venv
sudo -u cardforge /opt/card-forge-mcp/.venv/bin/pip install /opt/card-forge-mcp
sudo mkdir -p /var/lib/card-forge && sudo chown cardforge:cardforge /var/lib/card-forge
```

### 3. O serviço

`/etc/card-forge-mcp.env` (modo `0600`):

```bash
CARDFORGE_HOME=/var/lib/card-forge
CARDFORGE_VERSION=2.0.16
CARDFORGE_JAVA=/usr/bin/java
CARDFORGE_JAVA_OPTS=-Xmx2g
CARDFORGE_JAVA_HEADLESS=true
CARDFORGE_BRIDGE_JAR_URL=https://github.com/britalodev/forge-bridge/releases/download/v0.1.0/forge-bridge.jar
MCP_TRANSPORT=http
MCP_HOST=127.0.0.1
MCP_PORT=8000
MCP_PATH=/mcp
MCP_ALLOWED_HOSTS=localhost,localhost:*,mcp-cardforge.britalodev.com,mcp-cardforge.britalodev.com:*
MCP_TOKEN=SEU_TOKEN
```

```bash
sudo chmod 600 /etc/card-forge-mcp.env
```

`/etc/systemd/system/card-forge-mcp.service`:

```ini
[Unit]
Description=Servidor MCP do Card-Forge
After=network-online.target

[Service]
Type=simple
User=cardforge
Group=cardforge
EnvironmentFile=/etc/card-forge-mcp.env
ExecStart=/opt/card-forge-mcp/.venv/bin/python -m card_forge_mcp.server
WorkingDirectory=/opt/card-forge-mcp
Restart=always
RestartSec=10
# a engine precisa de RAM
MemoryMax=4G

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now card-forge-mcp
sudo systemctl status card-forge-mcp
```

### 4. Reverse proxy com TLS (recomendado)

Não exponha a porta 8000 direto na internet:

```nginx
# /etc/nginx/sites-available/card-forge-mcp
server {
    listen 443 ssl http2;
    server_name mcp-cardforge.britalodev.com;

    ssl_certificate     /etc/letsencrypt/live/mcp-cardforge.britalodev.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/mcp-cardforge.britalodev.com/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;

        # uma partida simulada pode levar minutos
        proxy_read_timeout 900s;
        proxy_send_timeout 900s;
        proxy_buffering off;
    }
}
```

---

## O Java no container

No cluster **não há registry de imagens**, então a imagem do pod é
`python:3.12-slim-bookworm` — que não tem Java. Duas saídas foram testadas:

### Saída descartada: copiar o `/usr/lib/jvm` entre containers

O initContainer instalava o JDK e copiava `/usr/lib/jvm` para um volume
compartilhado. **Não funciona**, e o motivo é instructive:

1. no Debian, `conf/` e `lib/security/cacerts` são **symlinks** para
   `/etc/java-17-openjdk` e `/etc/ssl/certs/java` — sem `cp -aL` (que
   dereferencia) o JVM nem sobe (`Error loading java.security file`);
2. o `fontmanager` carrega `libharfbuzz`/`libfreetype`/`libfontconfig` em
   runtime — e o `ldd` só resolve o nível 1, então a cópia precisa iterar;
3. copiar a `libc` do container de origem para o de destino **quebra o
   binário** (`undefined symbol: __tunable_is_initialized`).

### Saída adotada: instalar o JDK no container principal

O container principal roda como root, tem `apt` e o cluster tem internet. Ele
instala o JDK 17 no boot — e o initContainer `jre-cache` deixa os `.deb` no
PVC, então um restart é rápido (só descompacta) e funciona até sem internet
(cai no `dpkg -i`).

```yaml
# o que o container principal roda
if ! command -v java >/dev/null 2>&1; then
  apt-get update -qq || true
  apt-get install -y -qq --no-install-recommends \
    -o Dir::Cache::archives=/forge/apt \
    openjdk-17-jdk-headless fonts-dejavu-core fontconfig \
    || dpkg -i /forge/apt/*.deb
fi
exec /opt/venv/bin/python -m card_forge_mcp.server
```

No caminho Docker, o JDK vem assado na imagem e esse passo não existe.

---

## Conectar seu cliente MCP

### opencode

`~/.config/opencode/opencode.json`:

```json
{
  "mcp": {
    "servers": {
      "card-forge": {
        "type": "remote",
        "url": "http://mcp-cardforge.britalodev.com/mcp",
        "headers": { "Authorization": "Bearer SEU_TOKEN" },
        "timeout": {
          "startup": 120000,
          "catalog": 60000,
          "execution": 900000
        }
      }
    }
  }
}
```

> **O `timeout` é obrigatório.** O padrão do opencode é **5 s** de execution
> timeout. Uma partida simulada leva ~9 s, e um torneio com vários decks leva
> minutos. **900 s (15 min)** evita o timeout no meio da simulação.

Registro automático:

```bash
python scripts/register_opencode.py --url http://mcp-cardforge.britalodev.com/mcp --token SEU_TOKEN
python scripts/register_opencode.py --show
python scripts/register_opencode.py --remove
```

### Claude Desktop / Cursor / Windsurf / Cline

```
URL:   http://mcp-cardforge.britalodev.com/mcp
Token: Bearer SEU_TOKEN
```

`claude_desktop_config.json` (Claude Desktop):

```json
{
  "mcpServers": {
    "card-forge": {
      "type": "http",
      "url": "http://mcp-cardforge.britalodev.com/mcp",
      "headers": { "Authorization": "Bearer SEU_TOKEN" }
    }
  }
}
```

### Qualquer cliente em Python

```python
from fastmcp import Client

async with Client(
    "http://mcp-cardforge.britalodev.com/mcp",
    auth="SEU_TOKEN",
) as client:
    status = await client.call_tool("forge_engine_status", {})
    print(status)
```

### Wrapper stdio (opcional)

```bash
npx -y mcp-remote http://mcp-cardforge.britalodev.com/mcp \
  --header "Authorization: Bearer SEU_TOKEN"
```

---

## Configuração

### Engine

| Variável | Padrão | Significado |
|---|---|---|
| `CARDFORGE_HOME` | `~/.local/share/card-forge` | raiz da instalação |
| `CARDFORGE_VERSION` | `2.0.16` | versão do Card-Forge |
| `CARDFORGE_JAVA` | `java` | executável Java |
| `CARDFORGE_JAVA_OPTS` | `-Xmx2g` | flags do JVM |
| `CARDFORGE_JAVA_HEADLESS` | `1` | roda sem display |
| `CARDFORGE_AUTOINSTALL` | `1` | baixa a engine se faltar |
| `CARDFORGE_DOWNLOAD_TIMEOUT_S` | `1800` | timeout do download do release |
| `CARDFORGE_GAME_CLOCK_S` | `120` | segundos antes de declarar empate |
| `CARDFORGE_SIM_TIMEOUT_S` | `3600` | timeout do processo de simulação |
| `CARDFORGE_BRIDGE_JAR` | — | caminho do `forge-bridge.jar` |
| `CARDFORGE_BRIDGE_JAR_URL` | — | URL para baixar o bridge |

### MCP

| Variável | Padrão | Significado |
|---|---|---|
| `MCP_TRANSPORT` | `stdio` | `stdio` (local) ou `http` (homelab) |
| `MCP_HOST` | `127.0.0.1` | bind do servidor HTTP |
| `MCP_PORT` | `8000` | porta do servidor HTTP |
| `MCP_PATH` | `/mcp` | caminho do endpoint MCP |
| `MCP_TOKEN` | — | token Bearer (obrigatório no modo http) |
| `MCP_ALLOWED_HOSTS` | `localhost,...` | hosts aceitos no header `Host` (DNS-rebinding) |
| `LOG_LEVEL` | `INFO` | nível de log |

---

## Troubleshooting

### `401 Unauthorized`

O token não bate (ou não foi enviado). Confira o que o servidor espera:

```bash
kubectl -n cardforge get secret card-forge-mcp -o jsonpath='{.data.token}' | base64 -d; echo
```

Sem o prefixo `Bearer` no header, o FastMCP rejeita.

### `403` na resposta

O `Host` não está na allowlist (proteção DNS-rebinding):

```bash
kubectl -n cardforge set env deploy/card-forge-mcp "MCP_ALLOWED_HOSTS=host1,host1:*,host2,host2:*"
```

### `Could not load deck` na simulação

O `cwd` do processo Java não é o diretório de instalação — a engine não acha
`res/`. No cluster isso acontece quando o `CARDFORGE_HOME` do pod aponta para
um lugar diferente do install_dir. Confira:

```bash
kubectl -n cardforge exec deploy/card-forge-mcp -- ls -la /forge/2.0.16/res/cardsfolder | head
```

### `HeadlessException` ou `InternalError: FontManagerFactory`

Falta o `fontconfig`/fontes. Use o `jdk-headless` (não o `jre-headless`) e
garanta `fonts-dejavu-core`. No cluster, o initContainer `jre-cache` já baixa
os `.deb` certos.

### `Error loading java.security file`

O JVM foi copiado sem dereferenciar os symlinks do Debian (`conf/`,
`lib/security/cacerts`). No cluster isso não ocorre (o JDK é instalado
depois); se você montou o volume à mão, use `cp -aL`.

### A simulação é muito lenta

O bridge não está rodando: cada chamada paga ~25 s de boot de JVM. Veja:

```bash
kubectl -n cardforge logs deploy/card-forge-mcp | grep -i bridge
```

Se o `forge-bridge.jar` não foi baixado, o release
`britalodev/forge-bridge` não existe ou a URL mudou. O MCP avisa no boot:
`bridge indisponivel (o MCP usa o modo CLI)`.

### `java: not found` no pod

O `apt-get install` falhou. Veja o log do container principal e o cache:

```bash
kubectl -n cardforge logs deploy/card-forge-mcp | grep -A5 "instalando o JDK"
kubectl -n cardforge exec deploy/card-forge-mcp -- ls /forge/apt/*.deb | head
```

### O pod fica em `Pending`

O PVC (`local-path`, `ReadWriteOnce`) está amarrado a um nó:

```bash
kubectl -n cardforge describe pvc card-forge-data | tail -20
```

### O pod fica reiniciando (OOMKilled)

A simulação precisa de RAM. O limite está em 4 Gi; se o nó estiver apertado,
aumente o limite do pod ou reduza `CARDFORGE_JAVA_OPTS` (e o número de jogos).

### `ImagePullBackOff` / `dial tcp: lookup registry-1.docker.io`

O cluster está sem internet para o registry. No caminho k3s deste projeto o
código vai num Secret, então o único pull é a imagem base
`python:3.12-slim-bookworm`.

---

## Testes

```bash
pip install -e ".[dev]"
pytest -v
```

---

## Operação

### O que o `forge_engine_status` devolve

```json
{
  "version": "2.0.16",
  "installed": true,
  "cards_loaded": 34482,
  "formats": ["Commander", "DuelCommander", "..."],
  "ai_profiles": ["Cautious", "Default", "Experimental", "Hard", "Hardest", "Reckless"],
  "bridge_running": true
}
```

### Como reportar win rate

> ⚠️ A IA do Forge é heurística: boa com Aggro e midrange, fraca com control,
> ruim com combo (é a documentação da própria engine, `docs/AI.md`).
> Win rate contra a IA **não** é previsão de resultado contra um humano.
> Apresente sempre como "simulação da engine", nunca como "força do deck".

### Manutenção

| Ação | Como |
|---|---|
| Atualizar a engine | mude `CARDFORGE_VERSION`, apague o install_dir no PVC e reinicie o pod |
| Ver o log | `kubectl -n cardforge logs -f deploy/card-forge-mcp` |
| Recomeçar do zero | apague o PVC (`kubectl -n cardforge delete pvc card-forge-data`) e o pod |
| Rebuildar o bridge | `mvn package` no repo `forge-bridge` e publique o release |

### Limites conhecidos

- Uma partida consome ~9 s (o resto é boot da JVM, que o bridge evita).
- O `-f` do `sim` escolhe a **variante de jogo** (`GameType`), não a lista de
  banidos do formato sancionado — a legalidade é checada à parte, em
  `forge_deck_check`.
- As imagens (`assets`) não vêm no payload do release; não são necessárias para
  rodar headless.

---

## Licença

O wrapper MCP é **MIT**. O Card-Forge e o `forge-bridge` são **GPL-3.0** —
artefatos separados, nunca embutidos no wrapper.
