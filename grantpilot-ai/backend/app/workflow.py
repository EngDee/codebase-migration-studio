"""Application state machine + approval gates for external actions.

Stage 2A R4: approval tokens bind to immutable application_version_id + package_hash.
- Unbound legacy tokens rejected at decide and consume.
- Package hash recomputed from frozen version before decide.
- Evidence-object bytes verified against frozen content hashes at decide and consume.
- Consume requires exact version id + hash; no mutable Application draft fallback.
- Application.status='approved' alone does not authorize external actions for a version.
- R1: version.application_id must equal token/application_id; organisation equality required.
- R4: decide_approval serializes concurrent decisions via SELECT FOR UPDATE plus atomic UPDATE ... WHERE status='pending' (CAS).
- S2A-FI-03: issue_approval_token rechecks application status after row lock.
- S2A-FI-04: at most one pending token per application/version (any action).
- Rejected decisions return the application to editable draft.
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
    "rejected": {"draft"},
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

    # Serialize concurrent issuance on the application row FIRST.
    # S2A-FI-03: never authorize from a stale pre-lock ORM object.
    locked = await db.execute(
        select(Application)
        .where(
            Application.id == application.id,
            Application.organisation_id == application.organisation_id,
        )
        .with_for_update()
    )
    app_row = locked.scalar_one_or_none()
    if not app_row:
        raise HTTPException(status_code=404, detail="Application not found")

    if app_row.status not in ("draft", "pending_approval"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot request approval from status {app_row.status}",
        )

    version = None
    if application_version_id and package_hash:
        version = await _require_version_binding(
            db,
            organisation_id=app_row.organisation_id,
            application_id=app_row.id,
            application_version_id=application_version_id,
            package_hash=package_hash,
        )
        await _require_evidence_object_integrity(
            db,
            version_id=version.id,
            organisation_id=app_row.organisation_id,
            status_code=400,
        )

    # S2A-FI-04: at most one pending token per application/version (any action)
    existing_q = select(ApprovalToken).where(
        ApprovalToken.application_id == app_row.id,
        ApprovalToken.organisation_id == app_row.organisation_id,
        ApprovalToken.status == "pending",
    )
    if application_version_id:
        existing_q = existing_q.where(
            ApprovalToken.application_version_id == application_version_id
        )
    existing = await db.execute(existing_q.with_for_update())
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=409,
            detail="A pending approval token already exists for this version",
        )

    if app_row.status == "draft":
        assert_transition("draft", "pending_approval")
        app_row.status = "pending_approval"

    token = ApprovalToken(
        token=secrets.token_urlsafe(32),
        application_id=app_row.id,
        organisation_id=app_row.organisation_id,
        action=action,
        status="pending",
        requested_by=requested_by,
        content_digest=content_digest,
        message_preview_json=json.dumps(message_preview) if message_preview else None,
        application_version_id=application_version_id,
        package_hash=package_hash.lower() if package_hash else None,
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
    """Serialize concurrent decisions with FOR UPDATE; enforce version↔application identity."""
    if decide not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decide must be approved or rejected")

    result = await db.execute(
        select(ApprovalToken)
        .where(ApprovalToken.token == token_value)
        .with_for_update()
    )
    row = result.scalar_one_or_none()
    if not row or row.organisation_id != organisation_id:
        raise HTTPException(status_code=404, detail="Approval token not found")
    if row.status != "pending":
        raise HTTPException(status_code=400, detail=f"Token already {row.status}")

    expires = _as_utc(row.expires_at)
    if expires and expires < datetime.now(timezone.utc):
        row.status = "expired"
        raise HTTPException(status_code=400, detail="Approval token expired")

    if not row.application_version_id or not row.package_hash:
        raise HTTPException(
            status_code=400,
            detail="Approval token is not bound to an application version; re-request approval",
        )

    version = await db.get(ApplicationVersion, row.application_version_id)
    if (
        not version
        or version.organisation_id != organisation_id
        or version.application_id != row.application_id
    ):
        raise HTTPException(
            status_code=400,
            detail="Bound application version does not belong to this application",
        )
    if version.package_hash.lower() != row.package_hash.lower():
        raise HTTPException(
            status_code=400,
            detail="Approval token package_hash is stale relative to frozen version",
        )

    check = await verify_version_hash(
        db, version_id=version.id, organisation_id=organisation_id
    )
    if not check["matches"]:
        raise HTTPException(
            status_code=400,
            detail="Frozen package was tampered; approval refused",
        )

    if decide == "approved":
        await _require_evidence_object_integrity(
            db,
            version_id=version.id,
            organisation_id=organisation_id,
            status_code=400,
        )

    # Atomic CAS: only one concurrent decision can transition pending → decided.
    # SELECT FOR UPDATE alone is insufficient under SQLite and across independent
    # sessions; conditional UPDATE is the process-independent guard.
    decided_at = datetime.now(timezone.utc)
    upd = await db.execute(
        update(ApprovalToken)
        .where(
            ApprovalToken.id == row.id,
            ApprovalToken.organisation_id == organisation_id,
            ApprovalToken.status == "pending",
        )
        .values(status=decide, decided_by=decided_by, decided_at=decided_at)
    )
    if upd.rowcount != 1:
        await db.refresh(row)
        raise HTTPException(
            status_code=400,
            detail=f"Token already {row.status}" if row.status != "pending" else "Token decision conflict",
        )
    row.status = decide
    row.decided_by = decided_by
    row.decided_at = decided_at

    # Lock application row before status transition (authoritative)
    app_result = await db.execute(
        select(Application)
        .where(
            Application.id == row.application_id,
            Application.organisation_id == organisation_id,
        )
        .with_for_update()
    )
    app = app_result.scalar_one_or_none()
    if app:
        if decide == "approved":
            if app.status == "pending_approval":
                assert_transition("pending_approval", "approved")
                app.status = "approved"
        else:
            if app.status == "pending_approval":
                app.status = "draft"
            elif app.status in TRANSITIONS and "rejected" in TRANSITIONS[app.status]:
                app.status = "rejected"

    return row


async def consume_approval_for_external_action(
    db: AsyncSession,
    *,
    token_value: str,
    organisation_id: str,
    action: str,
    application_version_id: str,
    package_hash: str,
) -> ApprovalToken:
    """Consume an approved token for an external action.

    Requires exact version id + hash; Application.status='approved' alone is
    insufficient authorization for a specific version.
    """
    result = await db.execute(
        select(ApprovalToken)
        .where(ApprovalToken.token == token_value)
        .with_for_update()
    )
    token = result.scalar_one_or_none()
    if not token or token.organisation_id != organisation_id:
        raise HTTPException(status_code=404, detail="Approval token not found")

    if token.status != "approved":
        raise HTTPException(
            status_code=400,
            detail=f"Token status is {token.status}; expected approved",
        )
    if token.action != action:
        raise HTTPException(
            status_code=400,
            detail=f"Token action is {token.action}; expected {action}",
        )

    expires = _as_utc(token.expires_at)
    if expires and expires < datetime.now(timezone.utc):
        token.status = "expired"
        raise HTTPException(status_code=400, detail="Approval token expired")

    if not token.application_version_id or not token.package_hash:
        raise HTTPException(
            status_code=400,
            detail="Approval token is not bound to an application version",
        )
    if token.application_version_id != application_version_id:
        raise HTTPException(
            status_code=400,
            detail="Token is bound to a different application version",
        )
    if token.package_hash.lower() != package_hash.lower():
        raise HTTPException(
            status_code=400,
            detail="Token package_hash does not match requested package",
        )

    version = await db.get(ApplicationVersion, application_version_id)
    if (
        not version
        or version.organisation_id != organisation_id
        or version.application_id != token.application_id
    ):
        raise HTTPException(
            status_code=400,
            detail="Requested version does not belong to this application",
        )
    if version.package_hash.lower() != package_hash.lower():
        raise HTTPException(
            status_code=400,
            detail="Requested package_hash does not match frozen version",
        )

    check = await verify_version_hash(
        db, version_id=version.id, organisation_id=organisation_id
    )
    if not check["matches"]:
        raise HTTPException(
            status_code=400,
            detail="Frozen package was tampered; consume refused",
        )

    await _require_evidence_object_integrity(
        db,
        version_id=version.id,
        organisation_id=organisation_id,
        status_code=400,
    )

    upd = await db.execute(
        update(ApprovalToken)
        .where(
            ApprovalToken.id == token.id,
            ApprovalToken.organisation_id == organisation_id,
            ApprovalToken.status == "approved",
        )
        .values(status="consumed", consumed_at=datetime.now(timezone.utc))
    )
    if upd.rowcount != 1:
        await db.refresh(token)
        raise HTTPException(
            status_code=400,
            detail="Approval token already consumed or invalid",
        )
    await db.refresh(token)
    return token
