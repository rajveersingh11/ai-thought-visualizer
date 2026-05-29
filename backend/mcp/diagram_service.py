"""
DiagramService — high-level service for rendering and persisting diagrams.

Flow per diagram:
  1. Call MCPDiagramClient.render(code, type)
  2. If successful: save SVG to disk at /data/exports/diagrams/{project_id}/{uuid}.svg
  3. Attach rendered_url to the diagram (served via FastAPI StaticFiles)
  4. If failed: leave rendered_url empty (frontend falls back to client-side render)

Storage layout:
  /data/exports/diagrams/
    {project_id}/
      {uuid}.svg
      {uuid}.svg
      ...

The rendered_url is an absolute path relative to the API:
  /diagrams/{project_id}/{uuid}.svg

Path traversal is prevented by asserting the resolved path starts with
the allowed export root.
"""

import logging
import os
import uuid
from dataclasses import dataclass
from typing import Optional

from backend.core.prompt_guard import sanitise_path
from backend.mcp.client import MCPDiagramClient
from backend.llm.output_parser import Diagram

logger = logging.getLogger(__name__)

DIAGRAMS_ROOT = os.getenv("DIAGRAMS_ROOT", "/data/exports/diagrams")
MAX_CONCURRENT = 3   # limit parallel renders to avoid overloading the MCP server


@dataclass
class RenderedDiagram:
    """Diagram with optional server-rendered URL attached."""
    type:         str
    title:        str
    code:         str
    rendered_url: Optional[str] = None   # set if server-side render succeeded
    render_error: Optional[str] = None   # set if render failed (for logging)


class DiagramService:
    """
    Orchestrates rendering of all diagrams in a parsed LLM response.
    One instance per application, injected into PipelineRunner.
    """

    def __init__(self, client: MCPDiagramClient, diagrams_root: str = DIAGRAMS_ROOT):
        self.client       = client
        self.diagrams_root = diagrams_root
        self._available: Optional[bool] = None   # cached health state

    async def render_all(
        self,
        diagrams: list[Diagram],
        project_id: str,
    ) -> list[RenderedDiagram]:
        """
        Render all diagrams for a response.
        Returns a list of RenderedDiagram objects.
        Runs renders concurrently (up to MAX_CONCURRENT).
        """
        import asyncio

        # Check server availability once per call (cached per service instance)
        if self._available is None:
            self._available = await self.client.is_available()
            if not self._available:
                logger.warning(
                    "MCP diagram server unavailable — all diagrams will use client-side render"
                )

        sem = asyncio.Semaphore(MAX_CONCURRENT)

        async def render_one(diagram: Diagram) -> RenderedDiagram:
            async with sem:
                return await self._render_single(diagram, project_id)

        tasks   = [render_one(d) for d in diagrams]
        results = await asyncio.gather(*tasks, return_exceptions=False)
        return list(results)

    async def _render_single(
        self,
        diagram: Diagram,
        project_id: str,
    ) -> RenderedDiagram:
        """Render one diagram and save to disk. Returns RenderedDiagram."""
        result = RenderedDiagram(
            type=diagram.type,
            title=diagram.title,
            code=diagram.code,
        )

        if not self._available:
            return result

        # Map LLM diagram types to renderer types
        renderer_type = _map_type(diagram.type)
        if renderer_type is None:
            logger.debug("No server renderer for type '%s' — skipping", diagram.type)
            return result

        render_result = await self.client.render(
            code=diagram.code,
            diagram_type=renderer_type,
            fmt="svg",
        )

        if not render_result.success or not render_result.content:
            result.render_error = render_result.error
            logger.warning(
                "Render failed for '%s' diagram '%s': %s",
                diagram.type, diagram.title, render_result.error,
            )
            return result

        # Save SVG to disk
        try:
            rendered_url = await self._save_svg(
                svg_content=render_result.content,
                project_id=project_id,
            )
            result.rendered_url = rendered_url
            logger.info(
                "Rendered '%s' → %s", diagram.title, rendered_url
            )
        except Exception as exc:
            result.render_error = str(exc)
            logger.error("Failed to save rendered SVG: %s", exc, exc_info=True)

        return result

    async def _save_svg(self, svg_content: str, project_id: str) -> str:
        """
        Write SVG to disk and return the URL path.
        Raises ValueError on path traversal attempt.
        """
        import asyncio
        import aiofiles  # type: ignore

        # Sanitise project_id to prevent path traversal
        safe_project_id = "".join(c for c in project_id if c.isalnum() or c in "-_")
        filename     = f"{uuid.uuid4()}.svg"
        project_dir  = os.path.join(self.diagrams_root, safe_project_id)

        # Path traversal check
        sanitise_path(
            os.path.join(safe_project_id, filename),
            self.diagrams_root,
        )

        # Create directory if needed (async to avoid blocking)
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: os.makedirs(project_dir, exist_ok=True)
        )

        filepath = os.path.join(project_dir, filename)

        async with aiofiles.open(filepath, "w", encoding="utf-8") as f:
            await f.write(svg_content)

        return f"/diagrams/{safe_project_id}/{filename}"


def _map_type(diagram_type: str) -> Optional[str]:
    """Map LLM output diagram types to MCP server renderer types."""
    mapping = {
        "mermaid":   "mermaid",
        "plantuml":  "plantuml",
        "graphviz":  "graphviz",
        "dot":       "graphviz",
    }
    return mapping.get(diagram_type.lower())
