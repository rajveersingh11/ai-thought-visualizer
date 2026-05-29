from typing import Union
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # ── Server ────────────────────────────────────────────────────────────────
    ENVIRONMENT: str = "development"
    CORS_ORIGINS: Union[list[str], str] = ["http://localhost:3000"]
    JWT_SECRET: str = "change-me-in-production"

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, list[str]]) -> list[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",")]
        elif isinstance(v, (list, str)):
            return v
        raise ValueError(v)

    # ── Redis (Sessions) ──────────────────────────────────────────────────────
    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0

    @property
    def redis_url(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    # ── Ollama (LLM) ──────────────────────────────────────────────────────────
    OLLAMA_HOST: str = "ollama"
    OLLAMA_PORT: int = 11434

    @property
    def ollama_url(self) -> str:
        return f"http://{self.OLLAMA_HOST}:{self.OLLAMA_PORT}"

    # ── Qdrant (RAG) ──────────────────────────────────────────────────────────
    RAG_ENABLED: bool = True
    QDRANT_HOST: str = "qdrant"
    QDRANT_HTTP_PORT: int = 6333
    QDRANT_GRPC_PORT: int = 6334

    @property
    def qdrant_url(self) -> str:
        return f"http://{self.QDRANT_HOST}:{self.QDRANT_HTTP_PORT}"

    @property
    def qdrant_grpc_url(self) -> str:
        return f"http://{self.QDRANT_HOST}:{self.QDRANT_GRPC_PORT}"

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    RATE_LIMIT_REQUESTS: int = 60
    RATE_LIMIT_WINDOW: int = 60

    # ── MCP (Phase 3) ─────────────────────────────────────────────────────────
    MCP_ENABLED: bool = True
    MCP_DIAGRAM_URL: str = "http://mcp-diagram:3001"
    MCP_RENDER_TIMEOUT: int = 30
    DIAGRAMS_ROOT: str = "/data/exports/diagrams"


settings = Settings()
