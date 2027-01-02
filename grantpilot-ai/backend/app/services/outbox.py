"""Durable transactional email outbox — never mark delivered before provider confirmation."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application, ApprovalToken, EmailOutbox
from app.services.email import send_email
from app.services.notifications import communication_content_digest, funder_email_footer

OUTBOX_PENDING = "pending"
OUTBOX_PROCESSING = "processing"
OUTBOX_DELIVERED = "delivered"
OUTBOX_RETRYABLE = "retryable_failed"
OUTBOX_PERMANENT = "permanently_failed"

# Parked after SMTP dry-run: not provider acceptance. Excluded from recovery claim
# so beat/recovery does not re-process indefinitely. Real transport failures use
# other last_error values and remain recoverable. Clearing this marker (separate
# authorised live-send path) is out of this task's scope — no new status/migration.
DRY_RUN_LAST_ERROR = "dry_run_not_provider_accepted"

MAX_ATTEMPTS = 5
# Rows stuck in processing longer than this are reclaimed as retryable (worker crash).
STALE_PROCESSING_SECONDS = int(os.getenv("GRANTPILOT_OUTBOX_STALE_SECONDS", "300"))
RECOVERY_BATCH = int(os.getenv("GRANTPILOT_OUTBOX_RECOVERY_BATCH", "50"))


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


def _claimable_retryable_filter():
    """Retryable rows except those parked after dry-run (not provider acceptance)."""
    return or_(
        EmailOutbox.last_error.is_(None),
        EmailOutbox.last_error != DRY_RUN_LAST_ERROR,
    )


async def claim_outbox_row(db: AsyncSession, outbox_id: str) -> EmailOutbox | None:
    """Atomically pending/retryable_failed → processing.

    Does not claim rows parked with dry_run_not_provider_accepted.
    """
    now = datetime.now(timezone.utc)
    upd = await db.execute(
        update(EmailOutbox)
        .where(
            EmailOutbox.id == outbox_id,
            or_(
                EmailOutbox.status == OUTBOX_PENDING,
                (EmailOutbox.status == OUTBOX_RETRYABLE) & _claimable_retryable_filter(),
            ),
        )
        .values(status=OUTBOX_PROCESSING, updated_at=now)
    )
    if upd.rowcount != 1:
        return None
    await db.flush()
    return await db.get(EmailOutbox, outbox_id)


async def reclaim_stale_processing(db: AsyncSession) -> int:
    """Reset processing rows older than STALE_PROCESSING_SECONDS to retryable_failed.

    Covers worker crash after claim / before final status write.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=STALE_PROCESSING_SECONDS)
    upd = await db.execute(
        update(EmailOutbox)
        .where(
            EmailOutbox.status == OUTBOX_PROCESSING,
            EmailOutbox.updated_at < cutoff,
        )
        .values(
            status=OUTBOX_RETRYABLE,
            last_error="stale_processing_reclaimed",
            updated_at=datetime.now(timezone.utc),
        )
    )
    await db.flush()
    return int(upd.rowcount or 0)


async def list_dispatch_candidates(
    db: AsyncSession, *, limit: int = RECOVERY_BATCH
) -> list[tuple[str, str]]:
    """Return (outbox_id, organisation_id) for pending/retryable rows.

    Excludes rows parked after dry-run (last_error=dry_run_not_provider_accepted)
    so recovery does not re-process them indefinitely. Caller must use a session
    that can see candidate rows (worker role / SQLite).
    """
    result = await db.execute(
        select(EmailOutbox.id, EmailOutbox.organisation_id)
        .where(
            or_(
                EmailOutbox.status == OUTBOX_PENDING,
                (EmailOutbox.status == OUTBOX_RETRYABLE) & _claimable_retryable_filter(),
            )
        )
        .order_by(EmailOutbox.created_at.asc())
        .limit(limit)
    )
    return [(str(r[0]), str(r[1])) for r in result.fetchall()]


async def outbox_operational_stats(db: AsyncSession) -> dict[str, Any]:
    """Aggregate counts for ops — no bodies, tokens, or credentials."""
    from sqlalchemy import func

    rows = (
        await db.execute(
            select(EmailOutbox.status, func.count()).group_by(EmailOutbox.status)
        )
    ).fetchall()
    by_status = {str(s or "unknown"): int(c) for s, c in rows}

    oldest = (
        await db.execute(
            select(EmailOutbox.created_at)
            .where(EmailOutbox.status.in_([OUTBOX_PENDING, OUTBOX_RETRYABLE]))
            .order_by(EmailOutbox.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()

    last_delivered = (
        await db.execute(
            select(EmailOutbox.delivered_at)
            .where(EmailOutbox.status == OUTBOX_DELIVERED)
            .order_by(EmailOutbox.delivered_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    return {
        "pending": by_status.get(OUTBOX_PENDING, 0),
        "processing": by_status.get(OUTBOX_PROCESSING, 0),
        "delivered": by_status.get(OUTBOX_DELIVERED, 0),
        "retryable_failed": by_status.get(OUTBOX_RETRYABLE, 0),
        "permanently_failed": by_status.get(OUTBOX_PERMANENT, 0),
        "oldest_pending_at": oldest.isoformat() if oldest else None,
        "last_delivered_at": last_delivered.isoformat() if last_delivered else None,
    }


async def _verify_outbox_authorization(db: AsyncSession, row: EmailOutbox) -> str | None:
    """Independent checks: outbox ID alone cannot bypass approval validation."""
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
    if token.status not in ("consumed", "delivered"):
        return f"token_status_not_usable:{token.status}"

    exp = getattr(token, "expires_at", None)
    if exp is not None:
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) >= exp:
            return "approval_token_expired"

    if getattr(token, "content_digest", None):
        if token.content_digest != row.content_digest:
            return "token_content_digest_mismatch"

    app_row = await db.get(Application, row.application_id)
    if not app_row or app_row.organisation_id != row.organisation_id:
        return "application_not_found_for_org"
    if app_row.status not in ("approved", "submitted"):
        return f"application_status_not_eligible:{app_row.status}"

    return None


async def process_outbox_row(
    db: AsyncSession,
    outbox_id: str,
    *,
    expected_organisation_id: str | None = None,
) -> dict[str, Any]:
    """Send one outbox row; delivered only after provider accepts live recipients.

    When expected_organisation_id is set (Celery payload), the row's org must match
    before send — prevents using another org's context.

    dry_run must never be stored as delivered. Fully refused SMTP is permanent.
    Partial refusal is permanent with explicit detail (no silent overstatement).
    Rows parked after dry-run are not re-claimed until a separate live-send path
    clears the dry-run marker (out of scope here).
    """
    if expected_organisation_id:
        from app.db import set_tenant_guc

        await set_tenant_guc(db, expected_organisation_id)

    row = await claim_outbox_row(db, outbox_id)
    if not row:
        current = await db.get(EmailOutbox, outbox_id)
        if current and current.status == OUTBOX_DELIVERED:
            return {
                "status": "already_delivered",
                "outbox_id": outbox_id,
                "message_id": current.message_id,
            }
        if (
            current
            and current.status == OUTBOX_RETRYABLE
            and (current.last_error or "") == DRY_RUN_LAST_ERROR
        ):
            return {
                "status": "already_dry_run",
                "outbox_id": outbox_id,
                "dry_run": True,
                "detail": DRY_RUN_LAST_ERROR,
            }
        return {"status": "not_claimable", "outbox_id": outbox_id}

    if expected_organisation_id and row.organisation_id != expected_organisation_id:
        row.status = OUTBOX_PERMANENT
        row.last_error = "organisation_context_mismatch"
        row.attempts = (row.attempts or 0) + 1
        row.updated_at = datetime.now(timezone.utc)
        await db.flush()
        return {
            "status": OUTBOX_PERMANENT,
            "detail": "organisation_context_mismatch",
            "outbox_id": outbox_id,
        }

    from app.db import set_tenant_guc

    await set_tenant_guc(db, row.organisation_id)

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

    row.attempts = (row.attempts or 0) + 1
    row.updated_at = datetime.now(timezone.utc)
    row.message_id = result.message_id

    # Dry-run is not provider acceptance — park as retryable with stable marker.
    if result.dry_run:
        row.status = OUTBOX_RETRYABLE
        row.last_error = DRY_RUN_LAST_ERROR
        row.delivered_at = None
        await db.flush()
        return {
            "status": "dry_run",
            "message_id": result.message_id,
            "outbox_id": row.id,
            "dry_run": True,
            "organisation_id": row.organisation_id,
        }

    accepted = list(result.accepted or [])
    refused = [a for a in to_addresses if a not in accepted]

    if not accepted:
        row.status = OUTBOX_PERMANENT
        row.last_error = f"smtp_all_recipients_refused:{','.join(refused)[:1500]}"
        row.delivered_at = None
        await db.flush()
        return {
            "status": OUTBOX_PERMANENT,
            "detail": "smtp_all_recipients_refused",
            "refused": refused,
            "outbox_id": row.id,
        }

    if refused:
        # Partial acceptance is not full delivery; do not overstate success.
        row.status = OUTBOX_PERMANENT
        row.last_error = (
            f"smtp_partial_refusal:accepted={','.join(accepted)[:700]};"
            f"refused={','.join(refused)[:700]}"
        )
        row.delivered_at = None
        await db.flush()
        return {
            "status": OUTBOX_PERMANENT,
            "detail": "smtp_partial_refusal",
            "accepted": accepted,
            "refused": refused,
            "outbox_id": row.id,
        }

    row.status = OUTBOX_DELIVERED
    row.delivered_at = datetime.now(timezone.utc)
    row.updated_at = row.delivered_at
    row.last_error = None
    await db.flush()
    return {
        "status": "delivered",
        "message_id": result.message_id,
        "outbox_id": row.id,
        "dry_run": False,
        "organisation_id": row.organisation_id,
        "accepted": accepted,
    }


def dispatch_outbox_task(outbox_id: str, organisation_id: str) -> dict[str, Any]:
    """Enqueue Celery task after commit. Inline when test/dev without broker.

    Never call before the outbox row is committed.
    """
    from app.workers import send_communication

    env = (os.getenv("GRANTPILOT_ENV") or "development").lower()
    eager = os.getenv("GRANTPILOT_CELERY_TASK_ALWAYS_EAGER", "").lower() in (
        "1",
        "true",
        "yes",
    )
    if env == "test" or eager:
        result = send_communication(
            {"outbox_id": outbox_id, "organisation_id": organisation_id}
        )
        return {"dispatch": "inline", "result": result, "outbox_id": outbox_id}

    try:
        async_result = send_communication.delay(
            {"outbox_id": outbox_id, "organisation_id": organisation_id}
        )
        return {
            "dispatch": "celery",
            "task_id": getattr(async_result, "id", None),
            "outbox_id": outbox_id,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "dispatch": "deferred_recovery",
            "detail": str(exc)[:500],
            "outbox_id": outbox_id,
        }
