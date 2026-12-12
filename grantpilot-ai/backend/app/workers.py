"""Celery app skeleton — discovery/communications queues wired in later slices."""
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
    beat_schedule={
        # Placeholder — real discovery schedule enabled in slice 6
        # "discovery-hourly": {"task": "app.workers.run_discovery", "schedule": 3600.0},
    },
)


@celery_app.task(name="app.workers.run_discovery")
def run_discovery() -> dict:
    return {"status": "not_implemented", "detail": "Grant Hunter lands in slice 6"}


@celery_app.task(name="app.workers.send_communication")
def send_communication(payload: dict | None = None) -> dict:
    return {"status": "not_implemented", "detail": "Communications land in slice 9"}
