from datetime import datetime
from pydantic import BaseModel, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str | None = None
    organisation_name: str = Field(min_length=1, max_length=255)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    organisation_id: str | None = None


class OrgChoice(BaseModel):
    organisation_id: str
    name: str
    role: str


class SessionResponse(BaseModel):
    """Browser session established via HttpOnly cookie — no access_token field."""

    user_id: str
    organisation_id: str
    csrf_token: str = ""
    role: str = "founder"
    token_type: str = "session"


class SwitchOrgRequest(BaseModel):
    organisation_id: str


class StartupProfileIn(BaseModel):
    company_name: str = Field(min_length=1, max_length=255)
    country: str | None = None
    sector: str | None = None
    stage: str | None = None
    summary: str | None = None


class StartupProfileOut(StartupProfileIn):
    id: str
    organisation_id: str
    updated_at: datetime | None = None

    class Config:
        from_attributes = True


class OpportunityOut(BaseModel):
    id: str
    title: str
    funder: str | None = None
    source_url: str | None = None
    opportunity_type: str
    deadline: datetime | None = None
    summary: str | None = None
    verification_status: str

    class Config:
        from_attributes = True


class SavedOpportunityIn(BaseModel):
    opportunity_id: str
    status: str = "saved"
    notes: str | None = None


class SavedOpportunityOut(BaseModel):
    id: str
    organisation_id: str
    opportunity_id: str
    status: str
    notes: str | None = None
    created_at: datetime | None = None
    opportunity: OpportunityOut | None = None

    class Config:
        from_attributes = True


class DocumentOut(BaseModel):
    id: str
    organisation_id: str
    filename: str
    content_type: str | None = None
    category: str
    size_bytes: int
    content_hash: str | None = None
    scan_status: str = "available"
    scan_result: str | None = None
    scanned_at: datetime | None = None
    created_at: datetime | None = None

    class Config:
        from_attributes = True


class DocumentFactOut(BaseModel):
    id: str
    organisation_id: str
    document_id: str
    fact_key: str
    fact_value: str
    page_ref: str | None = None
    excerpt: str | None = None
    confidence: float
    status: str
    confirmed_by: str | None = None
    confirmed_at: datetime | None = None
    extractor_version: str
    created_at: datetime | None = None

    class Config:
        from_attributes = True


class ApplicationVersionOut(BaseModel):
    id: str
    organisation_id: str
    application_id: str
    version_number: int
    status: str
    package_hash: str
    freeze_note: str | None = None
    created_by: str | None = None
    created_at: datetime | None = None
    frozen_at: datetime | None = None

    class Config:
        from_attributes = True


class ApplicationVersionDetailOut(ApplicationVersionOut):
    opportunity_snapshot_json: str | None = None
    eligibility_snapshot_json: str | None = None
    proposal_snapshot_json: str | None = None
    quality_snapshot_json: str | None = None
    budget_snapshot_json: str | None = None
    declarations_json: str | None = None
    generator_meta_json: str | None = None

    class Config:
        from_attributes = True


class FreezeVersionIn(BaseModel):
    """Freeze the complete saved application evidence set.

    document_ids is rejected when provided — callers must save associations via
    PUT /applications/{id}/documents first.
    """

    freeze_note: str | None = Field(default=None, max_length=500)
    declarations: dict | None = None
    document_ids: list[str] | None = Field(
        default=None,
        description="Deprecated: rejected. Save associations before freeze.",
    )

    @field_validator("document_ids")
    @classmethod
    def _reject_document_ids(cls, v: list[str] | None) -> list[str] | None:
        if v is not None:
            raise ValueError(
                "document_ids is not accepted on freeze; "
                "save the complete evidence selection via PUT /applications/{id}/documents first"
            )
        return v
