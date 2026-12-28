import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Organisation(Base):
    __tablename__ = "organisations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    memberships: Mapped[list["Membership"]] = relationship(back_populates="organisation")
    profile: Mapped["StartupProfile | None"] = relationship(back_populates="organisation", uselist=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    memberships: Mapped[list["Membership"]] = relationship(back_populates="user")


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "organisation_id", name="uq_membership"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    organisation_id: Mapped[str] = mapped_column(String(36), ForeignKey("organisations.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="founder")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", server_default="active")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship(back_populates="memberships")
    organisation: Mapped["Organisation"] = relationship(back_populates="memberships")


class AuthSession(Base):
    """Server-side opaque browser session — store only token_hash, never the raw secret."""

    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rotated_from_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class StartupProfile(Base):
    __tablename__ = "startup_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), unique=True, nullable=False, index=True
    )
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(100), nullable=True)
    stage: Mapped[str | None] = mapped_column(String(100), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    organisation: Mapped["Organisation"] = relationship(back_populates="profile")


class FundingSource(Base):
    __tablename__ = "funding_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    official_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    path_prefix: Mapped[str] = mapped_column(String(512), default="/")
    country_codes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    geographic_coverage: Mapped[str | None] = mapped_column(String(255), nullable=True)
    categories: Mapped[str | None] = mapped_column(String(512), nullable=True)
    access_method: Mapped[str] = mapped_column(String(64), default="https_get")
    access_rules: Mapped[str | None] = mapped_column(Text, nullable=True)
    scan_frequency_hours: Mapped[int] = mapped_column(Integer, default=24)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_successful_scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_verification_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reliability_score: Mapped[float] = mapped_column(Float, default=0.5)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FundingOpportunity(Base):
    __tablename__ = "funding_opportunities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    funder: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    opportunity_type: Mapped[str] = mapped_column(String(64), default="grant")
    record_type: Mapped[str] = mapped_column(String(64), default="other", server_default="other")
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified")
    source_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("funding_sources.id"), nullable=True)
    application_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    countries: Mapped[str | None] = mapped_column(String(512), nullable=True)
    sectors: Mapped[str | None] = mapped_column(String(512), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    amount_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amount_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eligibility_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="active")
    verified_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ScanRun(Base):
    __tablename__ = "scan_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    region: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sources_scanned: Mapped[int] = mapped_column(Integer, default=0)
    sources_ok: Mapped[int] = mapped_column(Integer, default=0)
    sources_failed: Mapped[int] = mapped_column(Integer, default=0)
    opportunities_created: Mapped[int] = mapped_column(Integer, default=0)
    opportunities_updated: Mapped[int] = mapped_column(Integer, default=0)
    opportunities_skipped: Mapped[int] = mapped_column(Integer, default=0)
    triggered_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    detail_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="running")


class SavedOpportunity(Base):
    __tablename__ = "saved_opportunities"
    __table_args__ = (
        UniqueConstraint("organisation_id", "opportunity_id", name="uq_saved_opportunity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(String(36), ForeignKey("organisations.id"), nullable=False, index=True)
    opportunity_id: Mapped[str] = mapped_column(String(36), ForeignKey("funding_opportunities.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(64), default="saved")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("id", "organisation_id", name="uq_documents_id_org"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(String(36), ForeignKey("organisations.id"), nullable=False, index=True)
    uploaded_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    category: Mapped[str] = mapped_column(String(64), default="other")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # S1-03: pending_scan | available | quarantined
    scan_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="available", server_default="available", index=True
    )
    scan_result: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Hash of the bytes the scan decision was made against (must match content_hash)
    scan_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    trust_revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    trust_revoke_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    trust_revoked_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # A1 trust resolution (does not clear original revocation event)
    trust_resolution_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    trust_resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    trust_resolved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    trust_resolution_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    trust_resolution_policy_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    trust_resolution_scan_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    trust_resolution_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocumentFact(Base):
    """Candidate fact extracted from evidence; important keys need founder confirmation."""

    __tablename__ = "document_facts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            name="fk_document_facts_doc_org",
        ),
        UniqueConstraint("id", "organisation_id", name="uq_document_facts_id_org"),
        UniqueConstraint("id", "document_id", "organisation_id", name="uq_document_facts_id_doc_org"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id"), nullable=False, index=True
    )
    fact_key: Mapped[str] = mapped_column(String(128), nullable=False)
    fact_value: Mapped[str] = mapped_column(Text, nullable=False)
    page_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    status: Mapped[str] = mapped_column(String(32), default="pending", server_default="pending")
    confirmed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    extractor_version: Mapped[str] = mapped_column(String(32), default="text-v1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("organisation_id", "opportunity_id", name="uq_application_org_opp"),
        UniqueConstraint("id", "organisation_id", name="uq_applications_id_org"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(String(36), ForeignKey("organisations.id"), nullable=False, index=True)
    opportunity_id: Mapped[str] = mapped_column(String(36), ForeignKey("funding_opportunities.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="discovered")
    eligibility_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    submission_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    submission_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ApplicationDocument(Base):
    """Explicit application ↔ document association for freeze manifests (R2)."""

    __tablename__ = "application_documents"
    __table_args__ = (
        UniqueConstraint("application_id", "document_id", name="uq_application_document"),
        ForeignKeyConstraint(
            ["application_id", "organisation_id"],
            ["applications.id", "applications.organisation_id"],
            name="fk_application_documents_app_org",
        ),
        ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            name="fk_application_documents_doc_org",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    application_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("applications.id"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(64), nullable=False, default="other")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ApplicationVersion(Base):
    """Immutable frozen application package — snapshots + package_hash."""

    __tablename__ = "application_versions"
    __table_args__ = (
        UniqueConstraint("application_id", "version_number", name="uq_application_version_number"),
        UniqueConstraint("id", "organisation_id", name="uq_application_versions_id_org"),
        UniqueConstraint("id", "application_id", "organisation_id", name="uq_application_versions_id_app_org"),
        ForeignKeyConstraint(
            ["application_id", "organisation_id"],
            ["applications.id", "applications.organisation_id"],
            name="fk_application_versions_app_org",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    application_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("applications.id"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="frozen", server_default="frozen")
    package_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    opportunity_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    eligibility_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposal_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    budget_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    declarations_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    generator_meta_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    freeze_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ApplicationVersionDocument(Base):
    """Frozen reference to a document (and its content_hash) within a version."""

    __tablename__ = "application_version_documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["version_id", "organisation_id"],
            ["application_versions.id", "application_versions.organisation_id"],
            name="fk_avd_version_org",
        ),
        ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            name="fk_avd_document_org",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("application_versions.id"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id"), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(String(64), nullable=False, default="other")


class ApplicationVersionFact(Base):
    """Frozen confirmed fact values copied at freeze time."""

    __tablename__ = "application_version_facts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["version_id", "organisation_id"],
            ["application_versions.id", "application_versions.organisation_id"],
            name="fk_avf_version_org",
        ),
        ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            name="fk_avf_document_org",
        ),
        ForeignKeyConstraint(
            ["document_fact_id", "document_id", "organisation_id"],
            ["document_facts.id", "document_facts.document_id", "document_facts.organisation_id"],
            name="fk_avf_document_fact_doc_org",
        ),
        CheckConstraint(
            "(document_fact_id IS NULL AND document_id IS NULL) "
            "OR (document_fact_id IS NOT NULL AND document_id IS NOT NULL)",
            name="ck_avf_fact_provenance_nullability",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("application_versions.id"), nullable=False, index=True
    )
    document_fact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    fact_key: Mapped[str] = mapped_column(String(128), nullable=False)
    fact_value: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    page_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)


class ApprovalToken(Base):
    __tablename__ = "approval_tokens"
    __table_args__ = (
        UniqueConstraint("id", "organisation_id", name="uq_approval_tokens_id_org"),
        ForeignKeyConstraint(
            ["application_id", "organisation_id"],
            ["applications.id", "applications.organisation_id"],
            name="fk_approval_tokens_app_org",
        ),
        ForeignKeyConstraint(
            ["application_version_id", "application_id", "organisation_id"],
            [
                "application_versions.id",
                "application_versions.application_id",
                "application_versions.organisation_id",
            ],
            name="fk_approval_tokens_version_app_org",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    application_id: Mapped[str] = mapped_column(String(36), ForeignKey("applications.id"), nullable=False, index=True)
    organisation_id: Mapped[str] = mapped_column(String(36), ForeignKey("organisations.id"), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, default="external_submit")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    requested_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    content_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message_preview_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    application_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("application_versions.id"), nullable=True
    )
    package_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EmailOutbox(Base):
    """Transactional outbox for funder emails — delivered only after provider confirmation."""

    __tablename__ = "email_outbox"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_email_outbox_idempotency"),
        ForeignKeyConstraint(
            ["application_id", "organisation_id"],
            ["applications.id", "applications.organisation_id"],
            name="fk_email_outbox_app_org",
        ),
        ForeignKeyConstraint(
            ["approval_token_id", "organisation_id"],
            ["approval_tokens.id", "approval_tokens.organisation_id"],
            name="fk_email_outbox_token_org",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    application_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("applications.id"), nullable=True
    )
    approval_token_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("approval_tokens.id"), nullable=True
    )
    to_addresses_json: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    reply_to: Mapped[str | None] = mapped_column(String(320), nullable=True)
    content_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaymentEvent(Base):
    __tablename__ = "payment_events"
    __table_args__ = (
        UniqueConstraint("provider", "provider_event_id", name="uq_payment_provider_event"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    organisation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="received")
    amount_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_secret: Mapped[bool] = mapped_column(default=False)
    category: Mapped[str] = mapped_column(String(64), default="general")
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


from app.models_incidents import PostSubmissionIncident  # noqa: E402, F401
