"""Durable transactional email outbox — never mark delivered before provider confirmation."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application, ApprovalToken, EmailOutbox
from app.services.email import send_email
from app.services.notifications import communication_content_digest, funder_email_footer

OUTBOX_PENDING = "pending"
OUTBOX_PROCESSING = "processing"
OUTBOX_DELIVERED = "delivered"
OUTBOX_RETRYABLE = "retryable_failed"
OUTBOX_PERMANENT = "permanently_failed"

MAX_ATTEMPTS = 5


def build_final_funder_message(
    *,
    to_email: str,
    subject: str,
    user_body: str,
    reply_to: str | None = None,
    opportunity_title: str | None = None,
) -> dict[str, Any]:
    """Immutable final email snapshot used for approval + send + digest."""
    subject_clean = (subject or "").strip()
    body_user = (user_body or "").strip()
    footer = funder_email_footer(opportunity_title=opportunity_title)
    body_final = body_user + footer
    to_addresses = [str(to_email).strip()]
    reply = str(reply_to).strip() if reply_to else None
    digest = communication_content_digest(
        to_addresses, subject_clean, body_final, reply_to=reply
    )
    return {
        "to_email": to_addresses[0],
        "to_addresses": to_addresses,
        "reply_to": reply,
        "subject": subject_clean,
        "user_body": body_user,
        "body": body_final,
        "footer": footer,
        "content_digest": digest,
    }


async def enqueue_email(
    db: AsyncSession,
    *,
    organisation_id: str,
    application_id: str | None,
    approval_token_id: str | None,
    to_addresses: list[str],
    subject: str,
    body: str,
    reply_to: str | None,
    content_digest: str,
    idempotency_key: str,
) -> EmailOutbox:
    existing = (
        await db.execute(
            select(EmailOutbox).where(EmailOutbox.idempotency_key == idempotency_key)
        )
    ).scalar_one_or_none()
    if existing:
        return existing

    row = EmailOutbox(
        organisation_id=organisation_id,
        application_id=application_id,
        approval_token_id=approval_token_id,
        to_addresses_json=json.dumps(to_addresses),
        subject=subject,
        body=body,
        reply_to=reply_to,
        content_digest=content_digest,
        status=OUTBOX_PENDING,
        attempts=0,
        idempotency_key=idempotency_key,
    )
    db.add(row)
    await db.flush()
    return row


async def claim_outbox_row(db: AsyncSession, outbox_id: str) -> EmailOutbox | None:
    """Atomically pending/retryable_failed → processing."""
    now = datetime.now(timezone.utc)
    upd = await db.execute(
        update(EmailOutbox)
        .where(
            EmailOutbox.id == outbox_id,
            EmailOutbox.status.in_([OUTBOX_PENDING, OUTBOX_RETRYABLE]),
        )
        .values(status=OUTBOX_PROCESSING, updated_at=now)
    )
    if upd.rowcount != 1:
        return None
    await db.flush()
    return await db.get(EmailOutbox, outbox_id)


async def _verify_outbox_authorization(db: AsyncSession, row: EmailOutbox) -> str | None:
    """Independent checks: outbox ID alone cannot bypass approval validation.

    Returns error detail string or None if authorized.
    """
    if not row.approval_token_id:
        return "missing_approval_token_id"
    if not row.organisation_id:
        return "missing_organisation_id"
    if not row.application_id:
        return "missing_application_id"

    token = await db.get(ApprovalToken, row.approval_token_id)
    if not token:
        return "approval_token_not_found"
    if token.organisation_id != row.organisation_id:
        return "token_organisation_mismatch"
    if token.application_id != row.application_id:
        return "token_application_mismatch"
    if token.action != "send_funder_email":
        return f"token_action_invalid:{token.action}"
    # Token must have been consumed by the API (approval path) before enqueue
    if token.status not in ("consumed", "delivered"):
        return f"token_status_not_usable:{token.status}"

    if getattr(token, "content_digest", None):
        if token.content_digest != row.content_digest:
            return "token_content_digest_mismatch"

    app_row = await db.get(Application, row.application_id)
    if not app_row or app_row.organisation_id != row.organisation_id:
        return "application_not_found_for_org"
    if app_row.status not in ("approved", "submitted"):
        return f"application_status_not_eligible:{app_row.status}"

    return None


async def process_outbox_row(db: AsyncSession, outbox_id: str) -> dict[str, Any]:
    """Send one outbox row; delivered only after provider accepts.

    Worker must independently verify persisted outbox, org, application,
    approval token, action, token state, and content digest.
    """
    row = await claim_outbox_row(db, outbox_id)
    if not row:
        current = await db.get(EmailOutbox, outbox_id)
        if current and current.status == OUTBOX_DELIVERED:
            return {
                "status": "already_delivered",
                "outbox_id": outbox_id,
                "message_id": current.message_id,
            }
        return {"status": "not_claimable", "outbox_id": outbox_id}

    auth_err = await _verify_outbox_authorization(db, row)
    if auth_err:
        row.status = OUTBOX_PERMANENT
        row.last_error = f"authorization_failed:{auth_err}"
        row.attempts = (row.attempts or 0) + 1
        row.updated_at = datetime.now(timezone.utc)
        await db.flush()
        return {"status": OUTBOX_PERMANENT, "detail": auth_err, "outbox_id": outbox_id}

    to_addresses = json.loads(row.to_addresses_json or "[]")
    expected = communication_content_digest(
        to_addresses, row.subject or "", row.body or "", reply_to=row.reply_to
    )
    if row.content_digest and row.content_digest != expected:
        row.status = OUTBOX_PERMANENT
        row.last_error = "content_digest_mismatch"
        row.attempts = (row.attempts or 0) + 1
        row.updated_at = datetime.now(timezone.utc)
        await db.flush()
        return {"status": "permanently_failed", "detail": "content_digest_mismatch"}

    try:
        result = send_email(
            to_addresses=to_addresses,
            subject=row.subject or "",
            body_text=row.body or "",
            reply_to=row.reply_to,
        )
    except Exception as exc:  # noqa: BLE001
        row.attempts = (row.attempts or 0) + 1
        row.last_error = str(exc)[:2000]
        row.updated_at = datetime.now(timezone.utc)
        if row.attempts >= MAX_ATTEMPTS:
            row.status = OUTBOX_PERMANENT
            status = OUTBOX_PERMANENT
        else:
            row.status = OUTBOX_RETRYABLE
            status = OUTBOX_RETRYABLE
        await db.flush()
        return {"status": status, "detail": str(exc), "attempts": row.attempts}

    # Provider confirmed (or dry-run accepted) — only now mark delivered
    row.status = OUTBOX_DELIVERED
    row.message_id = result.message_id
    row.attempts = (row.attempts or 0) + 1
    row.delivered_at = datetime.now(timezone.utc)
    row.updated_at = row.delivered_at
    row.last_error = None
    await db.flush()
    return {
        "status": "delivered" if not result.dry_run else "dry_run",
        "message_id": result.message_id,
        "outbox_id": row.id,
        "dry_run": result.dry_run,
    }
