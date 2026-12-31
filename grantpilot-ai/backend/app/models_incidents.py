"""Durable post-submission trust incidents (A1 Workstream F / F-03)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class PostSubmissionIncident(Base):
    """Tenant-scoped ledger when trust is revoked after application submission.

    F-03: application and document must belong to the same organisation as the
    incident. application_version_id is optional; when set it must reference a
    version of the same application within the same organisation.
    """

    __tablename__ = "post_submission_incidents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "organisation_id"],
            ["applications.id", "applications.organisation_id"],
            name="fk_post_submission_incidents_app_org",
        ),
        ForeignKeyConstraint(
            ["document_id", "organisation_id"],
            ["documents.id", "documents.organisation_id"],
            name="fk_post_submission_incidents_doc_org",
        ),
        ForeignKeyConstraint(
            ["application_version_id", "application_id", "organisation_id"],
            [
                "application_versions.id",
                "application_versions.application_id",
                "application_versions.organisation_id",
            ],
            name="fk_post_submission_incidents_version_app_org",
        ),
        Index(
            "ix_post_submission_incidents_app_org",
            "application_id",
            "organisation_id",
        ),
        Index(
            "ix_post_submission_incidents_doc_org",
            "document_id",
            "organisation_id",
        ),
        Index(
            "ix_post_submission_incidents_version_app_org",
            "application_version_id",
            "application_id",
            "organisation_id",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organisation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organisations.id"), nullable=False, index=True
    )
    application_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("applications.id"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id"), nullable=False, index=True
    )
    application_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="open", server_default="open", index=True
    )
    revocation_reason: Mapped[str] = mapped_column(String(255), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
