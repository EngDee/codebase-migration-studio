from typing import Literal

from pydantic import BaseModel, Field


class ProfileSnapshot(BaseModel):
    company_name: str
    country: str | None = None
    sector: str | None = None
    stage: str | None = None
    summary: str | None = None


class OpportunitySnapshot(BaseModel):
    id: str
    title: str
    funder: str | None = None
    opportunity_type: str = "grant"
    summary: str | None = None
    source_url: str | None = None
    verification_status: str = "unverified"
    countries: str | None = None
    sectors: str | None = None
    eligibility_text: str | None = None


class DocumentSnapshot(BaseModel):
    filename: str
    category: str = "other"


class EvidenceRef(BaseModel):
    """Traceable pointer to a confirmed fact or source field."""

    kind: Literal["document_fact", "profile", "opportunity"] = "document_fact"
    evidence_id: str | None = Field(
        default=None,
        description="Stable id for the evidence row (e.g. document_facts.id)",
    )
    document_id: str | None = None
    fact_key: str | None = None
    fact_value: str | None = None
    page_ref: str | None = None
    page_ref_approximate: bool | None = None
    excerpt: str | None = None
    confirmed_by: str | None = None


class EligibilityCriterion(BaseModel):
    id: str
    label: str
    status: Literal["matched", "unmatched", "unknown"]
    profile_citation: str | None = None
    opportunity_citation: str | None = None
    note: str | None = None


class EligibilityResult(BaseModel):
    opportunity_id: str
    instrument_type: str
    overall_status: Literal["strong_fit", "partial_fit", "weak_fit", "insufficient_data"]
    score: int = Field(ge=0, le=100)
    criteria: list[EligibilityCriterion]
    warnings: list[str] = Field(default_factory=list)
    match_score: float | None = Field(
        default=None,
        description="Optional 0–1 score from matching service (profile fit, not formal eligibility)",
    )
    match_band: str | None = None
    match_gaps: list[str] = Field(default_factory=list)
    agent: str = "eligibility_analyst"
    mode: str = "deterministic"


class ProposalSection(BaseModel):
    heading: str
    body: str
    sources_used: list[Literal["profile", "opportunity", "document"]]
    gaps: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRef] = Field(default_factory=list)


class GenerationMeta(BaseModel):
    """Non-sensitive observability for proposal generation (no keys, no document bodies)."""

    provider_host: str | None = None
    model: str | None = None
    latency_ms: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: float | None = None
    fallback_reason: str | None = None
    http_status: int | None = None
    # R3-B: bind mutable draft to application evidence selection
    evidence_selection_fingerprint: str | None = None
    selected_document_ids: list[str] | None = None


class ProposalDraft(BaseModel):
    opportunity_id: str
    title: str
    sections: list[ProposalSection]
    gaps_summary: list[str] = Field(default_factory=list)
    instrument_type: str
    agent: str = "proposal_writer"
    mode: str = "deterministic"
    evidence_used: list[EvidenceRef] = Field(default_factory=list)
    generation_meta: GenerationMeta | None = None


class QualityFlag(BaseModel):
    severity: Literal["low", "medium", "high"]
    code: str
    message: str
    excerpt: str | None = None


class QualityReview(BaseModel):
    opportunity_id: str
    approved_for_pending: bool
    risk_level: Literal["low", "medium", "high"]
    flags: list[QualityFlag] = Field(default_factory=list)
    agent: str = "quality_officer"
    mode: str = "deterministic"
