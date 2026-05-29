"""
Qdrant vector store — upsert, dense search, keyword search, delete.

Collection layout:
  name:    "project_knowledge"
  vectors: 768-dim cosine (nomic-embed-text)
  payload: project_id, chunk_text, doc_type, session_id, timestamp, diagram_ref

CRITICAL: every search is filtered by project_id so users never see
each other's data (namespace isolation).
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Literal

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    ScoredPoint,
    TextIndexParams,
    TokenizerType,
    VectorParams,
)

logger = logging.getLogger(__name__)

COLLECTION = "project_knowledge"
VECTOR_DIM  = 768
QDRANT_URL  = "http://qdrant:6333"   # docker service name


class QdrantStore:
    def __init__(self, url: str = QDRANT_URL):
        self._url = url
        self._client: AsyncQdrantClient | None = None

    async def connect(self):
        self._client = AsyncQdrantClient(url=self._url)
        await self._ensure_collection()
        logger.info("QdrantStore connected to %s", self._url)

    async def disconnect(self):
        if self._client:
            await self._client.close()

    # ── Collection setup ─────────────────────────────────────────────────────

    async def _ensure_collection(self):
        """Create collection if it does not exist."""
        exists = await self._client.collection_exists(COLLECTION)
        if not exists:
            await self._client.create_collection(
                collection_name=COLLECTION,
                vectors_config=VectorParams(size=VECTOR_DIM, distance=Distance.COSINE),
            )
            # Index project_id for fast payload filtering
            await self._client.create_payload_index(
                collection_name=COLLECTION,
                field_name="project_id",
                field_schema=PayloadSchemaType.KEYWORD,
            )
            # Full-text index on chunk_text for keyword (BM25-style) search
            await self._client.create_payload_index(
                collection_name=COLLECTION,
                field_name="chunk_text",
                field_schema=TextIndexParams(
                    type="text",
                    tokenizer=TokenizerType.WORD,
                    min_token_len=2,
                    max_token_len=20,
                    lowercase=True,
                ),
            )
            logger.info("Created Qdrant collection '%s'", COLLECTION)

    # ── Write ────────────────────────────────────────────────────────────────

    async def upsert(
        self,
        project_id: str,
        session_id: str,
        chunks: list[str],
        vectors: list[list[float]],
        doc_type: Literal["design", "diagram", "idea"] = "design",
        diagram_ref: str | None = None,
    ) -> list[str]:
        """
        Store a list of text chunks with their embeddings.
        Returns the list of point IDs (UUIDs) that were upserted.
        """
        if not chunks:
            return []

        now = datetime.now(timezone.utc).isoformat()
        points = []
        point_ids = []

        for chunk, vector in zip(chunks, vectors):
            point_id = str(uuid.uuid4())
            point_ids.append(point_id)
            points.append(PointStruct(
                id=point_id,
                vector=vector,
                payload={
                    "project_id": project_id,
                    "session_id": session_id,
                    "chunk_text": chunk,
                    "doc_type": doc_type,
                    "timestamp": now,
                    "diagram_ref": diagram_ref or "",
                },
            ))

        await self._client.upsert(collection_name=COLLECTION, points=points)
        logger.debug("Upserted %d chunks for project %s", len(points), project_id)
        return point_ids

    async def delete_project(self, project_id: str):
        """Delete all vectors for a project (used when a project is deleted)."""
        await self._client.delete(
            collection_name=COLLECTION,
            points_selector=Filter(
                must=[FieldCondition(key="project_id", match=MatchValue(value=project_id))]
            ),
        )
        logger.info("Deleted all vectors for project %s", project_id)

    # ── Search ───────────────────────────────────────────────────────────────

    async def dense_search(
        self,
        project_id: str,
        query_vector: list[float],
        top_k: int = 10,
    ) -> list[ScoredPoint]:
        """
        Dense vector search filtered to a single project.
        Returns ScoredPoint objects with .score and .payload.
        """
        results = await self._client.search(
            collection_name=COLLECTION,
            query_vector=query_vector,
            query_filter=Filter(
                must=[FieldCondition(key="project_id", match=MatchValue(value=project_id))]
            ),
            limit=top_k,
            with_payload=True,
        )
        return results

    async def keyword_search(
        self,
        project_id: str,
        query_text: str,
        top_k: int = 10,
    ) -> list[ScoredPoint]:
        """
        Full-text keyword search on chunk_text, filtered to a single project.
        Qdrant's text index provides BM25-style scoring.
        """
        from qdrant_client.models import MatchText

        results = await self._client.scroll(
            collection_name=COLLECTION,
            scroll_filter=Filter(
                must=[
                    FieldCondition(key="project_id", match=MatchValue(value=project_id)),
                    FieldCondition(key="chunk_text", match=MatchText(text=query_text)),
                ]
            ),
            limit=top_k,
            with_payload=True,
            with_vectors=False,
        )
        # scroll returns (points, next_page_offset) — convert points to ScoredPoint-like
        points, _ = results
        # Assign a dummy score of 1.0 (keyword matches don't have cosine scores)
        return [ScoredPoint(id=p.id, version=0, score=1.0, payload=p.payload) for p in points]
