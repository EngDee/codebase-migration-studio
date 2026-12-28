"""A1: document trust revocation and approval invalidation.

First revocation timestamp and reason are immutable. Re-entry only reconciles
outstanding pending/approved tokens and non-submitted application states.
Submitted applications keep status; their non-consumed tokens are still revoked
and a post-submission incident is reported for founder review.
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
    """Mark document untrusted and invalidate dependent approvals.

    Concurrency: callers should hold the document row under FOR UPDATE when
    loaded from an admin path. This function treats first-write of
    trust_revoked_at as authoritative and never rewrites it.
    """
    now = datetime.now(timezone.utc)
    reason_s = (reason or "").strip()[:255]
    if not reason_s:
        raise ValueError("revocation reason is required")

    first_revocation = document.trust_revoked_at is None
    if first_revocation:
        document.trust_revoked_at = now
        document.trust_revoke_reason = reason_s
        if document.scan_status != "quarantined":
            document.scan_status = "pending_scan"
        effective_reason = reason_s
        effective_at = now
    else:
        # Immutable first event; still reconcile outstanding approvals.
        effective_reason = document.trust_revoke_reason or reason_s
        effective_at = document.trust_revoked_at

    org_id = document.organisation_id
    doc_id = document.id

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
    post_submit_incidents: list[str] = []
    tokens_revoked = 0

    for app_id in affected_app_ids:
        locked = await db.execute(
            select(Application)
            .where(
                Application.id == app_id,
                Application.organisation_id == org_id,
            )
            .with_for_update()
        )
        app = locked.scalar_one_or_none()
        if not app:
            continue

        # Always revoke non-terminal tokens (including submitted apps).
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

        if app.status == "submitted":
            post_submit_incidents.append(app_id)
            continue

        if app.status in ("pending_approval", "approved"):
            app.status = "draft"
            apps_to_draft.append(app_id)

    await db.flush()
    return {
        "document_id": doc_id,
        "organisation_id": org_id,
        "reason": effective_reason,
        "trust_revoked_at": effective_at.isoformat() if effective_at else None,
        "first_revocation": first_revocation,
        "applications_returned_to_draft": apps_to_draft,
        "approval_tokens_revoked": tokens_revoked,
        "post_submission_incidents": post_submit_incidents,
        "associated_application_ids": affected_app_ids,
        "actor_user_id": actor_user_id,
    }
