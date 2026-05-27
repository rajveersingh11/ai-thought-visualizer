"""
Retriever — hybrid search + cross-encoder reranking.

Pipeline:
  1. Run dense vector search  (top-10)
  2. Run keyword text search  (top-10)
  3. Deduplicate by point ID
  4. Rerank with cross-encoder (ms-marco-MiniLM-L-6-v2)  → top-5
  5. Format into a context string for prompt injection

The cross-encoder reranker scores (query, passage) pairs directly,
which is significantly more accurate than cosine similarity alone for
technical / architecture queries.
"""

import logging
from functools import lru_cache

logger = logging.getLogger(__name__)

RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
TOP_K_RETRIEVAL = 10   # candidates from each search arm
TOP_K_FINAL     = 5    # chunks injected into the prompt
MAX_CHUNK_CHARS = 800  # truncate very long chunks in the context window


@lru_cache(maxsize=1)
def _get_reranker():
    from sentence_transformers import CrossEncoder
    logger.info("Loading reranker model %s …", RERANKER_MODEL)
    model = CrossEncoder(RERANKER_MODEL)
    logger.info("Reranker loaded")
    return model


class Retriever:
    def __init__(self, store, embedder):
        self.store    = store      # QdrantStore
        self.embedder = embedder   # Embedder

    async def retrieve(self, query: str, project_id: str) -> list[dict]:
        """
        Full hybrid retrieve + rerank pipeline.
        Returns a list of dicts: {chunk_text, score, doc_type, session_id, timestamp}
        """
        # 1. Embed the query
        query_vector = self.embedder.embed_query(query)

        # 2. Dense search
        dense_hits = await self.store.dense_search(
            project_id=project_id,
            query_vector=query_vector,
            top_k=TOP_K_RETRIEVAL,
        )

        # 3. Keyword search
        keyword_hits = await self.store.keyword_search(
            project_id=project_id,
            query_text=query,
            top_k=TOP_K_RETRIEVAL,
        )

        # 4. Merge and deduplicate by point ID
        seen_ids = set()
        candidates = []
        for hit in dense_hits + keyword_hits:
            if hit.id not in seen_ids:
                seen_ids.add(hit.id)
                candidates.append(hit)

        if not candidates:
            return []

        # 5. Cross-encoder rerank
        reranker = _get_reranker()
        passages = [hit.payload.get("chunk_text", "") for hit in candidates]
        pairs    = [(query, p) for p in passages]
        scores   = reranker.predict(pairs)

        ranked = sorted(
            zip(candidates, scores),
            key=lambda x: x[1],
            reverse=True,
        )[:TOP_K_FINAL]

        # 6. Build result objects
        results = []
        for hit, score in ranked:
            payload = hit.payload or {}
            results.append({
                "chunk_text":  payload.get("chunk_text", "")[:MAX_CHUNK_CHARS],
                "score":       float(score),
                "doc_type":    payload.get("doc_type", "design"),
                "session_id":  payload.get("session_id", ""),
                "timestamp":   payload.get("timestamp", ""),
                "diagram_ref": payload.get("diagram_ref", ""),
            })

        logger.debug(
            "Retrieved %d chunks for project %s (top score=%.3f)",
            len(results), project_id, results[0]["score"] if results else 0,
        )
        return results

    @staticmethod
    def format_context(chunks: list[dict]) -> str:
        """
        Format retrieved chunks into a context block for prompt injection.
        The format is designed so the LLM can easily reference past designs.
        """
        if not chunks:
            return ""

        lines = ["--- RELEVANT PAST DESIGNS (use as context, do not repeat verbatim) ---"]
        for i, chunk in enumerate(chunks, 1):
            doc_type  = chunk.get("doc_type", "design")
            timestamp = chunk.get("timestamp", "")[:10]  # YYYY-MM-DD
            text      = chunk.get("chunk_text", "").strip()
            lines.append(f"\n[{i}] ({doc_type}, {timestamp})\n{text}")
        lines.append("\n--- END PAST DESIGNS ---")

        return "\n".join(lines)
