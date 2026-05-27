"""
RAGPipeline — the single public interface for all RAG operations.

Usage in pipeline_runner.py:
    context_str = await rag.retrieve_context(user_message, project_id)
    await rag.ingest_turn(assistant_response, project_id, session_id)

Hybrid search flow (per retrieve_context call):
  1. Embed query (nomic-embed-text, search_query: prefix)
  2. Dense vector search  → top-10 scored points
  3. Keyword text search  → top-10 scored points
  4. RRF fusion           → merged ranked list, top-10
  5. Cross-encoder rerank → top-5
  6. Format into context block for prompt injection
"""

import asyncio
import logging
from typing import Optional

from backend.rag.embedder import Embedder
from backend.rag.ingester import Ingester
from backend.rag.qdrant_store import QdrantStore
from backend.rag.retriever import Retriever

logger = logging.getLogger(__name__)

# Minimum reranker score to include a chunk in the context.
# ms-marco-MiniLM scores are logits (unbounded); empirically:
#   > 0   = plausibly relevant
#   > 3   = clearly relevant
#   > 6   = highly relevant
MIN_RELEVANCE_SCORE = float("-inf")  # include everything in top-5 by default


class RAGPipeline:
    """
    Owns all RAG state. One instance per application, created in main.py
    and injected into PipelineRunner.
    """

    def __init__(self):
        self.store    = QdrantStore()
        self.embedder = Embedder()
        self.retriever = Retriever(store=self.store, embedder=self.embedder)
        self.ingester  = Ingester(store=self.store, embedder=self.embedder)
        self._ready    = False

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self):
        """Connect to Qdrant and ensure collection exists. Called on app startup."""
        await self.store.connect()
        self._ready = True
        logger.info("RAGPipeline ready")

    async def disconnect(self):
        """Close the Qdrant connection. Called on app shutdown."""
        await self.store.disconnect()
        self._ready = False

    # ── Retrieve ──────────────────────────────────────────────────────────────

    async def retrieve_context(
        self,
        query: str,
        project_id: str,
    ) -> Optional[str]:
        """
        Retrieve relevant context for a query.
        Returns a formatted context string for prompt injection,
        or None if no relevant chunks are found or RAG is not ready.
        """
        if not self._ready:
            logger.warning("RAGPipeline not ready — skipping retrieval")
            return None

        try:
            # Run query embedding in thread pool (CPU-bound)
            loop = asyncio.get_event_loop()
            query_vector = await loop.run_in_executor(
                None, self.embedder.embed_query, query
            )

            # Parallel dense + keyword search
            dense_task   = self.store.dense_search(project_id, query_vector, top_k=10)
            keyword_task = self.store.keyword_search(project_id, query, top_k=10)
            dense_hits, keyword_hits = await asyncio.gather(dense_task, keyword_task)

            # RRF fusion
            fused = _reciprocal_rank_fusion(dense_hits, keyword_hits, k=60, top_n=10)
            if not fused:
                return None

            # Cross-encoder rerank (CPU-bound, run in thread pool)
            passages = [h.payload.get("chunk_text", "") for h in fused]
            pairs    = [(query, p) for p in passages]

            reranker = _get_reranker()
            scores   = await loop.run_in_executor(None, reranker.predict, pairs)

            ranked = sorted(
                zip(fused, scores),
                key=lambda x: x[1],
                reverse=True,
            )[:5]

            # Filter by minimum relevance score
            relevant = [(hit, score) for hit, score in ranked if score >= MIN_RELEVANCE_SCORE]
            if not relevant:
                return None

            # Build result dicts
            chunks = []
            for hit, score in relevant:
                payload = hit.payload or {}
                chunks.append({
                    "chunk_text":  payload.get("chunk_text", "")[:800],
                    "score":       float(score),
                    "doc_type":    payload.get("doc_type", "design"),
                    "session_id":  payload.get("session_id", ""),
                    "timestamp":   payload.get("timestamp", "")[:10],
                })

            logger.info(
                "Retrieved %d chunks for project=%s (best score=%.2f)",
                len(chunks), project_id, chunks[0]["score"],
            )
            return _format_context(chunks)

        except Exception as exc:
            logger.error("RAG retrieval failed (project=%s): %s", project_id, exc, exc_info=True)
            return None

    # ── Ingest ────────────────────────────────────────────────────────────────

    async def ingest_turn(
        self,
        text: str,
        project_id: str,
        session_id: str,
        doc_type: str = "design",
        diagram_ref: Optional[str] = None,
    ) -> int:
        """
        Store an assistant response into the vector store for future retrieval.
        Returns the number of chunks stored (0 on failure).
        Non-blocking — errors are logged, never raised.
        """
        if not self._ready:
            return 0
        return await self.ingester.ingest_turn(
            text=text,
            project_id=project_id,
            session_id=session_id,
            doc_type=doc_type,
            diagram_ref=diagram_ref,
        )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _reciprocal_rank_fusion(list_a, list_b, k: int = 60, top_n: int = 10):
    """
    Combine two ranked lists using Reciprocal Rank Fusion.

    score(d) = Σ  1 / (k + rank(d))
               for each list containing d

    k=60 is the standard value (Robertson & Zaragoza, 2009).
    Higher k → less penalisation of low-ranked results.
    """
    from collections import defaultdict

    scores: dict[str, float] = defaultdict(float)
    point_map: dict[str, object] = {}

    for rank, hit in enumerate(list_a, start=1):
        pid = str(hit.id)
        scores[pid]    += 1.0 / (k + rank)
        point_map[pid]  = hit

    for rank, hit in enumerate(list_b, start=1):
        pid = str(hit.id)
        scores[pid]    += 1.0 / (k + rank)
        point_map[pid]  = hit

    # Sort by fused score descending, return top_n ScoredPoint-like objects
    ranked_ids = sorted(scores, key=lambda pid: scores[pid], reverse=True)[:top_n]
    return [point_map[pid] for pid in ranked_ids]


def _format_context(chunks: list[dict]) -> str:
    """
    Format retrieved chunks as a prompt context block.
    The structure is deliberately clear so the LLM can distinguish
    retrieved context from the current user request.
    """
    lines = ["--- RELEVANT PAST DESIGNS (reference only — do not repeat verbatim) ---"]
    for i, chunk in enumerate(chunks, 1):
        doc_type  = chunk.get("doc_type", "design")
        timestamp = chunk.get("timestamp", "unknown date")
        text      = chunk.get("chunk_text", "").strip()
        lines.append(f"\n[{i}] {doc_type} · {timestamp}\n{text}")
    lines.append("\n--- END PAST DESIGNS ---")
    return "\n".join(lines)


# ── Reranker singleton ────────────────────────────────────────────────────────

_reranker_instance = None
_reranker_lock     = asyncio.Lock()

RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


def _get_reranker():
    """Lazy-load the cross-encoder reranker (process-level singleton)."""
    global _reranker_instance
    if _reranker_instance is None:
        from sentence_transformers import CrossEncoder
        logger.info("Loading reranker model %s …", RERANKER_MODEL)
        _reranker_instance = CrossEncoder(RERANKER_MODEL)
        logger.info("Reranker loaded")
    return _reranker_instance
