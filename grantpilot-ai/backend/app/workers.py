"""Celery app — discovery + communications queues."""
from __future__ import annotations

import asyncio
import os

from celery import Celery

redis_url = os.getenv("GRANTPILOT_REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery("grantpilot", broker=redis_url, backend=redis_url)
celery_app.conf.update(
    task_default_queue="default",
    task_routes={
        "app.workers.run_discovery": {"queue": "discovery"},
        "app.workers.send_communication": {"queue": "communications"},
    },
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    worker_concurrency=int(os.getenv("GRANTPILOT_CELERY_CONCURRENCY", "2")),
    beat_schedule={
        "discovery-daily-fixtures": {
            "task": "app.workers.run_discovery",
            "schedule": 86400.0,
            "kwargs": {"use_fixtures": True},
        },
    },
)


def _run_async(coro):
    return asyncio.run(coro)


@celery_app.task(name="app.workers.run_discovery", bind=True, max_retries=2)
def run_discovery(self, use_fixtures: bool = True) -> dict:
    from app.db import SessionLocal
    from app.discovery.hunter import run_grant_hunter

    async def _inner() -> dict:
        async with SessionLocal() as db:
            return await run_grant_hunter(db, use_fixtures=use_fixtures)

    try:
        return _run_async(_inner())
    except Exception as exc:  # noqa: BLE001
        raise self.retry(exc=exc, countdown=60)


@celery_app.task(name="app.workers.send_communication")
def send_communication(payload: dict | None = None) -> dict:
    """Queue-friendly wrapper. Callers must still have consumed approval via API path.

    Direct worker invocation without prior approval is rejected.
    """
    payload = payload or {}
    if not payload.get("approval_already_consumed"):
        return {
            "status": "rejected",
            "detail": "Communications worker requires API path that consumes approval token first",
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
    }
