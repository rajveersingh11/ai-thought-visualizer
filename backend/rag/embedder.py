"""
Embedder — wraps nomic-embed-text via sentence-transformers.

Model: nomic-ai/nomic-embed-text-v1.5
  - 768-dimensional vectors
  - Strong on long technical text and code
  - ~350 MB on disk, ~1.4 GB RAM when loaded
  - Runs CPU-only, no GPU required

The model is lazy-loaded on the first embed() call so startup is fast.
"""

import logging
from functools import lru_cache

import numpy as np

logger = logging.getLogger(__name__)

MODEL_NAME = "nomic-ai/nomic-embed-text-v1.5"
EMBEDDING_DIM = 768

# Prefix required by nomic-embed-text for asymmetric search:
# - "search_document:" for texts being stored
# - "search_query:"    for the query at retrieval time
DOC_PREFIX   = "search_document: "
QUERY_PREFIX = "search_query: "


@lru_cache(maxsize=1)
def _get_model():
    """Load and cache the model (singleton, loaded once per process)."""
    from sentence_transformers import SentenceTransformer
    logger.info("Loading embedding model %s …", MODEL_NAME)
    model = SentenceTransformer(MODEL_NAME, trust_remote_code=True)
    logger.info("Embedding model loaded (dim=%d)", EMBEDDING_DIM)
    return model


class Embedder:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """
        Embed a batch of document chunks for storage.
        Prepends the nomic 'search_document:' prefix to each text.
        Returns a list of 768-dim float vectors.
        """
        if not texts:
            return []
        prefixed = [DOC_PREFIX + t for t in texts]
        model = _get_model()
        vectors = model.encode(prefixed, normalize_embeddings=True, show_progress_bar=False)
        return vectors.tolist()

    def embed_query(self, query: str) -> list[float]:
        """
        Embed a single query for retrieval.
        Prepends the nomic 'search_query:' prefix.
        Returns a single 768-dim float vector.
        """
        model = _get_model()
        vector = model.encode(
            QUERY_PREFIX + query,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return vector.tolist()

    @staticmethod
    def chunk_text(text: str, chunk_size: int = 1024, overlap: int = 200) -> list[str]:
        """
        Recursive character splitter.
        Splits on paragraph boundaries first, then sentences, then words.
        Returns chunks of approximately chunk_size characters with overlap.
        """
        if len(text) <= chunk_size:
            return [text.strip()] if text.strip() else []

        # Try splitting on double newline (paragraph), then single newline, then space
        for separator in ["\n\n", "\n", " "]:
            parts = text.split(separator)
            if len(parts) > 1:
                break
        else:
            # No separator found — hard split
            return [
                text[i : i + chunk_size]
                for i in range(0, len(text), chunk_size - overlap)
            ]

        chunks = []
        current = ""

        for part in parts:
            candidate = (current + separator + part).strip() if current else part.strip()
            if len(candidate) <= chunk_size:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                # If single part exceeds chunk_size, recurse
                if len(part) > chunk_size:
                    chunks.extend(Embedder.chunk_text(part, chunk_size, overlap))
                    current = ""
                else:
                    current = part.strip()

        if current:
            chunks.append(current)

        # Add overlap: prefix each chunk (except first) with end of previous chunk
        if overlap > 0 and len(chunks) > 1:
            overlapped = [chunks[0]]
            for i in range(1, len(chunks)):
                prefix = chunks[i - 1][-overlap:]
                overlapped.append((prefix + " " + chunks[i]).strip())
            return overlapped

        return chunks
