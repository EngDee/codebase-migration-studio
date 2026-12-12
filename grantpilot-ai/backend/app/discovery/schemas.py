"""Structured extraction schema for Grant Hunter — no free-form invention."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


InstrumentType = Literal["grant", "loan", "equity", "prize", "other"]


class ExtractedOpportunity(BaseModel):
    """Fields must be grounded in source text; use null when not stated."""

    title: str = Field(min_length=1, max_length=500)
    funder: str | None = None
    source_url: str
    opportunity_type: InstrumentType = "grant"
    deadline: datetime | None = None
    summary: str | None = Field(
        default=None,
        description="Short paraphrase only of stated facts; never invent amounts or eligibility.",
    )
    evidence_quotes: list[str] = Field(
        default_factory=list,
        description="Short verbatim snippets from the source that support the fields above.",
    )
    insufficient_source: bool = False
    insufficiency_reason: str | None = None


class DiscoveryBatchResult(BaseModel):
    source_id: str
    opportunities: list[ExtractedOpportunity]
    skipped: int = 0
    errors: list[str] = Field(default_factory=list)
