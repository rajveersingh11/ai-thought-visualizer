"""
Session manager — owns conversation state and history.
Stores turn history in Redis db0, keyed by session_id + project_id.
"""

import json
import logging
import uuid
from datetime import datetime, timezone

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

REDIS_URL = "redis://redis:6379/0"   # db0 = sessions
MAX_HISTORY = 20                      # turns to retain per session


class SessionManager:
    def __init__(self, redis_url: str = REDIS_URL):
        self._redis: aioredis.Redis | None = None
        self._redis_url = redis_url

    async def connect(self):
        self._redis = await aioredis.from_url(
            self._redis_url, encoding="utf-8", decode_responses=True
        )
        logger.info("SessionManager connected to Redis")

    async def disconnect(self):
        if self._redis:
            await self._redis.aclose()

    # ── Session lifecycle ────────────────────────────────────────────────────

    async def create_session(self, project_id: str, user_id: str) -> str:
        session_id = str(uuid.uuid4())
        meta = {
            "session_id": session_id,
            "project_id": project_id,
            "user_id": user_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        await self._redis.setex(
            f"session:{session_id}:meta",
            86400,          # 24h TTL
            json.dumps(meta),
        )
        logger.info("Created session %s for project %s", session_id, project_id)
        return session_id

    async def get_session_meta(self, session_id: str) -> dict | None:
        raw = await self._redis.get(f"session:{session_id}:meta")
        return json.loads(raw) if raw else None

    async def validate_session(self, session_id: str, user_id: str) -> bool:
        meta = await self.get_session_meta(session_id)
        if not meta:
            return False
        return meta.get("user_id") == user_id

    # ── History ──────────────────────────────────────────────────────────────

    async def add_turn(self, session_id: str, role: str, content: str):
        key = f"session:{session_id}:history"
        turn = json.dumps({
            "role": role,
            "content": content,
            "ts": datetime.now(timezone.utc).isoformat(),
        })
        pipe = self._redis.pipeline()
        pipe.rpush(key, turn)
        pipe.ltrim(key, -MAX_HISTORY, -1)   # keep only last N turns
        pipe.expire(key, 86400)
        await pipe.execute()

    async def get_history(self, session_id: str) -> list[dict]:
        key = f"session:{session_id}:history"
        raw_turns = await self._redis.lrange(key, 0, -1)
        return [json.loads(t) for t in raw_turns]

    async def clear_history(self, session_id: str):
        await self._redis.delete(f"session:{session_id}:history")
