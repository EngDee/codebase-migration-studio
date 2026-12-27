"""Immutable source evidence versions (S1-04 / ADR-002 Decision 3).

Each retrieval or verification decision is a new row. Prior rows are never
updated in place. HTTP 200 alone is not verification.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class SourceEvidence(Base):
    """Append-only evidence version for a funding opportunity (global scope)."""

    __tablename__ = "source_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    opportunity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("funding_opportunities.id"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # Chain: this row supersedes a prior evidence version (never mutates it).
    supersedes_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("source_evidence.id"), nullable=True, index=True
    )

    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # Captured representation (truncated HTML/text; never claimed complete page archive).
    captured_representation: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_spans_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    extractor_version: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # pending | verified | rejected | needs_evidence | superseded
    verification_decision: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", server_default="pending", index=True
    )
    verified_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    checklist_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
