"""Idempotently backfill retained Redis conversation history into Qdrant."""

import asyncio
import json
import uuid
from typing import Any

import redis.asyncio as aioredis

from backend.config import settings
from backend.rag.pipeline import RAGPipeline


async def migrate_session(
    redis_client: aioredis.Redis,
    rag: RAGPipeline,
    session_id: str,
) -> int:
    raw_meta = await redis_client.get(f"session:{session_id}:meta")
    if not raw_meta:
        print(f"Skipping session {session_id}: metadata has expired.")
        return 0

    meta = json.loads(raw_meta)
    project_id = meta.get("project_id", "default")
    raw_turns = await redis_client.lrange(f"session:{session_id}:history", 0, -1)
    migrated = 0

    for index, raw_turn in enumerate(raw_turns):
        turn: dict[str, Any] = json.loads(raw_turn)
        role = turn.get("role")
        content = turn.get("content", "")
        if role not in {"user", "assistant"} or not content:
            continue
        await rag.ingest_turn(
            text=content,
            project_id=project_id,
            session_id=session_id,
            doc_type="user_idea" if role == "user" else "design",
        )
        migrated += 1
    return migrated


async def main() -> None:
    redis_client = aioredis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
    rag = RAGPipeline()
    await rag.connect()
    sessions = 0
    documents = 0
    try:
        async for key in redis_client.scan_iter(match="session:*:history"):
            session_id = key.split(":")[1]
            documents += await migrate_session(redis_client, rag, session_id)
            sessions += 1
    finally:
        await redis_client.aclose()
        await rag.disconnect()
    print(f"Migrated {documents} retained turns from {sessions} sessions.")


if __name__ == "__main__":
    asyncio.run(main())
