"""Application state machine + approval gates for external actions."""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application, ApprovalToken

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


async def issue_approval_token(
    db: AsyncSession,
    *,
    application: Application,
    action: str,
    requested_by: str | None,
    ttl_hours: int = 72,
    content_digest: str | None = None,
    message_preview: dict[str, Any] | None = None,
) -> ApprovalToken:
    if action not in EXTERNAL_ACTIONS and action != "approve_application":
        raise HTTPException(status_code=400, detail="Unknown approval action")
    if application.status not in ("draft", "pending_approval", "approved"):
        raise HTTPException(
            status_code=400,
            detail="Application must be in draft or pending_approval to request approval",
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
) -> ApprovalToken:
    """Atomically consume one approved token — resists concurrent double-spend."""
    if action not in EXTERNAL_ACTIONS:
        raise HTTPException(status_code=400, detail="Not an external action")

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
        )
    )
    token = result.scalars().first()
    if not token:
        raise HTTPException(
            status_code=403,
            detail="No approved token for this external action",
        )

    expires = _as_utc(token.expires_at)
    if expires and expires < datetime.now(timezone.utc):
        token.status = "expired"
        raise HTTPException(status_code=403, detail="Approval token expired")

    # Reject changed message when digest was bound at approval-request time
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
