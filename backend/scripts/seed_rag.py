"""Seed a small reference design into the default RAG project."""

import asyncio

from backend.rag.pipeline import RAGPipeline


async def seed() -> None:
    rag = RAGPipeline()
    await rag.connect()
    await rag.ingest_turn(
        text=(
            "Microservices should define clear service boundaries, use an API "
            "gateway where appropriate, and include tracing, retries, and "
            "circuit breaking for remote calls."
        ),
        project_id="default",
        session_id="seed-session",
        doc_type="best_practice",
    )
    await rag.disconnect()
    print("Seeded default project RAG knowledge.")


if __name__ == "__main__":
    asyncio.run(seed())
