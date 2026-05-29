from pydantic import BaseModel, Field
from typing import Literal, Optional


class ChatRequest(BaseModel):
    message:    str = Field(..., min_length=1, max_length=4000)
    session_id: str | None = None
    project_id: str = "default"
    stream:     bool = True


class DiagramOut(BaseModel):
    type:         Literal["mermaid", "plantuml", "graphviz", "dot"]
    title:        str
    code:         str
    rendered_url: Optional[str] = None   # set if MCP server render succeeded
    render_error: Optional[str] = None   # set if render failed (debug info)


class SectionsOut(BaseModel):
    overview:   str = ""
    components: str = ""
    data_flow:  str = ""
    deployment: str = ""


class ChatResponse(BaseModel):
    session_id:             str
    explanation:            str
    diagrams:               list[DiagramOut]
    sections:               SectionsOut
    follow_up_suggestions:  list[str]
    parse_error:            bool = False


class TokenRequest(BaseModel):
    user_id:     str
    project_ids: list[str] = Field(default_factory=list)


class TokenResponse(BaseModel):
    access_token: str
    token_type:   str = "bearer"
