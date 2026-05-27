"""
Output parser — extracts structured data from the LLM's JSON response.
Falls back gracefully when the model outputs imperfect JSON.
"""

import json
import re
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class Diagram:
    type: str        # "mermaid" | "plantuml"
    title: str
    code: str


@dataclass
class ParsedResponse:
    explanation: str = ""
    diagrams: list[Diagram] = field(default_factory=list)
    overview: str = ""
    components: str = ""
    data_flow: str = ""
    deployment: str = ""
    follow_up_suggestions: list[str] = field(default_factory=list)
    raw: str = ""
    parse_error: bool = False


def parse_llm_response(raw: str) -> ParsedResponse:
    """
    Parse the LLM JSON response into a structured object.
    Uses multiple fallback strategies so partial output still renders.
    """
    result = ParsedResponse(raw=raw)

    # Strategy 1: clean JSON parse
    cleaned = _strip_markdown_fences(raw)
    try:
        data = json.loads(cleaned)
        return _populate(result, data)
    except json.JSONDecodeError:
        pass

    # Strategy 2: extract first JSON object via regex
    match = re.search(r"\{[\s\S]+\}", cleaned)
    if match:
        try:
            data = json.loads(match.group())
            return _populate(result, data)
        except json.JSONDecodeError:
            pass

    # Strategy 3: best-effort extraction — just grab diagram code blocks
    logger.warning("Could not parse JSON from LLM response; falling back to block extraction")
    result.parse_error = True
    result.explanation = _extract_prose(raw)
    result.diagrams = _extract_diagram_blocks(raw)
    return result


def _populate(result: ParsedResponse, data: dict) -> ParsedResponse:
    result.explanation = data.get("explanation", "")
    
    for d in data.get("diagrams", []):
        result.diagrams.append(Diagram(
            type=d.get("type", "mermaid"),
            title=d.get("title", "Diagram"),
            code=d.get("code", ""),
        ))

    sections = data.get("sections", {})
    result.overview = sections.get("overview", "")
    result.components = sections.get("components", "")
    result.data_flow = sections.get("data_flow", "")
    result.deployment = sections.get("deployment", "")
    result.follow_up_suggestions = data.get("follow_up_suggestions", [])
    return result


def _strip_markdown_fences(text: str) -> str:
    """Remove ```json ... ``` wrappers."""
    return re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.MULTILINE).rstrip("`").strip()


def _extract_prose(text: str) -> str:
    """Return text with code blocks removed."""
    return re.sub(r"```[\s\S]*?```", "", text).strip()


def _extract_diagram_blocks(text: str) -> list[Diagram]:
    """Find fenced mermaid/plantuml blocks even in malformed output."""
    diagrams = []
    pattern = re.compile(r"```(mermaid|plantuml)\s*([\s\S]*?)```", re.IGNORECASE)
    for i, match in enumerate(pattern.finditer(text)):
        diagrams.append(Diagram(
            type=match.group(1).lower(),
            title=f"Diagram {i + 1}",
            code=match.group(2).strip(),
        ))
    return diagrams
