"""
MCP Diagram Client — calls the mcp-diagram server's REST /render endpoint.

Uses httpx for async HTTP. A single shared AsyncClient is reused across
requests (connection pooling) — created on first use, closed on shutdown.

The REST endpoint is used (not the MCP JSON-RPC protocol) because:
  - httpx is already a project dependency
  - No MCP SDK Python version pinning needed
  - Easier to test and debug
  - Full MCP protocol is still available on POST /mcp for future tool use

Errors are always returned as RenderResult(success=False) — never raised —
so rendering failures never break the chat response.
"""

import logging
import os
from dataclasses import dataclass
from typing import Literal, Optional

import httpx

logger = logging.getLogger(__name__)

MCP_DIAGRAM_URL    = os.getenv("MCP_DIAGRAM_URL", "http://mcp-diagram:3001")
RENDER_TIMEOUT     = float(os.getenv("MCP_RENDER_TIMEOUT", "30"))   # seconds
CONNECT_TIMEOUT    = 5.0


@dataclass
class RenderResult:
    success:  bool
    content:  Optional[str]   # SVG string or base64 PNG
    format:   str             # "svg" or "png"
    diagram_type: str         # "mermaid" | "plantuml" | "graphviz"
    error:    Optional[str]   # set if success=False


class MCPDiagramClient:
    """
    Async HTTP client for the MCP diagram server.
    One instance per application, shared via dependency injection.
    """

    def __init__(self, base_url: str = MCP_DIAGRAM_URL):
        self.base_url = base_url.rstrip("/")
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(
                    connect=CONNECT_TIMEOUT,
                    read=RENDER_TIMEOUT,
                    write=10.0,
                    pool=5.0,
                ),
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    # ── Public API ────────────────────────────────────────────────────────────

    async def render(
        self,
        code: str,
        diagram_type: Literal["mermaid", "plantuml", "graphviz"],
        fmt: Literal["svg", "png"] = "svg",
    ) -> RenderResult:
        """
        Send diagram code to the MCP server for rendering.
        Returns RenderResult — never raises.
        """
        try:
            client = await self._get_client()
            resp   = await client.post(
                "/render",
                json={"type": diagram_type, "code": code, "format": fmt},
            )
            resp.raise_for_status()
            data = resp.json()

            return RenderResult(
                success=data.get("success", False),
                content=data.get("content"),
                format=data.get("format", fmt),
                diagram_type=diagram_type,
                error=data.get("error"),
            )

        except httpx.ConnectError:
            logger.warning(
                "MCP diagram server unreachable at %s — falling back to client-side render",
                self.base_url,
            )
            return RenderResult(
                success=False, content=None, format=fmt,
                diagram_type=diagram_type,
                error=f"MCP server unreachable: {self.base_url}",
            )
        except Exception as exc:
            logger.error("MCPDiagramClient.render error: %s", exc, exc_info=True)
            return RenderResult(
                success=False, content=None, format=fmt,
                diagram_type=diagram_type, error=str(exc),
            )

    async def is_available(self) -> bool:
        """Quick health check. Returns False if the server is unreachable."""
        try:
            client = await self._get_client()
            resp   = await client.get("/health", timeout=CONNECT_TIMEOUT)
            return resp.status_code == 200
        except Exception:
            return False
