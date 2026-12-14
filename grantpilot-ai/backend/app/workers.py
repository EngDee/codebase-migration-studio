"""Celery app — discovery + communications queues with hard safety gates."""
from __future__ import annotations

import asyncio
import hashlib
import os
from datetime import datetime, timezone

from celery import Celery
from celery.schedules import crontab
from sqlalchemy import select, update

from app.services.safety import (
    assert_not_automated_portal_action,
    discovery_live_enabled,
    scheduled_discovery_must_use_fixtures,
)

redis_url = os.getenv("GRANTPILOT_REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery("grantpilot", broker=redis_url, backend=redis_url)

# Beat: fixture discovery daily by default (offline / CI-safe).
# Optional live scan only when GRANTPILOT_DISCOVERY_LIVE=true AND schedule fixtures disabled.
_beat: dict = {
    "discovery-scheduled-fixtures": {
        "task": "app.workers.run_discovery",
        "schedule": crontab(
            minute=os.getenv("GRANTPILOT_DISCOVERY_CRON_MINUTE", "15"),
            hour=os.getenv("GRANTPILOT_DISCOVERY_CRON_HOUR", "3"),
        ),
        "kwargs": {"use_fixtures": True, "triggered_by": "celery-beat"},
    },
}

if discovery_live_enabled() and not scheduled_discovery_must_use_fixtures():
    _beat["discovery-scheduled-live"] = {
        "task": "app.workers.run_discovery",
        "schedule": crontab(
            minute=os.getenv("GRANTPILOT_DISCOVERY_LIVE_CRON_MINUTE", "45"),
            hour=os.getenv("GRANTPILOT_DISCOVERY_LIVE_CRON_HOUR", "4"),
        ),
        "kwargs": {
            "use_fixtures": False,
            "live": True,
            "region": os.getenv("GRANTPILOT_DISCOVERY_REGION", "all"),
            "triggered_by": "celery-beat-live",
        },
    }

celery_app.conf.update(
    task_default_queue="default",
    task_routes={
        "app.workers.run_discovery": {"queue": "discovery"},
        "app.workers.send_communication": {"queue": "communications"},
        "app.workers.forbidden_portal_submit": {"queue": "default"},
    },
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    worker_concurrency=int(os.getenv("GRANTPILOT_CELERY_CONCURRENCY", "2")),
    beat_schedule=_beat,
    timezone=os.getenv("GRANTPILOT_TIMEZONE", "UTC"),
    enable_utc=True,
)


def _run_async(coro):
    return asyncio.run(coro)


def _content_digest(to_addresses: list[str], subject: str, body: str) -> str:
    material = "|".join(
        [
            ",".join(sorted(a.strip().lower() for a in to_addresses)),
            (subject or "").strip(),
            (body or "").strip(),
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


async def _authorize_and_redeem_communication(payload: dict) -> dict:
    """Independently verify persisted approval; single-use redeem prevents replay.

    Does NOT trust approval_already_consumed Boolean from the queue payload.
    """
    from app.db import SessionLocal
    from app.models import Application, ApprovalToken
    from app.workflow import _as_utc

    token_id = (payload.get("approval_token_id") or "").strip()
    application_id = (payload.get("application_id") or "").strip()
    organisation_id = (payload.get("organisation_id") or "").strip()
    action = (payload.get("action") or "send_funder_email").strip()
    to_addresses = list(payload.get("to_addresses") or [])
    subject = str(payload.get("subject") or "")
    body = str(payload.get("body") or "")

    if not token_id or not application_id or not organisation_id:
        return {
            "status": "rejected",
            "detail": "approval_token_id, application_id, and organisation_id are required",
        }
    if action != "send_funder_email":
        return {"status": "rejected", "detail": f"Unsupported communication action: {action}"}

    expected_digest = _content_digest(to_addresses, subject, body)
    claimed_digest = (payload.get("content_digest") or "").strip()
    if claimed_digest and claimed_digest != expected_digest:
        return {"status": "rejected", "detail": "content_digest mismatch"}

    async with SessionLocal() as db:
        token = await db.get(ApprovalToken, token_id)
        if not token:
            return {"status": "rejected", "detail": "Approval token not found"}

        if token.organisation_id != organisation_id:
            return {"status": "rejected", "detail": "Token organisation mismatch"}
        if token.application_id != application_id:
            return {"status": "rejected", "detail": "Token application mismatch"}
        if token.action != action:
            return {"status": "rejected", "detail": f"Token action is {token.action}, not {action}"}

        if token.status == "delivered":
            return {"status": "rejected", "detail": "Approval already redeemed (replay blocked)"}
        if token.status == "revoked":
            return {"status": "rejected", "detail": "Approval token revoked"}
        if token.status == "expired":
            return {"status": "rejected", "detail": "Approval token expired"}
        if token.status != "consumed":
            return {
                "status": "rejected",
                "detail": (
                    f"Token status must be consumed (API must consume first); got {token.status}. "
                    "Boolean approval_already_consumed is ignored."
                ),
            }

        expires = _as_utc(token.expires_at)
        if expires and expires < datetime.now(timezone.utc):
            token.status = "expired"
            await db.commit()
            return {"status": "rejected", "detail": "Approval token expired"}

        if getattr(token, "content_digest", None):
            if token.content_digest != expected_digest:
                return {"status": "rejected", "detail": "Stored content_digest does not match payload"}

        app_row = await db.get(Application, application_id)
        if not app_row or app_row.organisation_id != organisation_id:
            return {"status": "rejected", "detail": "Application not found for organisation"}
        if app_row.status not in ("approved", "submitted"):
            return {
                "status": "rejected",
                "detail": f"Application status {app_row.status} is not eligible for funder email",
            }

        # Single-use atomic redeem: consumed -> delivered
        now = datetime.now(timezone.utc)
        upd = await db.execute(
            update(ApprovalToken)
            .where(
                ApprovalToken.id == token.id,
                ApprovalToken.status == "consumed",
            )
            .values(status="delivered", decided_at=token.decided_at or now)
        )
        if upd.rowcount != 1:
            await db.rollback()
            return {"status": "rejected", "detail": "Failed to redeem token (concurrent replay)"}
        await db.commit()

    return {
        "status": "authorized",
        "approval_token_id": token_id,
        "content_digest": expected_digest,
    }


@celery_app.task(name="app.workers.run_discovery", bind=True, max_retries=2)
def run_discovery(
    self,
    use_fixtures: bool = True,
    live: bool | None = None,
    region: str | None = None,
    triggered_by: str | None = None,
) -> dict:
    """Scheduled/on-demand discovery.

    Defaults to fixtures (offline). Live requires GRANTPILOT_DISCOVERY_LIVE.
    """
    force_fixtures = scheduled_discovery_must_use_fixtures()
    if force_fixtures:
        use_fixtures = True
        live = False
    elif live and not discovery_live_enabled():
        return {
            "status": "disabled",
            "mode": "live",
            "errors": ["GRANTPILOT_DISCOVERY_LIVE is not enabled"],
        }

    from app.db import SessionLocal
    from app.discovery.hunter import run_grant_hunter

    async def _inner() -> dict:
        async with SessionLocal() as db:
            return await run_grant_hunter(
                db,
                use_fixtures=use_fixtures,
                live=False if use_fixtures else live,
                region=region,
                triggered_by=triggered_by or "celery",
            )

    try:
        return _run_async(_inner())
    except Exception as exc:  # noqa: BLE001
        raise self.retry(exc=exc, countdown=60)


@celery_app.task(name="app.workers.send_communication")
def send_communication(payload: dict | None = None) -> dict:
    """Queue-friendly email send after independent DB approval verification."""
    payload = payload or {}
    action = payload.get("action") or "send_funder_email"
    try:
        assert_not_automated_portal_action(action)
    except PermissionError as exc:
        return {"status": "rejected", "detail": str(exc)}

    # Intentionally ignore approval_already_consumed — verify persisted record only.
    auth = _run_async(_authorize_and_redeem_communication(payload))
    if auth.get("status") != "authorized":
        return auth

    from app.services.email import send_email

    result = send_email(
        to_addresses=list(payload.get("to_addresses") or []),
        subject=str(payload.get("subject") or ""),
        body_text=str(payload.get("body") or ""),
        reply_to=payload.get("reply_to"),
    )
    return {
        "status": "sent" if not result.dry_run else "dry_run",
        "message_id": result.message_id,
        "to": result.to_addresses,
        "approval_token_id": payload.get("approval_token_id"),
        "content_digest": auth.get("content_digest"),
    }


@celery_app.task(name="app.workers.forbidden_portal_submit")
def forbidden_portal_submit(payload: dict | None = None) -> dict:
    """Explicit sink — any attempt at automated portal submit is rejected."""
    try:
        assert_not_automated_portal_action("portal_submit")
    except PermissionError as exc:
        return {"status": "rejected", "detail": str(exc), "payload": payload or {}}
    return {"status": "rejected", "detail": "unreachable"}
