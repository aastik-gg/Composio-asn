from typing import Literal, Optional
from pydantic import BaseModel, Field

AuthMethod = Literal["OAuth2", "API key", "Basic", "Token", "Other", "None"]
SelfServe = Literal["self_serve", "gated", "unknown"]
Verdict = Literal["ready_today", "partial", "blocked"]


class AppRecord(BaseModel):
    id: int
    name: str
    category: str
    hint: str

    one_liner: str = Field(description="What the app does, one line")
    auth_methods: list[AuthMethod] = Field(description="Auth scheme(s) the app's API supports")
    self_serve: SelfServe = Field(
        description="Can a developer get API credentials themselves for free/trial, or is it gated"
    )
    self_serve_notes: str = Field(
        default="", description="Why gated (paid plan / admin approval / contact-sales) or how self-serve works"
    )
    api_surface: str = Field(description="REST/GraphQL, roughly how broad the API surface is")
    has_existing_mcp: bool = Field(description="Does an MCP server or Composio toolkit already exist for this app")
    composio_toolkit_slug: Optional[str] = Field(default=None, description="Composio toolkit slug if one exists")
    buildability_verdict: Verdict = Field(description="Could this be an agent toolkit today")
    blocker: str = Field(default="", description="Main blocker if not ready_today")
    evidence_url: str = Field(description="Docs URL / article backing the answers")
    evidence_quote: str = Field(default="", description="Short quote from the evidence backing the auth/gating claim")
    confidence: float = Field(ge=0.0, le=1.0, description="Self-reported confidence in this record")
    notes: str = Field(default="", description="Anything else noteworthy: rate limits, webhooks, docs quality, etc.")
    source: Literal["composio_toolkit", "web_search", "unresolved"] = Field(
        description="Which research path produced this record"
    )


class ExtractedFields(BaseModel):
    """What the LLM fills in, given evidence. Merged with the known app/evidence
    fields (id, name, category, hint, evidence_url, composio_toolkit_slug, source)
    to build a full AppRecord — the model never re-states fields it was already given."""

    one_liner: str
    auth_methods: list[AuthMethod]
    self_serve: SelfServe
    self_serve_notes: str = ""
    api_surface: str
    has_existing_mcp: bool
    buildability_verdict: Verdict
    blocker: str = ""
    evidence_quote: str = ""
    confidence: float = Field(ge=0.0, le=1.0)
    notes: str = ""


class LogEntry(BaseModel):
    app_id: int
    app_name: str
    kind: Literal["composio_hit", "web_search_used", "low_confidence", "hard_failure"]
    detail: str
