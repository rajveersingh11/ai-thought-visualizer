"""
AI Thought Visualizer — FastAPI entry point.
Phase 3: chat + streaming + RAG + MCP diagram rendering.
"""

import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.auth import create_token, get_current_user
from backend.config.settings import settings
from backend.core.pipeline_runner import PipelineRunner
from backend.core.prompt_guard import PromptGuardError, sanitise_input
from backend.core.session_manager import SessionManager
from backend.llm.ollama_client import OllamaClient
from backend.llm.output_parser import parse_llm_response
from backend.mcp.client import MCPDiagramClient
from backend.mcp.diagram_service import DiagramService
from backend.models.schemas import (
    ChatRequest, ChatResponse, DiagramOut, SectionsOut,
    TokenRequest, TokenResponse,
)
from backend.rag.pipeline import RAGPipeline

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ── Singletons ────────────────────────────────────────────────────────────────

session_mgr     = SessionManager()
ollama          = OllamaClient()
rag             = RAGPipeline()        if settings.RAG_ENABLED else None
mcp_client      = MCPDiagramClient()   if settings.MCP_ENABLED else None
diagram_svc     = DiagramService(mcp_client, settings.DIAGRAMS_ROOT) if mcp_client else None
pipeline        = PipelineRunner(ollama=ollama, rag=rag, diagram_service=diagram_svc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await session_mgr.connect()

    if rag:
        try:
            await rag.connect()
        except Exception as exc:
            logger.warning("RAG unavailable at startup: %s", exc)

    if mcp_client:
        available = await mcp_client.is_available()
        logger.info("MCP diagram server available: %s", available)

    logger.info(
        "Startup complete (RAG=%s, MCP=%s)",
        settings.RAG_ENABLED, settings.MCP_ENABLED,
    )
    yield

    if rag:
        await rag.disconnect()
    if mcp_client:
        await mcp_client.close()
    await session_mgr.disconnect()
    logger.info("Shutdown complete")


app = FastAPI(title="AI Thought Visualizer", version="3.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve rendered SVG files
os.makedirs(settings.DIAGRAMS_ROOT, exist_ok=True)
app.mount("/diagrams", StaticFiles(directory=settings.DIAGRAMS_ROOT), name="diagrams")

# ── Auth ──────────────────────────────────────────────────────────────────────

@app.post("/auth/token", response_model=TokenResponse)
async def issue_token(req: TokenRequest):
    return TokenResponse(access_token=create_token(req.user_id, req.project_ids))

# ── Chat ──────────────────────────────────────────────────────────────────────

@app.post("/chat")
async def chat(req: ChatRequest, user: dict = Depends(get_current_user)):

    try:
        clean_message = sanitise_input(req.message)
    except PromptGuardError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    user_id = user["sub"]
    if req.session_id:
        if not await session_mgr.validate_session(req.session_id, user_id):
            raise HTTPException(status_code=403, detail="Invalid session")
        session_id = req.session_id
    else:
        session_id = await session_mgr.create_session(req.project_id, user_id)

    history = await session_mgr.get_history(session_id)

    # ── Streaming ────────────────────────────────────────────────────────────
    if req.stream:
        async def event_generator():
            buffer = []
            try:
                async for token in pipeline.stream_run(
                    clean_message, history, project_id=req.project_id
                ):
                    buffer.append(token)
                    yield f"data: {json.dumps({'token': token})}\n\n"

                full_response = "".join(buffer)
                parsed        = parse_llm_response(full_response)

                # Phase 3: render diagrams server-side (after stream ends)
                parsed = await pipeline.render_diagrams(parsed, req.project_id)

                # Save turns to history
                await session_mgr.add_turn(session_id, "user",      clean_message)
                await session_mgr.add_turn(session_id, "assistant", full_response)

                # Phase 2: ingest into RAG
                if rag:
                    await rag.ingest_turn(
                        text=full_response,
                        project_id=req.project_id,
                        session_id=session_id,
                    )

                final = _build_response(parsed, session_id)
                yield f"data: {json.dumps({'done': True, 'response': final.model_dump()})}\n\n"

            except Exception as exc:
                logger.exception("Stream error: %s", exc)
                yield f"data: {json.dumps({'error': str(exc)})}\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ── Non-streaming ────────────────────────────────────────────────────────
    try:
        parsed = await pipeline.run(
            clean_message, history,
            project_id=req.project_id,
            session_id=session_id,
        )
    except Exception as exc:
        logger.exception("Pipeline error: %s", exc)
        raise HTTPException(status_code=500, detail="Pipeline failed")

    await session_mgr.add_turn(session_id, "user",      clean_message)
    await session_mgr.add_turn(session_id, "assistant", parsed.raw)

    return _build_response(parsed, session_id)

# ── Other routes ──────────────────────────────────────────────────────────────

@app.get("/session/{session_id}/history")
async def get_history(session_id: str, user: dict = Depends(get_current_user)):
    if not await session_mgr.validate_session(session_id, user["sub"]):
        raise HTTPException(status_code=403, detail="Invalid session")
    return await session_mgr.get_history(session_id)


@app.delete("/project/{project_id}/vectors")
async def delete_project_vectors(
    project_id: str, user: dict = Depends(get_current_user)
):
    if not rag:
        return {"rag_enabled": False}
    await rag.store.delete_project(project_id)
    return {"deleted": True, "project_id": project_id}


@app.get("/health")
async def health():
    model        = await ollama.get_active_model()
    mcp_ok       = (await mcp_client.is_available()) if mcp_client else False
    return {
        "status":        "ok",
        "active_model":  model,
        "rag_enabled":   settings.RAG_ENABLED,
        "rag_ready":     rag._ready if rag else False,
        "mcp_enabled":   settings.MCP_ENABLED,
        "mcp_available": mcp_ok,
    }

# ── Helper ────────────────────────────────────────────────────────────────────

def _build_response(parsed, session_id: str) -> ChatResponse:
    return ChatResponse(
        session_id=session_id,
        explanation=parsed.explanation,
        diagrams=[
            DiagramOut(
                type=d.type,
                title=d.title,
                code=d.code,
                rendered_url=getattr(d, "rendered_url", None),
                render_error=getattr(d, "render_error", None),
            )
            for d in parsed.diagrams
        ],
        sections=SectionsOut(
            overview=parsed.overview,
            components=parsed.components,
            data_flow=parsed.data_flow,
            deployment=parsed.deployment,
        ),
        follow_up_suggestions=parsed.follow_up_suggestions,
        parse_error=parsed.parse_error,
    )
