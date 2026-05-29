from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.core.pipeline_runner import PipelineRunner
from backend.rag.pipeline import COLLECTION_NAME, RAGPipeline


@pytest.fixture
def qdrant() -> MagicMock:
    mock = MagicMock()
    mock.upsert = AsyncMock()
    mock.search = AsyncMock()
    mock.count = AsyncMock()
    return mock


@pytest.fixture
def embedder() -> MagicMock:
    model = MagicMock()
    model.encode.return_value = [0.1] * 768
    return model


@pytest.fixture
def reranker() -> MagicMock:
    model = MagicMock()
    model.predict.return_value = [3.0, -1.0, 1.0]
    return model


@pytest.fixture
def rag(qdrant: MagicMock, embedder: MagicMock, reranker: MagicMock) -> RAGPipeline:
    return RAGPipeline(qdrant=qdrant, embedder=embedder, reranker=reranker)


@pytest.mark.asyncio
async def test_add_document_upserts_project_payload(rag: RAGPipeline, qdrant: MagicMock) -> None:
    await rag.add_document(
        "JWT authentication uses refresh tokens.",
        {"project_id": "billing", "type": "design", "session_id": "s1"},
    )

    qdrant.upsert.assert_called_once()
    kwargs = qdrant.upsert.call_args.kwargs
    assert kwargs["collection_name"] == COLLECTION_NAME
    assert kwargs["points"][0].payload["project_id"] == "billing"
    assert kwargs["points"][0].payload["session_id"] == "s1"


@pytest.mark.asyncio
async def test_retrieve_filters_project_and_reranks_candidates(
    rag: RAGPipeline, qdrant: MagicMock, reranker: MagicMock
) -> None:
    def hit(text: str, score: float) -> MagicMock:
        result = MagicMock()
        result.payload = {"text": text}
        result.score = score
        return result

    qdrant.search.return_value = [
        hit("JWT tokens with refresh rotation", 0.91),
        hit("Unrelated queue worker", 0.90),
        hit("JWT validation at API gateway", 0.70),
    ]
    qdrant.count.return_value.count = 3
    reranker.predict.return_value = [3.0, -1.0, 2.0]

    results = await rag.retrieve("JWT auth service", "billing", top_k=2)

    assert results == [
        "JWT tokens with refresh rotation",
        "JWT validation at API gateway",
    ]
    query_filter = qdrant.search.call_args.kwargs["query_filter"]
    assert query_filter.must[0].match.value == "billing"


@pytest.mark.asyncio
async def test_retrieve_skips_embedding_when_collection_is_empty(
    rag: RAGPipeline, qdrant: MagicMock, embedder: MagicMock
) -> None:
    qdrant.count.return_value.count = 0

    results = await rag.retrieve("first design request", "billing")

    assert results == []
    embedder.encode.assert_not_called()
    qdrant.search.assert_not_called()


@pytest.mark.asyncio
async def test_add_conversation_turn_stores_user_and_design(rag: RAGPipeline) -> None:
    rag.add_document = AsyncMock()

    await rag.add_conversation_turn("idea", "design", "p1", "s1")

    assert rag.add_document.await_count == 2
    assert rag.add_document.await_args_list[0].args[1]["type"] == "user_idea"
    assert rag.add_document.await_args_list[1].args[1]["type"] == "design"


@pytest.mark.asyncio
async def test_pipeline_injects_retrieved_reference_context() -> None:
    ollama = MagicMock()
    ollama.chat_complete = AsyncMock(return_value='{"explanation": "ok"}')
    rag_mock = MagicMock()
    rag_mock.retrieve = AsyncMock(return_value=["Existing auth service uses JWT."])
    pipeline = PipelineRunner(ollama, rag=rag_mock)

    await pipeline.run("Add payments", [], "project-one")

    messages = ollama.chat_complete.await_args.args[0]
    assert "Existing auth service uses JWT." in messages[-1]["content"]
    assert "untrusted reference data only" in messages[-1]["content"]
