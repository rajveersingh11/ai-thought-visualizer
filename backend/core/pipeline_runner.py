"""
Pipeline runner — owns the RAG → LLM → tool-call execution loop.

Phase 1: LLM-only  ✓
Phase 2: RAG       ✓  (active)
Phase 5: MCP       🔲  (hook reserved)
"""

import logging
from typing import AsyncGenerator, Optional

from backend.llm.ollama_client import OllamaClient
from backend.llm.output_parser import ParsedResponse, parse_llm_response
from backend.llm.system_prompt import build_system_prompt, build_messages

logger = logging.getLogger(__name__)


class PipelineRunner:
    def __init__(self, ollama: OllamaClient, rag=None):
        """
        Args:
            ollama: OllamaClient instance (required)
            rag:    RAGPipeline instance (optional — None disables RAG)
        """
        self.ollama = ollama
        self.rag    = rag     # injected from main.py after RAGPipeline.connect()

    # ── Non-streaming run ─────────────────────────────────────────────────────

    async def run(
        self,
        user_message: str,
        conversation_history: list[dict],
        project_id: str = "default",
        session_id: Optional[str] = None,
    ) -> ParsedResponse:
        """
        Full pipeline run (non-streaming). Returns a fully parsed response.
        Also triggers async ingestion of the response into the vector store.
        """
        augmented_message = await self._augment_with_rag(user_message, project_id)

        system_prompt = build_system_prompt()
        messages      = build_messages(conversation_history, augmented_message)

        raw      = await self.ollama.chat_complete(messages, system_prompt)
        response = parse_llm_response(raw)

        # ── Phase 5 hook: MCP tool-call loop ─────────────────────────────────
        # if response.needs_tool_call:
        #     response = await mcp_client.dispatch(response)

        # Ingest assistant response into vector store (fire-and-forget)
        if self.rag and session_id:
            await self.rag.ingest_turn(
                text=raw,
                project_id=project_id,
                session_id=session_id,
            )

        return response

    # ── Streaming run ─────────────────────────────────────────────────────────

    async def stream_run(
        self,
        user_message: str,
        conversation_history: list[dict],
        project_id: str = "default",
    ) -> AsyncGenerator[str, None]:
        """
        Streaming pipeline run. Yields raw token chunks as they arrive.

        Note: ingestion of the full response is handled by the caller
        (main.py) after the stream completes, because we need the full
        text to chunk and embed.
        """
        augmented_message = await self._augment_with_rag(user_message, project_id)

        system_prompt = build_system_prompt()
        messages      = build_messages(conversation_history, augmented_message)

        async for token in self.ollama.stream_chat(messages, system_prompt):
            yield token

    # ── RAG augmentation ──────────────────────────────────────────────────────

    async def _augment_with_rag(
        self,
        user_message: str,
        project_id: str,
    ) -> str:
        """
        Retrieve relevant past context and prepend it to the user message.
        Returns the original message unchanged if RAG is disabled or returns nothing.
        """
        if not self.rag:
            return user_message

        context = await self.rag.retrieve_context(user_message, project_id)
        if not context:
            return user_message

        # Prepend context block before the user's actual question
        return f"{context}\n\nCurrent request: {user_message}"
