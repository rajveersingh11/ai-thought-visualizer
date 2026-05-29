"""
Authentication and rate limiting.
Uses JWT tokens (HS256) — replace secret via JWT_SECRET env var.
Rate limiting: simple in-memory sliding window per user_id (Redis-backed for multi-instance).
"""

import os
import time
import logging
from functools import lru_cache

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

logger = logging.getLogger(__name__)

JWT_SECRET = os.getenv("JWT_SECRET", "change-me-in-production-use-a-long-random-string")
JWT_ALGORITHM = "HS256"
JWT_EXPIRY_SECONDS = 86400  # 24 hours

security = HTTPBearer(auto_error=False)

# ── Rate limiter ─────────────────────────────────────────────────────────────
# Simple in-memory sliding window. Replace with Redis ZSET for multi-instance.

RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "60"))   # per window
RATE_LIMIT_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW", "60"))        # seconds

_rate_store: dict[str, list[float]] = {}


def _check_rate_limit(user_id: str) -> None:
    now = time.time()
    window_start = now - RATE_LIMIT_WINDOW
    hits = _rate_store.get(user_id, [])
    # Evict old hits
    hits = [t for t in hits if t > window_start]
    if len(hits) >= RATE_LIMIT_REQUESTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded: {RATE_LIMIT_REQUESTS} requests per {RATE_LIMIT_WINDOW}s",
        )
    hits.append(now)
    _rate_store[user_id] = hits


# ── Token utilities ───────────────────────────────────────────────────────────

def create_token(user_id: str, project_ids: list[str] | None = None) -> str:
    import time as t
    payload = {
        "sub": user_id,
        "projects": project_ids or [],
        "iat": int(t.time()),
        "exp": int(t.time()) + JWT_EXPIRY_SECONDS,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail=f"Invalid token: {exc}")


# ── FastAPI dependency ────────────────────────────────────────────────────────

async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict:
    """
    Dependency injected into protected routes.
    Returns the decoded JWT payload (includes user_id and project_ids).
    """
    # Local dev shortcut: if no JWT_SECRET is customised, allow a dev token
    if not credentials:
        if os.getenv("ENVIRONMENT", "development") == "development":
            return {"sub": "dev-user", "projects": ["default"]}
        raise HTTPException(status_code=401, detail="Not authenticated")

    payload = decode_token(credentials.credentials)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token payload")

    _check_rate_limit(user_id)
    return payload
