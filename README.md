# AI Thought Visualizer

Convert technical ideas into system designs and diagrams via a local LLM with persistent vector memory.

## Quick start

### 1. Pull models (one-time downloads)
```bash
# LLM (~4 GB)
docker run --rm -v ollama_models:/root/.ollama ollama/ollama pull qwen2.5-coder:7b

# Embedding model and reranker download automatically on first API call
# (nomic-embed-text-v1 ~350 MB, ms-marco-MiniLM ~80 MB)
```

### 2. Configure environment
```bash
cp .env.example .env
# Edit .env — set JWT_SECRET to a random 32-char string
```

### 3. Start the stack
```bash
cd docker
docker compose up --build
```

| Service     | URL                                    |
|-------------|----------------------------------------|
| Frontend    | http://localhost:3000                  |
| API docs    | http://localhost:8000/docs             |
| Health      | http://localhost:8000/health           |
| Qdrant UI   | http://localhost:6333/dashboard        |

## Architecture

```
frontend (Next.js :3000)
    ↓ SSE stream
api (FastAPI :8000)
    ├── auth.py                JWT + rate limiting
    ├── core/
    │   ├── session_manager.py   conversation state  (Redis db0)
    │   ├── pipeline_runner.py   RAG → LLM loop
    │   └── prompt_guard.py      injection defence
    ├── llm/
    │   ├── ollama_client.py     streaming Ollama wrapper
    │   ├── output_parser.py     JSON + Mermaid extraction
    │   └── system_prompt.py     locked prefix
    └── rag/                     ← Phase 2
        ├── pipeline.py          public interface: retrieve_context(), ingest_turn()
        ├── embedder.py          nomic-embed-text-v1 (768d)
        ├── qdrant_store.py      dense + keyword search, upsert, delete
        ├── retriever.py         RRF fusion + cross-encoder reranker
        └── ingester.py          chunker + embed + upsert
redis   (:6379)   db0=sessions  db1=Celery (Phase 5)
ollama  (:11434)  qwen2.5-coder:7b
qdrant  (:6333)   project_knowledge collection (768d cosine HNSW)
```

## RAG pipeline (Phase 2)

```
user query
    ↓ embed (nomic-embed-text, search_query: prefix)
    ↓
    ├── dense search   (Qdrant HNSW, top-10)
    └── keyword search (Qdrant full-text index, top-10)
            ↓
        RRF fusion  (k=60, top-10 merged)
            ↓
        cross-encoder rerank  (ms-marco-MiniLM, top-5)
            ↓
        context injection  → prepended to LLM prompt
                                          ↓
                                    Ollama LLM
```

After every assistant response, the text is chunked (512 chars, 100 overlap),
embedded, and stored in Qdrant so future questions in the same project
have access to all past designs.

## Disabling RAG

Set `RAG_ENABLED=false` in `.env` to run in Phase 1 (LLM-only) mode.
Qdrant is not required when RAG is disabled.

## Phase roadmap

| Phase | Status | Deliverable |
|-------|--------|-------------|
| 1 — Core chat + LLM      | ✅ Done | Streaming chat, JWT, Mermaid diagrams |
| 2 — RAG + vector DB       | ✅ Done | Qdrant, nomic-embed-text, hybrid search + rerank |
| 3 — Diagram rendering     | 🔲 Next | MCP diagram server, mermaid-cli, PlantUML |
| 4 — MCP expansion         | 🔲 | Doc export, interactive visuals, Celery |
| 5 — Testing + packaging   | 🔲 | pytest, Playwright E2E, CI, demo |

## Security

- Prompt injection defence (10 patterns, `core/prompt_guard.py`)
- JWT required in production (`ENVIRONMENT=production`)
- Qdrant queries filtered by `project_id` — users never see each other's data
- Non-root user in all Docker containers
- Run `pip-audit` and `npm audit` before deploying
