# ── Stage 1: Build ────────────────────────────────────────────────────────────
FROM node:20-slim AS builder

WORKDIR /app
COPY package.json tsconfig.json ./
RUN npm install
COPY src/ ./src/
RUN npm run build

# ── Stage 2: Runtime ──────────────────────────────────────────────────────────
FROM node:20-slim AS runtime

# System dependencies:
#   chromium          — headless browser for mermaid-cli
#   default-jre-headless — Java for plantuml.jar
#   graphviz          — dot/neato/circo CLI
#   wget              — download plantuml.jar
#   fonts-noto        — unicode font support in diagrams
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium \
    default-jre-headless \
    graphviz \
    wget \
    fonts-noto-core \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Download PlantUML JAR (pinned version for reproducibility)
RUN wget -q \
    "https://github.com/plantuml/plantuml/releases/download/v1.2024.7/plantuml-1.2024.7.jar" \
    -O /opt/plantuml.jar

# Install mermaid-cli globally
# PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=true — we use the system Chromium above
ENV PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=true
RUN npm install -g @mermaid-js/mermaid-cli@11

WORKDIR /app

# Copy built output and production deps
COPY --from=builder /app/dist ./dist
COPY --from=builder /app/package.json ./
RUN npm install --omit=dev

# ── Environment ───────────────────────────────────────────────────────────────
ENV NODE_ENV=production
ENV PORT=3001
ENV PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium
ENV PLANTUML_JAR=/opt/plantuml.jar

# ── Security: non-root user ───────────────────────────────────────────────────
RUN useradd -m -u 1001 mcpuser && chown -R mcpuser /app
USER mcpuser

EXPOSE 3001
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD wget -qO- http://localhost:3001/health || exit 1

CMD ["node", "dist/index.js"]
