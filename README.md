# AI Thought Visualizer — Phase 1

Convert technical ideas into system designs and Mermaid diagrams via a local LLM.

## Quick start

### 1. Pull the LLM model (one-time)
```bash
docker run --rm ollama/ollama pull qwen2.5-coder:7b
```

### 2. Configure environment
```bash
cp .env.example .env
# Edit .env — at minimum change JWT_SECRET
```

### 3. Start the stack
```bash
cd docker
docker compose up --build
```

Frontend → http://localhost:3000  
API docs → http://localhost:8000/docs  
Health   → http://localhost:8000/health

## Architecture

```
frontend (Next.js :3000)
    ↓ SSE stream
api (FastAPI :8000)
    ├── auth.py           JWT tokens + rate limiting
    ├── core/
    │   ├── session_manager.py   conversation state (Redis db0)
    │   ├── pipeline_runner.py   RAG→LLM loop (RAG slot ready for Phase 2)
    │   └── prompt_guard.py      injection defence + path traversal check
    └── llm/
        ├── ollama_client.py     streaming Ollama wrapper
        ├── output_parser.py     JSON + Mermaid extraction
        └── system_prompt.py     locked prefix template
redis (:6379)
    db0 = sessions
    db1 = Celery broker (Phase 5)
ollama (:11434)
    qwen2.5-coder:7b (primary)
    fallback: gemma2:9b → mistral:7b → phi3:mini
```

## Phase roadmap

| Phase | Status | Deliverable |
|-------|--------|-------------|
| 1. Core chat + LLM | ✅ **Done** | Streaming chat, JWT auth, Mermaid diagrams |
| 2. RAG + vector DB | 🔲 Next | Qdrant, nomic-embed-text, hybrid search + rerank |
| 3. Diagram rendering | 🔲 | MCP diagram server (mermaid-cli, PlantUML) |
| 4. MCP expansion | 🔲 | Doc export, interactive visuals, Celery workers |
| 5. Testing & packaging | 🔲 | Full Docker Compose, docs, demo |

## Security notes

- Prompt injection defence is active (`core/prompt_guard.py`)
- Path traversal guard on all file exports
- JWT required in production (`ENVIRONMENT=production`)
- Redis session isolation per user_id
- Non-root user in both Docker containers
- Run `pip-audit` and `npm audit` before deploying

## Development (without Docker)

```bash
# Backend
cd api
pip install -r requirements.txt
uvicorn api.main:app --reload

# Frontend
cd frontend
npm install
npm run dev
```
