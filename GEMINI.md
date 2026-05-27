# AI Thought Visualizer

## Project Overview
A local AI system for converting technical ideas into system designs and diagrams, featuring persistent project memory (RAG).

## Current Phase: Phase 2 (RAG + Vector DB)
The project is currently in Phase 2. RAG is implemented using Qdrant and modularized components in `backend/rag/`.

## Architectural Conventions
- **Backend:** FastAPI (Python 3.12+).
- **Frontend:** Next.js (TypeScript).
- **LLM Interface:** Ollama (local).
- **Session Store:** Redis (db 0).
- **Vector Store:** Qdrant.
- **RAG Pipeline:** Modularized in `backend/rag/`.
  - `embedder.py`: Nomic Embed Text v1.5.
  - `retriever.py`: Hybrid search (dense + keyword) with RRF fusion and cross-encoder reranking.
  - `ingester.py`: Recursive character splitting and ingestion.
  - `qdrant_store.py`: Abstraction for Qdrant operations.
- **Workflow:** Research -> Strategy -> Execution.

## Key Files
- `backend/main.py`: Entry point and route definitions.
- `backend/config/`: Centralized configuration management.
- `backend/core/pipeline_runner.py`: Orchestrates the RAG -> LLM loop.
- `backend/rag/pipeline.py`: Public interface for RAG operations.
- `frontend/components/ChatPane.tsx`: Main chat UI.
- `frontend/components/DiagramViewer.tsx`: Mermaid diagram rendering.

## Tooling
- `docker-compose.yml`: Orchestrates Backend, frontend, Redis, Ollama, and Qdrant.
- `backend/scripts/`: Maintenance scripts (seeding, migration).
