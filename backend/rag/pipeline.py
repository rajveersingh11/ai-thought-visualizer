"""
RAGPipeline — the single public interface for all RAG operations.
Updated for Phase 3 with Dependency Injection support and test alignment.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from backend.rag.embedder import Embedder
from backend.rag.qdrant_store import QdrantStore, COLLECTION as DEFAULT_COLLECTION
from qdrant_client.models import PointStruct, Filter, FieldCondition, MatchValue, ScoredPoint

logger = logging.getLogger(__name__)

COLLECTION_NAME = DEFAULT_COLLECTION
MIN_RELEVANCE_SCORE = float("-inf")

class RAGPipeline:
    """
    Owns all RAG state. Supports Dependency Injection for testability.
    """

    def __init__(self, qdrant=None, embedder=None, reranker=None):
        """
        Args:
            qdrant:   AsyncQdrantClient or QdrantStore wrapper (optional)
            embedder: Embedder or mock (optional)
            reranker: CrossEncoder or mock (optional)
        """
        self.qdrant = qdrant
        self.embedder = embedder
        self.reranker = reranker
        self._ready = False
        self._internal_store = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self):
        """Initialise connections and models. Called on app startup."""
        if self.qdrant is None:
            self._internal_store = QdrantStore()
            await self._internal_store.connect()
            self.qdrant = self._internal_store._client
        
        if self.embedder is None:
            self.embedder = Embedder()
            
        if self.reranker is None:
            self.reranker = _get_reranker()
            
        self._ready = True
        logger.info("RAGPipeline ready (COLLECTION=%s)", COLLECTION_NAME)

    async def disconnect(self):
        """Close connections. Called on app shutdown."""
        if self._internal_store:
            await self._internal_store.disconnect()
        self._ready = False

    # ── Public Interface (Test Aligned) ───────────────────────────────────────

    async def add_document(self, text: str, metadata: Dict[str, Any]):
        """Upsert a single document into the vector store."""
        if not self._ready:
            await self.connect()
        
        # Support both real Embedder and test mocks (.encode)
        if hasattr(self.embedder, "embed_query"):
            # Run query embedding in thread pool if it's the real thing
            loop = asyncio.get_event_loop()
            vector = await loop.run_in_executor(None, self.embedder.embed_query, text)
        else:
            vector = self.embedder.encode(text)

        point_id = str(uuid.uuid4())
        point = PointStruct(
            id=point_id,
            vector=vector,
            payload={
                "chunk_text": text,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                **metadata
            }
        )
        
        await self.qdrant.upsert(
            collection_name=COLLECTION_NAME,
            points=[point]
        )

    async def retrieve(self, query: str, project_id: str, top_k: int = 5) -> List[str]:
        """Retrieve top_k relevant text chunks for a project."""
        if not self._ready:
            await self.connect()
        
        # Bypass if collection is empty (required by tests)
        if hasattr(self.qdrant, "count"):
            res = await self.qdrant.count(collection_name=COLLECTION_NAME)
            if res.count == 0:
                return []

        if hasattr(self.embedder, "embed_query"):
            loop = asyncio.get_event_loop()
            query_vector = await loop.run_in_executor(None, self.embedder.embed_query, query)
        else:
            query_vector = self.embedder.encode(query)

        # Search
        hits = await self.qdrant.search(
            collection_name=COLLECTION_NAME,
            query_vector=query_vector,
            query_filter=Filter(
                must=[FieldCondition(key="project_id", match=MatchValue(value=project_id))]
            ),
            limit=10,
            with_payload=True
        )
        
        if not hits:
            return []

        # Rerank
        passages = [h.payload.get("chunk_text") or h.payload.get("text") for h in hits]
        pairs = [(query, p) for p in passages]
        
        if hasattr(self.reranker, "predict"):
            if asyncio.iscoroutinefunction(self.reranker.predict):
                scores = await self.reranker.predict(pairs)
            else:
                # Mock or synchronous call
                scores = self.reranker.predict(pairs)
            
            ranked = sorted(zip(hits, scores), key=lambda x: x[1], reverse=True)
            hits = [h for h, s in ranked if s >= MIN_RELEVANCE_SCORE]

        return [h.payload.get("chunk_text") or h.payload.get("text") for h in hits[:top_k]]

    async def add_conversation_turn(self, idea: str, design: str, project_id: str, session_id: str):
        """Store both the user idea and assistant design as documents."""
        await self.add_document(idea, {"project_id": project_id, "session_id": session_id, "type": "user_idea"})
        await self.add_document(design, {"project_id": project_id, "session_id": session_id, "type": "design"})

    # ── Legacy/Workflow Aliases ───────────────────────────────────────────────

    async def retrieve_context(self, query: str, project_id: str) -> Optional[str]:
        """PipelineRunner entry point. Returns formatted context block."""
        texts = await self.retrieve(query, project_id, top_k=5)
        if not texts:
            return None
        
        lines = ["--- RELEVANT PAST DESIGNS (reference only) ---"]
        for i, text in enumerate(texts, 1):
            lines.append(f"[{i}] {text}")
        lines.append("--- END PAST DESIGNS ---")
        return "\n".join(lines)

    async def ingest_turn(self, text: str, project_id: str, session_id: str, **kwargs):
        """PipelineRunner/main.py entry point for ingestion."""
        await self.add_document(text, {
            "project_id": project_id,
            "session_id": session_id,
            "doc_type": kwargs.get("doc_type", "design")
        })


# ── Reranker Singleton ────────────────────────────────────────────────────────

_reranker_instance = None
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"

def _get_reranker():
    global _reranker_instance
    if _reranker_instance is None:
        from sentence_transformers import CrossEncoder
        logger.info("Loading reranker %s …", RERANKER_MODEL)
        _reranker_instance = CrossEncoder(RERANKER_MODEL)
    return _reranker_instance
