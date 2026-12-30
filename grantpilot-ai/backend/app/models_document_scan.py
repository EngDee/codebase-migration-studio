"""Durable malware scan job records (S1-02 / A1 / F-03). Imported by models package for metadata."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class DocumentScanJob(Base):
    """Mutable queue row for a document content_hash + policy identity.

    Authoritative outcomes are fenced by lease_token; attempt history is
    append-only in DocumentScanAttempt.
    """

    __tablename__ = "document_scan_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            name="fk_document_scan_jobs_doc_org",
        ),
        UniqueConstraint("id", "organisation_id", name="uq_document_scan_jobs_id_org"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id"), nullable=False, index=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", server_default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    scanner_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scanner_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    signature_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    policy_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    leased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DocumentScanAttempt(Base):
    """Append-only claim/outcome record for a scan job generation.

    F-03: job_id must reference a scan job in the same organisation.
    """

    __tablename__ = "document_scan_attempts"
    __table_args__ = (
        UniqueConstraint("job_id", "attempt_number", name="uq_scan_attempt_number"),
        ForeignKeyConstraint(
            ["job_id", "organisation_id"],
            ["document_scan_jobs.id", "document_scan_jobs.organisation_id"],
            name="fk_document_scan_attempts_job_org",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    job_id: Mapped[str] = mapped_column(String(36), ForeignKey("document_scan_jobs.id"), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    worker_lease: Mapped[str | None] = mapped_column(String(64), nullable=True)
    leased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    scanner_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scanner_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    signature_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
