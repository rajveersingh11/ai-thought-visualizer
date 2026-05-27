"""
Ingester — after every assistant turn, chunk the response text,
embed the chunks, and upsert them into Qdrant for future retrieval.

Ingestion is intentionally async and non-blocking: if it fails the
chat response is still returned; the error is just logged. Never
let ingestion break the user experience.

Chunking strategy:
  - Recursive character splitter (paragraph → sentence → word boundary)
  - Chunk size:  512 characters  (tuned for short LLM-generated designs)
  - Overlap:     100 characters  (preserves cross-chunk context)
  - Minimum chunk length: 80 characters (skip trivially short fragments)
"""

import asyncio
import logging

from backend.rag.embedder import Embedder
from backend.rag.qdrant_store import QdrantStore

logger = logging.getLogger(__name__)

CHUNK_SIZE    = 512
CHUNK_OVERLAP = 100
MIN_CHUNK_LEN = 80


def _recursive_split(text: str, chunk_size: int, overlap: int) -> list[str]:
    """
    Recursively split text on paragraph → sentence → word boundaries.
    Returns non-empty chunks of at most chunk_size characters.
    """
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    # Try split points in order of preference
    for sep in ["\n\n", "\n", ". ", " "]:
        parts = text.split(sep)
        if len(parts) < 2:
            continue

        chunks: list[str] = []
        current = ""

        for part in parts:
            joining = (current + sep + part) if current else part
            if len(joining) <= chunk_size:
                current = joining
            else:
                if current:
                    chunks.append(current.strip())
                # If single part is still too long, recurse
                if len(part) > chunk_size:
                    chunks.extend(_recursive_split(part, chunk_size, overlap))
                    current = ""
                else:
                    current = part

        if current:
            chunks.append(current.strip())

        if chunks:
            # Add overlap: prefix each chunk (except first) with tail of previous
            if overlap > 0 and len(chunks) > 1:
                overlapped = [chunks[0]]
                for i in range(1, len(chunks)):
                    tail = chunks[i - 1][-overlap:]
                    overlapped.append((tail + " " + chunks[i]).strip())
                return overlapped
            return chunks

    # Hard split as last resort
    return [
        text[i: i + chunk_size].strip()
        for i in range(0, len(text), chunk_size - overlap)
        if text[i: i + chunk_size].strip()
    ]


def chunk_document(text: str) -> list[str]:
    """
    Public chunking entry point.
    Returns chunks that meet the minimum length threshold.
    """
    raw_chunks = _recursive_split(text, CHUNK_SIZE, CHUNK_OVERLAP)
    return [c for c in raw_chunks if len(c) >= MIN_CHUNK_LEN]


class Ingester:
    """
    Chunks, embeds, and upserts content into Qdrant.
    One instance is shared across the application (injected into PipelineRunner).
    """

    def __init__(self, store: QdrantStore, embedder: Embedder):
        self.store    = store
        self.embedder = embedder

    async def ingest_turn(
        self,
        text: str,
        project_id: str,
        session_id: str,
        doc_type: str = "design",
        diagram_ref: str | None = None,
    ) -> int:
        """
        Chunk, embed, and store one assistant turn.
        Returns the number of chunks successfully stored.
        Errors are caught and logged — never propagated to callers.
        """
        try:
            chunks = chunk_document(text)
            if not chunks:
                logger.debug("No storable chunks from turn (project=%s)", project_id)
                return 0

            # Embed in a thread pool so we don't block the event loop
            # (sentence-transformers .encode() is CPU-bound / synchronous)
            loop = asyncio.get_event_loop()
            vectors = await loop.run_in_executor(
                None,
                self.embedder.embed_documents,
                chunks,
            )

            await self.store.upsert(
                project_id=project_id,
                session_id=session_id,
                chunks=chunks,
                vectors=vectors,
                doc_type=doc_type,
                diagram_ref=diagram_ref,
            )

            logger.info(
                "Ingested %d chunks for project=%s session=%s",
                len(chunks), project_id, session_id,
            )
            return len(chunks)

        except Exception as exc:
            logger.error(
                "Ingestion failed (project=%s): %s", project_id, exc, exc_info=True
            )
            return 0
