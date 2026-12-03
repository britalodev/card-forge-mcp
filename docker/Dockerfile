# Imagem do servidor MCP do Card-Forge.
#
# Build:
#   docker build -f docker/Dockerfile -t card-forge-mcp:0.1.0 .
#
# A imagem traz o Python + o JRE 17 (a engine é compilada com JDK 17) e o
# código do MCP. NÃO traz:
#   - a engine do Card-Forge (287 MB): ela é baixada no boot e vive num volume;
#   - o forge-bridge.jar: ele é compilado contra a engine (que é GPL), então
#     é baixado de um release separado.
#
# Por isso a imagem fica pequena (~450 MB) e a engine é baixada uma vez só.
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64

WORKDIR /app

# Dependências primeiro (cache de layer melhor).
# openjdk-17-jre-headless: a engine (jar-with-dependencies) foi compilada com
# JDK 17 e roda em headless (o modo `sim` não precisa de display).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        openjdk-17-jre-headless \
        ca-certificates \
        curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install --no-cache-dir .

RUN useradd --system --create-home --uid 10001 appuser \
    && mkdir -p /forge \
    && chown -R appuser:appuser /forge /app
USER appuser

# A engine e o bridge vivem aqui: monte um volume em /forge.
ENV CARDFORGE_HOME=/forge \
    CARDFORGE_JAVA=/usr/bin/java \
    CARDFORGE_JAVA_OPTS=-Xmx2g \
    CARDFORGE_JAVA_HEADLESS=true \
    MCP_TRANSPORT=http \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8000 \
    MCP_PATH=/mcp \
    LOG_LEVEL=INFO

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:8000/healthz" -o /dev/null -w "%{http_code}" | grep -qE '^(200|405|406)$' || exit 1

CMD ["python", "-m", "card_forge_mcp.server"]
