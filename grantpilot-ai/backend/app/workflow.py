"""Application state machine + approval gates for external actions.

Stage 2A R4: approval tokens bind to immutable application_version_id + package_hash.
- Unbound legacy tokens rejected at decide and consume.
- Package hash recomputed from frozen version before decide.
- Evidence-object bytes verified against frozen content hashes at decide and consume.
- Consume requires exact version id + hash; no mutable Application draft fallback.
- Application.status='approved' alone does not authorize external actions for a version.
"""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application, ApplicationVersion, ApprovalToken
from app.services.application_versions import verify_version_hash
from app.services.evidence_object_integrity import verify_evidence_objects

TRANSITIONS: dict[str, set[str]] = {
    "discovered": {"eligibility", "rejected"},
    "eligibility": {"draft", "rejected"},
    "draft": {"pending_approval", "rejected"},
    "pending_approval": {"approved", "rejected", "draft"},
    "approved": {"submitted", "rejected"},
    "submitted": set(),
    "rejected": set(),
}

EXTERNAL_ACTIONS = frozenset({"external_submit", "send_funder_email"})


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def assert_transition(current: str, target: str) -> None:
    allowed = TRANSITIONS.get(current, set())
    if target not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid transition {current} → {target}",
        )


async def get_org_application(
    db: AsyncSession,
    application_id: str,
    organisation_id: str,
) -> Application:
    app = await db.get(Application, application_id)
    if not app or app.organisation_id != organisation_id:
        raise HTTPException(status_code=404, detail="Application not found")
    return app


async def create_or_get_application(
    db: AsyncSession,
    *,
    organisation_id: str,
    opportunity_id: str,
    user_id: str | None,
) -> Application:
    result = await db.execute(
        select(Application).where(
            Application.organisation_id == organisation_id,
            Application.opportunity_id == opportunity_id,
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        return existing
    app = Application(
        organisation_id=organisation_id,
        opportunity_id=opportunity_id,
        status="discovered",
        created_by=user_id,
    )
    db.add(app)
    await db.flush()
    return app


async def advance_application(db: AsyncSession, app: Application, target: str) -> Application:
    assert_transition(app.status, target)
    app.status = target
    return app


async def _require_version_binding(
    db: AsyncSession,
    *,
    organisation_id: str,
    application_id: str,
    application_version_id: str,
    package_hash: str,
) -> ApplicationVersion:
    """Load version and enforce id + hash match; no mutable-state fallback."""
    if not application_version_id or not package_hash:
        raise HTTPException(
            status_code=400,
            detail="application_version_id and package_hash are required for approval binding",
        )
    version = await db.get(ApplicationVersion, application_version_id)
    if (
        not version
        or version.organisation_id != organisation_id
        or version.application_id != application_id
    ):
        raise HTTPException(status_code=404, detail="Application version not found")
    if version.package_hash.lower() != package_hash.strip().lower():
        raise HTTPException(
            status_code=400,
            detail="package_hash does not match the frozen application version",
        )
    # Reject tampered frozen snapshot before binding a new token
    check = await verify_version_hash(
        db, version_id=version.id, organisation_id=organisation_id
    )
    if not check["matches"]:
        raise HTTPException(
            status_code=400,
            detail="Frozen package manifest hash verification failed; re-freeze required",
        )
    return version


async def _require_evidence_object_integrity(
    db: AsyncSession,
    *,
    version_id: str,
    organisation_id: str,
    status_code: int = 400,
) -> None:
    """Fail closed if any frozen evidence object is missing, unreadable, or modified.

    Distinct from package-manifest verification. Does not advance state or consume tokens.
    """
    objects = await verify_evidence_objects(
        db, version_id=version_id, organisation_id=organisation_id
    )
    if not objects.get("all_match", False):
        bad = [
            d
            for d in (objects.get("documents") or [])
            if not d.get("matches")
        ]
        detail_parts = [
            f"{d.get('filename') or d.get('document_id')}:{d.get('status')}"
            for d in bad
        ] or ["unknown mismatch"]
        raise HTTPException(
            status_code=status_code,
            detail=(
                "Evidence object integrity failed; "
                + "; ".join(detail_parts)
                + ". Re-freeze required after restoring matching objects."
            ),
        )


async def issue_approval_token(
    db: AsyncSession,
    *,
    application: Application,
    action: str,
    requested_by: str | None,
    ttl_hours: int = 72,
    content_digest: str | None = None,
    message_preview: dict[str, Any] | None = None,
    application_version_id: str | None = None,
    package_hash: str | None = None,
) -> ApprovalToken:
    if action not in EXTERNAL_ACTIONS and action != "approve_application":
        raise HTTPException(status_code=400, detail="Unknown approval action")
    if application.status not in ("draft", "pending_approval", "approved"):
        raise HTTPException(
            status_code=400,
            detail="Application must be in draft or pending_approval to request approval",
        )

    version = await _require_version_binding(
        db,
        organisation_id=application.organisation_id,
        application_id=application.id,
        application_version_id=application_version_id or "",
        package_hash=package_hash or "",
    )

    if application.status == "draft":
        assert_transition("draft", "pending_approval")
        application.status = "pending_approval"

    token = ApprovalToken(
        token=secrets.token_urlsafe(24),
        application_id=application.id,
        organisation_id=application.organisation_id,
        action=action,
        status="pending",
        requested_by=requested_by,
        content_digest=content_digest,
        message_preview_json=json.dumps(message_preview) if message_preview else None,
        application_version_id=version.id,
        package_hash=version.package_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=ttl_hours),
    )
    db.add(token)
    await db.flush()
    return token


async def decide_approval(
    db: AsyncSession,
    *,
    token_value: str,
    organisation_id: str,
    decide: str,
    decided_by: str | None,
) -> ApprovalToken:
    if decide not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decide must be approved or rejected")

    result = await db.execute(select(ApprovalToken).where(ApprovalToken.token == token_value))
    row = result.scalar_one_or_none()
    if not row or row.organisation_id != organisation_id:
        raise HTTPException(status_code=404, detail="Approval token not found")
    if row.status != "pending":
        raise HTTPException(status_code=400, detail=f"Token already {row.status}")

    expires = _as_utc(row.expires_at)
    if expires and expires < datetime.now(timezone.utc):
        row.status = "expired"
        raise HTTPException(status_code=400, detail="Approval token expired")

    # R4: reject unbound legacy tokens at decision time
    if not row.application_version_id or not row.package_hash:
        raise HTTPException(
            status_code=400,
            detail="Approval token is not bound to an application version; re-request approval",
        )

    version = await db.get(ApplicationVersion, row.application_version_id)
    if not version or version.organisation_id != organisation_id:
        raise HTTPException(status_code=400, detail="Bound application version missing")
    if version.package_hash.lower() != row.package_hash.lower():
        raise HTTPException(
            status_code=400,
            detail="Approval token package_hash is stale relative to frozen version",
        )

    # Recompute frozen package hash before accepting approval
    check = await verify_version_hash(
        db, version_id=version.id, organisation_id=organisation_id
    )
    if not check["matches"]:
        raise HTTPException(
            status_code=400,
            detail="Frozen package was tampered; approval refused",
        )

    # R1: verify actual evidence object bytes (independent of frontend /verify-objects)
    if decide == "approved":
        await _require_evidence_object_integrity(
            db,
            version_id=version.id,
            organisation_id=organisation_id,
            status_code=400,
        )

    row.status = decide
    row.decided_by = decided_by
    row.decided_at = datetime.now(timezone.utc)

    app = await db.get(Application, row.application_id)
    if app:
        if decide == "approved":
            if app.status == "pending_approval":
                assert_transition("pending_approval", "approved")
                app.status = "approved"
        else:
            if app.status in TRANSITIONS and "rejected" in TRANSITIONS[app.status]:
                app.status = "rejected"

    return row


async def consume_approval_for_external_action(
    db: AsyncSession,
    *,
    application_id: str,
    organisation_id: str,
    action: str,
    content_digest: str | None = None,
    application_version_id: str | None = None,
    package_hash: str | None = None,
) -> ApprovalToken:
    """Atomically consume one approved token — resists concurrent double-spend.

    Requires exact application_version_id + package_hash. Never falls back to
    mutable Application draft or treats Application.status alone as sufficient.
    Verifies both package-manifest hash and underlying evidence-object bytes
    before consumption; integrity failure leaves the token unconsumed.
    """
    if action not in EXTERNAL_ACTIONS:
        raise HTTPException(status_code=400, detail="Not an external action")

    if not application_version_id or not package_hash:
        raise HTTPException(
            status_code=400,
            detail="application_version_id and package_hash are required to consume approval",
        )

    app = await get_org_application(db, application_id, organisation_id)
    if app.status != "approved":
        raise HTTPException(
            status_code=403,
            detail="Application is not approved for external actions",
        )

    if action == "send_funder_email" and not (content_digest or "").strip():
        raise HTTPException(
            status_code=400,
            detail="content_digest is required when consuming send_funder_email",
        )

    result = await db.execute(
        select(ApprovalToken).where(
            ApprovalToken.application_id == application_id,
            ApprovalToken.organisation_id == organisation_id,
            ApprovalToken.action == action,
            ApprovalToken.status == "approved",
            ApprovalToken.application_version_id == application_version_id,
            ApprovalToken.package_hash == package_hash.strip().lower()
            if package_hash == package_hash.strip().lower()
            else ApprovalToken.package_hash == package_hash.strip(),
        )
    )
    # Prefer exact hash match; also try case-insensitive by filtering in Python if needed
    tokens = list(result.scalars().all())
    token = None
    for t in tokens:
        if t.package_hash and t.package_hash.lower() == package_hash.strip().lower():
            token = t
            break
    if not token:
        # Fallback query without package_hash equality for mixed-case storage
        result2 = await db.execute(
            select(ApprovalToken).where(
                ApprovalToken.application_id == application_id,
                ApprovalToken.organisation_id == organisation_id,
                ApprovalToken.action == action,
                ApprovalToken.status == "approved",
                ApprovalToken.application_version_id == application_version_id,
            )
        )
        for t in result2.scalars().all():
            if t.package_hash and t.package_hash.lower() == package_hash.strip().lower():
                token = t
                break

    if not token:
        raise HTTPException(
            status_code=403,
            detail="No approved token for this external action and version binding",
        )

    if not token.application_version_id or not token.package_hash:
        raise HTTPException(
            status_code=403,
            detail="Approval token is not bound to an application version; re-request approval",
        )

    version = await db.get(ApplicationVersion, token.application_version_id)
    if not version or version.organisation_id != organisation_id:
        raise HTTPException(status_code=403, detail="Bound application version missing")
    if version.package_hash.lower() != token.package_hash.lower():
        raise HTTPException(
            status_code=403,
            detail="Stale approval: frozen package_hash no longer matches token binding",
        )

    check = await verify_version_hash(
        db, version_id=version.id, organisation_id=organisation_id
    )
    if not check["matches"]:
        raise HTTPException(
            status_code=403,
            detail="Frozen package was tampered; external action refused",
        )

    # R1: independent evidence-object byte check immediately before consume
    await _require_evidence_object_integrity(
        db,
        version_id=version.id,
        organisation_id=organisation_id,
        status_code=403,
    )

    expires = _as_utc(token.expires_at)
    if expires and expires < datetime.now(timezone.utc):
        token.status = "expired"
        raise HTTPException(status_code=403, detail="Approval token expired")

    if action == "send_funder_email" and token.content_digest and content_digest:
        if token.content_digest != content_digest.strip():
            raise HTTPException(
                status_code=403,
                detail="Message content does not match the approved digest; re-request approval",
            )

    now = datetime.now(timezone.utc)
    values: dict = {"status": "consumed", "decided_at": token.decided_at or now}
    if content_digest and not token.content_digest:
        values["content_digest"] = content_digest.strip()

    upd = await db.execute(
        update(ApprovalToken)
        .where(
            ApprovalToken.id == token.id,
            ApprovalToken.status == "approved",
        )
        .values(**values)
    )
    if upd.rowcount != 1:
        raise HTTPException(
            status_code=403,
            detail="Approval token already consumed or invalid",
        )
    await db.refresh(token)
    return token
