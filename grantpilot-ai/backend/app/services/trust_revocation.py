"""A1: document trust revocation, resolution lifecycle, post-submission incidents.

TRUSTED → REVOKED → (REVALIDATION_PENDING via clean scan evidence) →
REVALIDATED / TRUST_RESTORED only after authorized resolution bound to
current content_hash + policy_version.

Original trust_revoked_at / trust_revoke_reason are immutable.
"""
from __future__ import annotations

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
    PostSubmissionIncident,
)
from app.timeutil import as_utc, utc_isoformat, utc_now
from app.services.upload_scan import DOCUMENT_TRUST_POLICY_VERSION


async def revoke_document_trust(
    db: AsyncSession,
    *,
    document: Document,
    reason: str,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    """Mark document untrusted and invalidate dependent approvals.

    First write of trust_revoked_at/reason is authoritative and never rewritten.
    """
    now = utc_now()
    reason_s = (reason or "").strip()[:255]
    if not reason_s:
        raise ValueError("revocation reason is required")

    first_revocation = document.trust_revoked_at is None
    if first_revocation:
        document.trust_revoked_at = now
        document.trust_revoke_reason = reason_s
        document.trust_revoked_by = actor_user_id
        # Clear any prior resolution — new revocation supersedes restoration.
        document.trust_resolution_status = None
        document.trust_resolved_at = None
        document.trust_resolved_by = None
        document.trust_resolution_content_hash = None
        document.trust_resolution_policy_version = None
        document.trust_resolution_scan_job_id = None
        if document.scan_status != "quarantined":
            document.scan_status = "pending_scan"
        effective_reason = reason_s
        effective_at = now
    else:
        effective_reason = document.trust_revoke_reason or reason_s
        effective_at = as_utc(document.trust_revoked_at) or now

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
    incidents_created = 0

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
            # Durable incident (idempotent on org+app+doc+open status)
            existing = (
                await db.execute(
                    select(PostSubmissionIncident).where(
                        PostSubmissionIncident.organisation_id == org_id,
                        PostSubmissionIncident.application_id == app_id,
                        PostSubmissionIncident.document_id == doc_id,
                        PostSubmissionIncident.status == "open",
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                # Best-effort version reference
                ver_id = (
                    await db.execute(
                        select(ApplicationVersion.id)
                        .where(
                            ApplicationVersion.application_id == app_id,
                            ApplicationVersion.organisation_id == org_id,
                        )
                        .order_by(ApplicationVersion.version_number.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                db.add(
                    PostSubmissionIncident(
                        organisation_id=org_id,
                        application_id=app_id,
                        document_id=doc_id,
                        application_version_id=ver_id,
                        status="open",
                        revocation_reason=effective_reason,
                        revoked_at=effective_at,
                        actor_user_id=actor_user_id,
                        detail=f"Document trust revoked after submission; reason={effective_reason}",
                    )
                )
                incidents_created += 1
            continue

        if app.status in ("pending_approval", "approved"):
            app.status = "draft"
            apps_to_draft.append(app_id)

    await db.flush()
    return {
        "document_id": doc_id,
        "organisation_id": org_id,
        "reason": effective_reason,
        "trust_revoked_at": utc_isoformat(effective_at),
        "first_revocation": first_revocation,
        "applications_returned_to_draft": apps_to_draft,
        "approval_tokens_revoked": tokens_revoked,
        "post_submission_incidents": post_submit_incidents,
        "incidents_created": incidents_created,
        "associated_application_ids": affected_app_ids,
        "actor_user_id": actor_user_id,
    }


async def resolve_document_trust(
    db: AsyncSession,
    *,
    document: Document,
    actor_user_id: str,
    scan_job_id: str | None,
    content_hash: str,
    policy_version: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Authorized restoration after revocation.

    Requires: prior revocation, matching content_hash, available+clean scan
    binding, and platform-admin actor (enforced at API). Clean scan alone is
    insufficient — this call is the explicit authorization gate.
    """
    if document.trust_revoked_at is None:
        raise ValueError("document is not revoked; nothing to resolve")
    if not content_hash or content_hash != (document.content_hash or ""):
        raise ValueError("resolution content_hash must match current document content_hash")
    if document.scan_status != "available":
        raise ValueError("document must have an available clean scan before resolution")
    if (document.scan_content_hash or "") != content_hash:
        raise ValueError("scan result is not bound to the resolution content_hash")

    policy = (policy_version or DOCUMENT_TRUST_POLICY_VERSION).strip()
    now = utc_now()
    document.trust_resolution_status = "restored"
    document.trust_resolved_at = now
    document.trust_resolved_by = actor_user_id
    document.trust_resolution_content_hash = content_hash
    document.trust_resolution_policy_version = policy
    document.trust_resolution_scan_job_id = scan_job_id
    document.trust_resolution_note = (note or "")[:500] or None
    await db.flush()
    return {
        "document_id": document.id,
        "organisation_id": document.organisation_id,
        "trust_resolution_status": "restored",
        "trust_resolved_at": utc_isoformat(now),
        "content_hash": content_hash,
        "policy_version": policy,
        "scan_job_id": scan_job_id,
        "actor_user_id": actor_user_id,
        # Original revocation remains immutable
        "trust_revoked_at": utc_isoformat(as_utc(document.trust_revoked_at)),
        "trust_revoke_reason": document.trust_revoke_reason,
    }
