# AI Thought Visualizer

## Project Overview
A local AI system for converting technical ideas into system designs and diagrams, featuring persistent project memory (RAG).

## Current Phase: Phase 3 (Diagram Rendering)
The project is currently in Phase 3. Diagram rendering is implemented using MCP (Model Context Protocol) servers in `mcp-servers/` and a dedicated `backend/mcp/` module.

## Architectural Conventions
- **Backend:** FastAPI (Python 3.12+).
- **Frontend:** Next.js (TypeScript).
- **LLM Interface:** Ollama (local).
- **Session Store:** Redis (db 0).
- **Vector Store:** Qdrant.
- **RAG Pipeline:** Modularized in `backend/rag/`.
- **MCP Servers:** Diagram rendering server in `mcp-servers/diagram`.
- **Workflow:** Research -> Strategy -> Execution.

## Key Files
- `backend/main.py`: Entry point and route definitions.
- `backend/config/`: Centralized configuration management.
- `backend/core/pipeline_runner.py`: Orchestrates the RAG -> LLM loop.
- `backend/rag/pipeline.py`: Public interface for RAG operations.
- `backend/mcp/diagram_service.py`: Orchestrates server-side diagram rendering.
- `frontend/components/ChatPane.tsx`: Main chat UI.
- `frontend/components/DiagramViewer.tsx`: Mermaid and server-rendered diagram rendering.

## Tooling
- `docker-compose.yml`: Orchestrates Backend, frontend, Redis, Ollama, and Qdrant.
- `backend/scripts/`: Maintenance scripts (seeding, migration).
