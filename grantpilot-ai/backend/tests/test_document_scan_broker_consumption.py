"""Broker-backed document_scan consumption proof.

Not satisfied by:
- queue listed in docker-compose
- Celery task_routes mapping alone
- inline / ALWAYS_EAGER process_document_scan
- SQLite unit tests calling process_scan_job directly

Requires a reachable Redis broker. Spawns a real Celery worker subscribed
to the document_scan queue, publishes via .delay(), and asserts the worker
executed the task (job leaves pending; attempt row exists).
"""
from __future__ import annotations

import hashlib
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
import pytest_asyncio

from app.config import get_settings, reload_settings
from app.db import Base, SessionLocal, engine, init_db
from app.models import Document, Organisation
from app.models_document_scan import DocumentScanAttempt, DocumentScanJob
from app.services.document_scan_jobs import JOB_FAILED, JOB_PENDING
from app.services.upload_scan import SCAN_PENDING
from app import storage as storage_service


def _redis_reachable(url: str) -> bool:
    """Best-effort TCP check for redis://host:port/..."""
    try:
        # redis://[:password@]host:port/db
        rest = url.split("://", 1)[-1]
        hostport = rest.split("@")[-1].split("/")[0]
        if ":" in hostport:
            host, port_s = hostport.rsplit(":", 1)
            port = int(port_s)
        else:
            host, port = hostport, 6379
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


REDIS_URL = os.getenv("GRANTPILOT_REDIS_URL", "redis://127.0.0.1:6379/0")
BROKER_READY = _redis_reachable(REDIS_URL)

pytestmark = pytest.mark.skipif(
    not BROKER_READY,
    reason=f"Redis broker not reachable at {REDIS_URL}; broker consumption proof skipped",
)


@pytest.fixture
def broker_workspace(tmp_path, monkeypatch):
    db_path = tmp_path / "scan_broker.sqlite"
    storage_root = tmp_path / "store"
    storage_root.mkdir()
    db_url = f"sqlite+aiosqlite:///{db_path}"

    # Must NOT use GRANTPILOT_ENV=test or ALWAYS_EAGER — that forces inline dispatch.
    monkeypatch.setenv("GRANTPILOT_DATABASE_URL", db_url)
    monkeypatch.setenv("GRANTPILOT_REDIS_URL", REDIS_URL)
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "broker-proof-jwt-secret-not-for-prod-xx")
    monkeypatch.setenv(
        "GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "broker-proof-settings-encryption-key!!"
    )
    monkeypatch.setenv("GRANTPILOT_STORAGE_ROOT", str(storage_root))
    monkeypatch.setenv("GRANTPILOT_SCANNER_BACKEND", "unavailable")
    monkeypatch.setenv("GRANTPILOT_UPLOAD_SCAN_ENABLED", "true")
    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    monkeypatch.delenv("GRANTPILOT_CELERY_TASK_ALWAYS_EAGER", raising=False)

    reload_settings()
    storage_service.get_backend.cache_clear()
    get_settings.cache_clear()

    yield {
        "db_url": db_url,
        "db_path": str(db_path),
        "storage_root": str(storage_root),
        "redis_url": REDIS_URL,
    }

    storage_service.get_backend.cache_clear()
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def prepared_db(broker_workspace):
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _seed_pending_job(data: bytes = b"broker-scan-payload-clean-ish") -> dict:
    async with SessionLocal() as db:
        org = Organisation(id=str(uuid.uuid4()), name="Broker Scan Org")
        db.add(org)
        await db.flush()
        content_hash = hashlib.sha256(data).hexdigest()
        storage_key = f"{org.id}/broker-scan.bin"
        storage_service.get_backend().put_bytes(
            org.id, storage_key, data, "application/octet-stream"
        )
        doc = Document(
            id=str(uuid.uuid4()),
            organisation_id=org.id,
            filename="broker-scan.bin",
            category="other",
            size_bytes=len(data),
            storage_key=storage_key,
            content_hash=content_hash,
            scan_status=SCAN_PENDING,
        )
        db.add(doc)
        await db.flush()
        from app.services.document_scan_jobs import enqueue_document_scan

        job = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        await db.commit()
        assert job.status == JOB_PENDING
        return {
            "job_id": job.id,
            "org_id": org.id,
            "document_id": doc.id,
            "content_hash": content_hash,
        }


def _worker_env(workspace: dict) -> dict:
    env = os.environ.copy()
    env["GRANTPILOT_DATABASE_URL"] = workspace["db_url"]
    env["GRANTPILOT_REDIS_URL"] = workspace["redis_url"]
    env["GRANTPILOT_STORAGE_ROOT"] = workspace["storage_root"]
    env["GRANTPILOT_SCANNER_BACKEND"] = "unavailable"
    env["GRANTPILOT_UPLOAD_SCAN_ENABLED"] = "true"
    env["GRANTPILOT_ENV"] = "development"
    env["GRANTPILOT_JWT_SECRET"] = "broker-proof-jwt-secret-not-for-prod-xx"
    env["GRANTPILOT_SETTINGS_ENCRYPTION_KEY"] = (
        "broker-proof-settings-encryption-key!!"
    )
    env.pop("GRANTPILOT_CELERY_TASK_ALWAYS_EAGER", None)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    return env


@pytest.mark.asyncio
async def test_document_scan_task_published_consumed_and_executed(
    broker_workspace, prepared_db
):
    """Publish to document_scan → live worker consumes → job is processed."""
    seeded = await _seed_pending_job()
    job_id = seeded["job_id"]
    org_id = seeded["org_id"]

    env = _worker_env(broker_workspace)
    worker = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "app.workers.celery_app",
            "worker",
            "-Q",
            "document_scan",
            "-c",
            "1",
            "-l",
            "INFO",
            "--without-heartbeat",
            "--without-mingle",
            "--without-gossip",
        ],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        # Allow worker to register with broker.
        time.sleep(3)
        assert worker.poll() is None, (
            f"Celery worker exited early: {(worker.stdout.read() if worker.stdout else '')[:2000]}"
        )

        # Import after env is set so celery_app picks up Redis URL.
        from app.workers import celery_app, process_document_scan

        # Prove routing: task is bound to document_scan queue.
        route = (celery_app.conf.task_routes or {}).get("app.workers.process_document_scan")
        assert route is not None, "process_document_scan must be routed"
        assert route.get("queue") == "document_scan", route

        # Publish via broker — not .apply() / not inline helper.
        async_result = process_document_scan.delay(
            {"job_id": job_id, "organisation_id": org_id}
        )
        assert async_result.id, "Celery did not assign a task id (broker publish failed)"

        # Block until worker executes (timeout proves we are not eager-inline-only).
        task_result = async_result.get(timeout=60)
        assert isinstance(task_result, dict), task_result
        # unavailable scanner → fail-closed JOB_FAILED; still proves execution.
        assert task_result.get("status") in (
            JOB_FAILED,
            "failed",
            "completed",
            "already_completed",
        ), task_result
        assert task_result.get("job_id") == job_id

        async with SessionLocal() as db:
            job = await db.get(DocumentScanJob, job_id)
            assert job is not None
            assert job.status != JOB_PENDING, (
                "job still pending — worker did not process the task"
            )
            assert job.status in (JOB_FAILED, "completed"), job.status
            attempts = (
                await db.execute(
                    __import__("sqlalchemy", fromlist=["select"]).select(
                        DocumentScanAttempt
                    ).where(DocumentScanAttempt.job_id == job_id)
                )
            ).scalars().all()
            assert len(attempts) >= 1, "no scan attempt row — claim never ran"
            assert attempts[0].attempt_number >= 1
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait(timeout=5)
