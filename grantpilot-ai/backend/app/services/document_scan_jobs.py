"""Durable document malware scan jobs (S1-02 Phase C).

Mirrors the email outbox pattern: pending → processing → completed/failed,
with stale-processing reclaim for worker crash recovery.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import storage as storage_service
from app.models import Document, DocumentScanJob
from app.services.scanner import ScanOutcome, get_scanner
from app.services.upload_scan import (
    DOCUMENT_TRUST_POLICY_VERSION,
    SCAN_PENDING,
    apply_scan_result,
)

JOB_PENDING = "pending"
JOB_PROCESSING = "processing"
JOB_COMPLETED = "completed"
JOB_FAILED = "failed"

MAX_ATTEMPTS = int(os.getenv("GRANTPILOT_SCAN_MAX_ATTEMPTS", "5"))
STALE_PROCESSING_SECONDS = int(os.getenv("GRANTPILOT_SCAN_STALE_SECONDS", "300"))
RECOVERY_BATCH = int(os.getenv("GRANTPILOT_SCAN_RECOVERY_BATCH", "50"))


async def enqueue_document_scan(
    db: AsyncSession,
    *,
    document: Document,
    organisation_id: str,
) -> DocumentScanJob:
    """Create a scan job bound to document id + content_hash (idempotent)."""
    content_hash = document.content_hash or ""
    if not content_hash:
        raise ValueError("Cannot enqueue scan without content_hash")

    existing = (
        await db.execute(
            select(DocumentScanJob).where(
                DocumentScanJob.document_id == document.id,
                DocumentScanJob.content_hash == content_hash,
                DocumentScanJob.status.in_([JOB_PENDING, JOB_PROCESSING, JOB_COMPLETED]),
            )
        )
    ).scalar_one_or_none()
    if existing:
        return existing

    job = DocumentScanJob(
        organisation_id=organisation_id,
        document_id=document.id,
        content_hash=content_hash,
        status=JOB_PENDING,
        attempts=0,
        policy_version=DOCUMENT_TRUST_POLICY_VERSION,
    )
    db.add(job)
    # Ensure document remains pending until job completes
    if not document.scan_status or document.scan_status == "available":
        # Only force pending when a real scan path is expected
        from app.services.upload_scan import upload_scan_enabled, is_production_env

        if is_production_env() or upload_scan_enabled():
            document.scan_status = SCAN_PENDING
    await db.flush()
    return job


async def claim_scan_job(db: AsyncSession, job_id: str) -> DocumentScanJob | None:
    now = datetime.now(timezone.utc)
    upd = await db.execute(
        update(DocumentScanJob)
        .where(
            DocumentScanJob.id == job_id,
            DocumentScanJob.status.in_([JOB_PENDING, JOB_FAILED]),
        )
        .values(status=JOB_PROCESSING, updated_at=now, leased_at=now)
    )
    if upd.rowcount != 1:
        return None
    await db.flush()
    return await db.get(DocumentScanJob, job_id)


async def reclaim_stale_scan_jobs(db: AsyncSession) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=STALE_PROCESSING_SECONDS)
    upd = await db.execute(
        update(DocumentScanJob)
        .where(
            DocumentScanJob.status == JOB_PROCESSING,
            DocumentScanJob.leased_at < cutoff,
        )
        .values(
            status=JOB_FAILED,
            last_error="stale_processing_reclaimed",
            updated_at=datetime.now(timezone.utc),
        )
    )
    await db.flush()
    return int(upd.rowcount or 0)


async def list_scan_candidates(
    db: AsyncSession, *, limit: int = RECOVERY_BATCH
) -> list[tuple[str, str]]:
    result = await db.execute(
        select(DocumentScanJob.id, DocumentScanJob.organisation_id)
        .where(DocumentScanJob.status.in_([JOB_PENDING, JOB_FAILED]))
        .where(DocumentScanJob.attempts < MAX_ATTEMPTS)
        .order_by(DocumentScanJob.created_at.asc())
        .limit(limit)
    )
    return [(str(r[0]), str(r[1])) for r in result.fetchall()]


async def process_scan_job(
    db: AsyncSession,
    job_id: str,
    *,
    expected_organisation_id: str | None = None,
    scanner=None,
) -> dict[str, Any]:
    """Claim, read storage bytes, scan, bind verdict to document."""
    if expected_organisation_id:
        from app.db import set_tenant_guc

        await set_tenant_guc(db, expected_organisation_id)

    job = await claim_scan_job(db, job_id)
    if not job:
        current = await db.get(DocumentScanJob, job_id)
        if current and current.status == JOB_COMPLETED:
            return {"status": "already_completed", "job_id": job_id}
        return {"status": "not_claimable", "job_id": job_id}

    if expected_organisation_id and job.organisation_id != expected_organisation_id:
        job.status = JOB_FAILED
        job.last_error = "organisation_context_mismatch"
        job.attempts = (job.attempts or 0) + 1
        job.updated_at = datetime.now(timezone.utc)
        await db.flush()
        return {"status": JOB_FAILED, "detail": "organisation_context_mismatch"}

    from app.db import set_tenant_guc

    await set_tenant_guc(db, job.organisation_id)

    doc = await db.get(Document, job.document_id)
    if not doc or doc.organisation_id != job.organisation_id:
        job.status = JOB_FAILED
        job.last_error = "document_not_found"
        job.attempts = (job.attempts or 0) + 1
        job.updated_at = datetime.now(timezone.utc)
        await db.flush()
        return {"status": JOB_FAILED, "detail": "document_not_found"}

    if (doc.content_hash or "") != job.content_hash:
        job.status = JOB_FAILED
        job.last_error = "content_hash_mismatch_stale_job"
        job.attempts = (job.attempts or 0) + 1
        job.updated_at = datetime.now(timezone.utc)
        await db.flush()
        return {"status": JOB_FAILED, "detail": "content_hash_mismatch_stale_job"}

    try:
        data = storage_service.get_backend().get_bytes(job.organisation_id, doc.storage_key)
    except Exception as exc:  # noqa: BLE001
        job.attempts = (job.attempts or 0) + 1
        job.last_error = f"storage_read:{exc}"[:2000]
        job.status = JOB_FAILED if job.attempts >= MAX_ATTEMPTS else JOB_FAILED
        job.updated_at = datetime.now(timezone.utc)
        await db.flush()
        return {"status": JOB_FAILED, "detail": str(exc)}

    import hashlib

    actual_hash = hashlib.sha256(data).hexdigest()
    if actual_hash != job.content_hash:
        job.status = JOB_FAILED
        job.last_error = "storage_hash_mismatch"
        job.attempts = (job.attempts or 0) + 1
        job.updated_at = datetime.now(timezone.utc)
        await db.flush()
        return {"status": JOB_FAILED, "detail": "storage_hash_mismatch"}

    engine = scanner or get_scanner()
    verdict = engine.scan_bytes(data, content_hash=job.content_hash)

    job.attempts = (job.attempts or 0) + 1
    job.scanner_id = verdict.scanner_id
    job.scanner_version = verdict.scanner_version
    job.signature_version = verdict.signature_version
    job.outcome = verdict.outcome.value
    job.detail = (verdict.detail or "")[:2000]
    job.scanned_at = verdict.scanned_at
    job.policy_version = verdict.policy_version
    job.updated_at = datetime.now(timezone.utc)

    if verdict.outcome == ScanOutcome.CLEAN:
        apply_scan_result(doc, clean=True, result=f"{verdict.scanner_id}:clean")
        job.status = JOB_COMPLETED
    elif verdict.outcome == ScanOutcome.INFECTED:
        apply_scan_result(doc, clean=False, result=(verdict.detail or "infected")[:64])
        job.status = JOB_COMPLETED
    else:
        # Fail closed — leave document pending_scan; mark job failed for retry
        doc.scan_status = SCAN_PENDING
        job.status = JOB_FAILED
        job.last_error = f"fail_closed:{verdict.outcome.value}:{verdict.detail or ''}"[:2000]

    await db.flush()
    return {
        "status": job.status,
        "job_id": job.id,
        "outcome": verdict.outcome.value,
        "document_id": doc.id,
        "scan_status": doc.scan_status,
        "scanner_id": verdict.scanner_id,
    }


def dispatch_scan_task(job_id: str, organisation_id: str) -> dict[str, Any]:
    """Enqueue Celery scan task after commit; inline in test/eager mode."""
    env = (os.getenv("GRANTPILOT_ENV") or "development").lower()
    eager = os.getenv("GRANTPILOT_CELERY_TASK_ALWAYS_EAGER", "").lower() in (
        "1",
        "true",
        "yes",
    )
    if env == "test" or eager:
        from app.workers import process_document_scan

        result = process_document_scan(
            {"job_id": job_id, "organisation_id": organisation_id}
        )
        return {"dispatch": "inline", "result": result, "job_id": job_id}

    try:
        from app.workers import process_document_scan

        async_result = process_document_scan.delay(
            {"job_id": job_id, "organisation_id": organisation_id}
        )
        return {
            "dispatch": "celery",
            "task_id": getattr(async_result, "id", None),
            "job_id": job_id,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "dispatch": "deferred_recovery",
            "detail": str(exc)[:500],
            "job_id": job_id,
        }
