"""Celery app — discovery + communications queues with hard safety gates."""
from __future__ import annotations

import asyncio
import os

from celery import Celery
from celery.schedules import crontab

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
    # Hard gate: scheduled jobs stay offline unless env allows live AND caller asks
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
    """Queue-friendly email send. Requires prior approval consume on API path."""
    payload = payload or {}
    action = payload.get("action") or "send_funder_email"
    try:
        assert_not_automated_portal_action(action)
    except PermissionError as exc:
        return {"status": "rejected", "detail": str(exc)}

    if not payload.get("approval_already_consumed"):
        return {
            "status": "rejected",
            "detail": "Communications worker requires API path that consumes approval token first",
        }
    if not payload.get("approval_token_id"):
        return {
            "status": "rejected",
            "detail": "approval_token_id required after consume",
        }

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
    }


@celery_app.task(name="app.workers.forbidden_portal_submit")
def forbidden_portal_submit(payload: dict | None = None) -> dict:
    """Explicit sink — any attempt at automated portal submit is rejected."""
    try:
        assert_not_automated_portal_action("portal_submit")
    except PermissionError as exc:
        return {"status": "rejected", "detail": str(exc), "payload": payload or {}}
    return {"status": "rejected", "detail": "unreachable"}
