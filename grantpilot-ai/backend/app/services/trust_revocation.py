"""A1: document trust revocation and pending-approval invalidation.

Revoking trust on a document must prevent continued consumption and must
not leave pending human approvals actionable when the frozen package still
references that document.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Application,
    ApplicationDocument,
    ApplicationVersion,
    ApplicationVersionDocument,
    ApprovalToken,
    Document,
)


async def revoke_document_trust(
    db: AsyncSession,
    *,
    document: Document,
    reason: str,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    """Mark document untrusted and invalidate dependent pending approvals.

    Returns a summary of applications and tokens affected. Idempotent when
    the document is already revoked (still re-scans pending approvals).
    """
    now = datetime.now(timezone.utc)
    reason_s = (reason or "trust_revoked").strip()[:255] or "trust_revoked"

    document.trust_revoked_at = now
    document.trust_revoke_reason = reason_s
    # Fail-closed consumption: pending_scan semantics for gates that only
    # look at scan_status; require_document_available also checks trust_revoked_at.
    if document.scan_status != "quarantined":
        document.scan_status = "pending_scan"

    org_id = document.organisation_id
    doc_id = document.id

    # Applications that currently associate this document.
    app_ids_assoc = set(
        (
            await db.execute(
                select(ApplicationDocument.application_id).where(
                    ApplicationDocument.document_id == doc_id,
                    ApplicationDocument.organisation_id == org_id,
                )
            )
        ).scalars().all()
    )

    # Applications whose frozen versions still list this document.
    version_app_ids = set(
        (
            await db.execute(
                select(ApplicationVersion.application_id)
                .join(
                    ApplicationVersionDocument,
                    ApplicationVersionDocument.version_id == ApplicationVersion.id,
                )
                .where(
                    ApplicationVersionDocument.document_id == doc_id,
                    ApplicationVersion.organisation_id == org_id,
                )
            )
        ).scalars().all()
    )

    affected_app_ids = sorted(app_ids_assoc | version_app_ids)
    apps_to_draft: list[str] = []
    tokens_revoked = 0

    for app_id in affected_app_ids:
        app = await db.get(Application, app_id)
        if not app or app.organisation_id != org_id:
            continue

        # Never rewrite submitted applications; founder must handle offline.
        if app.status == "submitted":
            continue

        # Revoke any non-terminal tokens tied to this application.
        upd = await db.execute(
            update(ApprovalToken)
            .where(
                ApprovalToken.application_id == app_id,
                ApprovalToken.organisation_id == org_id,
                ApprovalToken.status.in_(["pending", "approved"]),
            )
            .values(
                status="revoked",
                decided_at=now,
                decided_by=actor_user_id,
            )
        )
        tokens_revoked += int(upd.rowcount or 0)

        if app.status in ("pending_approval", "approved"):
            app.status = "draft"
            apps_to_draft.append(app_id)

    await db.flush()
    return {
        "document_id": doc_id,
        "organisation_id": org_id,
        "reason": reason_s,
        "trust_revoked_at": now.isoformat(),
        "applications_returned_to_draft": apps_to_draft,
        "approval_tokens_revoked": tokens_revoked,
        "associated_application_ids": affected_app_ids,
    }
