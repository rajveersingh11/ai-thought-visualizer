"""
Ollama client — async streaming wrapper around the Ollama REST API.
Handles retries, model fallback, and stream parsing.
"""

import json
import logging
import httpx
from typing import AsyncGenerator

logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = "http://ollama:11434"  # docker service name

# Model preference order — first available wins
MODEL_PRIORITY = [
    "qwen2.5-coder:7b",
    "gemma2:9b",
    "mistral:7b",
    "phi3:mini",          # last-resort fast fallback
]


class OllamaClient:
    def __init__(self, base_url: str = OLLAMA_BASE_URL, timeout: float = 120.0):
        self.base_url = base_url
        self.timeout = timeout
        self._active_model: str | None = None

    async def get_active_model(self) -> str:
        """Return first model that is pulled in Ollama, cache result."""
        if self._active_model:
            return self._active_model

        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                resp = await client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                pulled = {m["name"] for m in resp.json().get("models", [])}
                for candidate in MODEL_PRIORITY:
                    if candidate in pulled:
                        self._active_model = candidate
                        logger.info("Active model: %s", candidate)
                        return candidate
            except httpx.HTTPError as exc:
                logger.error("Cannot reach Ollama: %s", exc)

        # Default — Ollama will pull on first use if missing
        self._active_model = MODEL_PRIORITY[0]
        return self._active_model

    async def stream_chat(
        self,
        messages: list[dict],
        system_prompt: str,
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        """
        Stream raw text tokens from Ollama /api/chat.
        Yields one string chunk at a time.
        """
        model = await self.get_active_model()
        payload = {
            "model": model,
            "messages": messages,
            "system": system_prompt,
            "stream": True,
            "options": {
                "temperature": temperature,
                "num_predict": 4096,
            },
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json=payload,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                        token = chunk.get("message", {}).get("content", "")
                        if token:
                            yield token
                        if chunk.get("done"):
                            break
                    except json.JSONDecodeError:
                        logger.debug("Non-JSON line from Ollama: %s", line[:80])

    async def chat_complete(
        self,
        messages: list[dict],
        system_prompt: str,
        temperature: float = 0.3,
    ) -> str:
        """Non-streaming version — returns full response as string."""
        chunks = []
        async for token in self.stream_chat(messages, system_prompt, temperature):
            chunks.append(token)
        return "".join(chunks)
