"""Celery app — discovery + communications queues with hard safety gates."""
from __future__ import annotations

import asyncio
import concurrent.futures
import os
from datetime import datetime, timezone

from celery import Celery
from celery.schedules import crontab

from app.services.safety import (
    assert_not_automated_portal_action,
    discovery_live_enabled,
    scheduled_discovery_must_use_fixtures,
)

redis_url = os.getenv("GRANTPILOT_REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery("grantpilot", broker=redis_url, backend=redis_url)

_beat: dict = {
    "discovery-scheduled-fixtures": {
        "task": "app.workers.run_discovery",
        "schedule": crontab(
            minute=os.getenv("GRANTPILOT_DISCOVERY_CRON_MINUTE", "15"),
            hour=os.getenv("GRANTPILOT_DISCOVERY_CRON_HOUR", "3"),
        ),
        "kwargs": {"use_fixtures": True, "triggered_by": "celery-beat"},
    },
    "outbox-recovery": {
        "task": "app.workers.recover_outbox",
        "schedule": float(os.getenv("GRANTPILOT_OUTBOX_RECOVERY_INTERVAL_SECONDS", "60")),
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
        "app.workers.recover_outbox": {"queue": "communications"},
        "app.workers.forbidden_portal_submit": {"queue": "default"},
    },
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    worker_concurrency=int(os.getenv("GRANTPILOT_CELERY_CONCURRENCY", "2")),
    beat_schedule=_beat,
    timezone=os.getenv("GRANTPILOT_TIMEZONE", "UTC"),
    enable_utc=True,
)

_LAST_WORKER_ACTIVITY: dict[str, str] = {}


def _run_async(coro):
    """Run coroutine from sync Celery tasks; safe when pytest-asyncio already has a loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # Nested event loop (API/test path calling worker helpers): isolate in a thread
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _stamp_activity(kind: str) -> None:
    _LAST_WORKER_ACTIVITY[kind] = datetime.now(timezone.utc).isoformat()
    _LAST_WORKER_ACTIVITY["any"] = _LAST_WORKER_ACTIVITY[kind]


def last_worker_activity() -> dict[str, str]:
    return dict(_LAST_WORKER_ACTIVITY)


@celery_app.task(name="app.workers.run_discovery", bind=True, max_retries=2)
def run_discovery(
    self,
    use_fixtures: bool = True,
    live: bool | None = None,
    region: str | None = None,
    triggered_by: str | None = None,
) -> dict:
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
        result = _run_async(_inner())
        _stamp_activity("discovery")
        return result
    except Exception as exc:  # noqa: BLE001
        raise self.retry(exc=exc, countdown=60)


@celery_app.task(name="app.workers.send_communication")
def send_communication(payload: dict | None = None) -> dict:
    """Process funder email only via durable outbox (no direct SMTP fallback).

    Requires payload["outbox_id"]. Optional organisation_id from enqueue is validated
    against the row. Worker sets transaction-local tenant GUC from the row.
    """
    payload = payload or {}
    action = payload.get("action") or "send_funder_email"
    try:
        assert_not_automated_portal_action(action)
    except PermissionError as exc:
        return {"status": "rejected", "detail": str(exc)}

    outbox_id = (payload.get("outbox_id") or "").strip()
    if not outbox_id:
        return {
            "status": "rejected",
            "detail": (
                "outbox_id is required for funder communications; "
                "direct synchronous SMTP path is disabled"
            ),
        }

    organisation_id = (payload.get("organisation_id") or "").strip() or None

    from app.db import SessionLocal
    from app.services.outbox import process_outbox_row

    async def _via_outbox():
        async with SessionLocal() as db:
            result = await process_outbox_row(
                db, outbox_id, expected_organisation_id=organisation_id
            )
            await db.commit()
            return result

    result = _run_async(_via_outbox())
    _stamp_activity("outbox")
    return result


@celery_app.task(name="app.workers.recover_outbox")
def recover_outbox() -> dict:
    """Periodic recovery: reclaim stale processing + dispatch pending/retryable.

    Safe under concurrent recovery workers: claim is atomic; already-delivered is no-op.
    Does not require the original API request to still be alive.
    """
    from app.db import SessionLocal
    from app.services.outbox import (
        list_dispatch_candidates,
        process_outbox_row,
        reclaim_stale_processing,
    )

    async def _recover():
        async with SessionLocal() as db:
            reclaimed = await reclaim_stale_processing(db)
            await db.commit()

        results: list[dict] = []
        async with SessionLocal() as db:
            candidates = await list_dispatch_candidates(db)
            await db.commit()

        for outbox_id, organisation_id in candidates:
            async with SessionLocal() as db:
                r = await process_outbox_row(
                    db, outbox_id, expected_organisation_id=organisation_id
                )
                await db.commit()
                results.append({"outbox_id": outbox_id, "status": r.get("status")})

        return {
            "status": "ok",
            "stale_reclaimed": reclaimed,
            "candidates": len(candidates),
            "results": results,
        }

    out = _run_async(_recover())
    _stamp_activity("outbox_recovery")
    return out


@celery_app.task(name="app.workers.forbidden_portal_submit")
def forbidden_portal_submit(payload: dict | None = None) -> dict:
    try:
        assert_not_automated_portal_action("portal_submit")
    except PermissionError as exc:
        return {"status": "rejected", "detail": str(exc), "payload": payload or {}}
    return {"status": "rejected", "detail": "unreachable"}
