"""Durable document malware scan jobs (S1-02 / A1 lease fencing).

pending/failed → processing (atomic claim + attempt + lease) → completed/failed.
Stale workers without the current lease_token cannot bind document trust.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import storage as storage_service
from app.models import Document
from app.models_document_scan import DocumentScanAttempt, DocumentScanJob
from app.services.scanner import ScanOutcome, get_scanner
from app.services.scanner.resource_limits import guarded_scan_bytes
from app.services.upload_scan import (
    DOCUMENT_TRUST_POLICY_VERSION,
    SCAN_PENDING,
    apply_scan_result,
    is_production_env,
    upload_scan_enabled,
)

JOB_PENDING = "pending"
JOB_PROCESSING = "processing"
JOB_COMPLETED = "completed"
JOB_FAILED = "failed"
JOB_DEAD = "dead"

ATTEMPT_CLAIMED = "claimed"
ATTEMPT_COMPLETED = "completed"
ATTEMPT_FAILED = "failed"
ATTEMPT_SUPERSEDED = "superseded"

def _positive_int_env(name: str, default: int, *, minimum: int = 1, maximum: int = 100) -> int:
    """Parse positive integer env; clamp to [minimum, maximum]. Invalid → default."""
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if value < minimum:
        return default
    return min(value, maximum)


MAX_ATTEMPTS = _positive_int_env("GRANTPILOT_SCAN_MAX_ATTEMPTS", 5, minimum=1, maximum=100)
STALE_PROCESSING_SECONDS = _positive_int_env(
    "GRANTPILOT_SCAN_STALE_SECONDS", 300, minimum=30, maximum=86400
)
RECOVERY_BATCH = _positive_int_env("GRANTPILOT_SCAN_RECOVERY_BATCH", 50, minimum=1, maximum=500)


def _new_lease() -> str:
    return secrets.token_hex(16)


def _dialect_name(db: AsyncSession) -> str:
    try:
        return db.get_bind().dialect.name
    except Exception:
        if db.bind is not None:
            return db.bind.dialect.name
        return "sqlite"


async def enqueue_document_scan(
    db: AsyncSession,
    *,
    document: Document,
    organisation_id: str,
) -> DocumentScanJob:
    """Create a scan job bound to document id + content_hash + policy (idempotent)."""
    content_hash = document.content_hash or ""
    if not content_hash:
        raise ValueError("Cannot enqueue scan without content_hash")

    policy = DOCUMENT_TRUST_POLICY_VERSION
    existing = (
        await db.execute(
            select(DocumentScanJob).where(
                DocumentScanJob.document_id == document.id,
                DocumentScanJob.content_hash == content_hash,
                DocumentScanJob.policy_version == policy,
                DocumentScanJob.status.in_(
                    [JOB_PENDING, JOB_PROCESSING, JOB_COMPLETED, JOB_FAILED]
                ),
            )
        )
    ).scalar_one_or_none()
    if existing:
        if existing.status == JOB_FAILED and (existing.attempts or 0) < MAX_ATTEMPTS:
            existing.status = JOB_PENDING
            existing.lease_token = None
            existing.last_error = None
            await db.flush()
        return existing

    job = DocumentScanJob(
        organisation_id=organisation_id,
        document_id=document.id,
        content_hash=content_hash,
        status=JOB_PENDING,
        attempts=0,
        policy_version=policy,
    )
    db.add(job)
    if is_production_env() or upload_scan_enabled():
        document.scan_status = SCAN_PENDING
    await db.flush()
    return job


async def claim_scan_job(db: AsyncSession, job_id: str) -> DocumentScanJob | None:
    """Atomically reserve one attempt and issue a unique lease_token.

    Enforces MAX_ATTEMPTS inside the UPDATE. Returns None if not claimable.
    """
    now = datetime.now(timezone.utc)
    lease = _new_lease()
    upd = await db.execute(
        update(DocumentScanJob)
        .where(
            DocumentScanJob.id == job_id,
            DocumentScanJob.status.in_([JOB_PENDING, JOB_FAILED]),
            DocumentScanJob.attempts < MAX_ATTEMPTS,
        )
        .values(
            status=JOB_PROCESSING,
            attempts=DocumentScanJob.attempts + 1,
            lease_token=lease,
            leased_at=now,
            updated_at=now,
            last_error=None,
        )
    )
    if upd.rowcount != 1:
        dead = await db.execute(
            update(DocumentScanJob)
            .where(
                DocumentScanJob.id == job_id,
                DocumentScanJob.status.in_([JOB_PENDING, JOB_FAILED]),
                DocumentScanJob.attempts >= MAX_ATTEMPTS,
            )
            .values(
                status=JOB_DEAD,
                last_error="max_attempts_exhausted",
                lease_token=None,
                updated_at=now,
            )
        )
        if dead.rowcount:
            await db.flush()
        return None

    await db.flush()
    job = await db.get(DocumentScanJob, job_id)
    if job is None:
        return None

    attempt = DocumentScanAttempt(
        id=str(uuid.uuid4()),
        organisation_id=job.organisation_id,
        job_id=job.id,
        attempt_number=job.attempts,
        status=ATTEMPT_CLAIMED,
        worker_lease=job.lease_token,
        leased_at=now,
    )
    db.add(attempt)
    await db.flush()
    return job


async def _complete_with_lease(
    db: AsyncSession,
    job: DocumentScanJob,
    *,
    expected_lease: str,
    final_status: str,
    attempt_status: str,
    outcome: str | None = None,
    detail: str | None = None,
    scanner_id: str | None = None,
    scanner_version: str | None = None,
    signature_version: str | None = None,
    scanned_at: datetime | None = None,
    last_error: str | None = None,
) -> bool:
    """Apply terminal job state only if lease_token still matches (fencing)."""
    now = datetime.now(timezone.utc)
    values: dict[str, Any] = {
        "status": final_status,
        "updated_at": now,
        "lease_token": None,
    }
    if outcome is not None:
        values["outcome"] = outcome
    if detail is not None:
        values["detail"] = detail[:2000] if detail else detail
    if scanner_id is not None:
        values["scanner_id"] = scanner_id
    if scanner_version is not None:
        values["scanner_version"] = scanner_version
    if signature_version is not None:
        values["signature_version"] = signature_version
    if scanned_at is not None:
        values["scanned_at"] = scanned_at
    if last_error is not None:
        values["last_error"] = last_error[:2000] if last_error else last_error

    upd = await db.execute(
        update(DocumentScanJob)
        .where(
            DocumentScanJob.id == job.id,
            DocumentScanJob.status == JOB_PROCESSING,
            DocumentScanJob.lease_token == expected_lease,
        )
        .values(**values)
    )
    if upd.rowcount != 1:
        return False

    attempt = (
        await db.execute(
            select(DocumentScanAttempt).where(
                DocumentScanAttempt.job_id == job.id,
                DocumentScanAttempt.attempt_number == job.attempts,
                DocumentScanAttempt.worker_lease == expected_lease,
            )
        )
    ).scalar_one_or_none()
    if attempt is not None:
        attempt.status = attempt_status
        attempt.outcome = outcome
        attempt.detail = (detail or "")[:2000] if detail else detail
        attempt.scanner_id = scanner_id
        attempt.scanner_version = scanner_version
        attempt.signature_version = signature_version

    await db.flush()
    await db.refresh(job)
    return True


async def reclaim_stale_scan_jobs(db: AsyncSession) -> int:
    """Mark stale processing jobs failed under their organisation GUC.

    On PostgreSQL, candidate discovery uses SECURITY DEFINER
    grantpilot_list_stale_scan_jobs (migration 0033) so the worker role
    does not need USING (true) on document_scan_jobs.
    """
    from sqlalchemy import text as sa_text

    dialect = _dialect_name(db)
    now = datetime.now(timezone.utc)
    n = 0

    if dialect == "postgresql":
        rows = (
            await db.execute(
                sa_text(
                    "SELECT job_id, organisation_id "
                    "FROM grantpilot_list_stale_scan_jobs(:stale, :lim)"
                ),
                {"stale": STALE_PROCESSING_SECONDS, "lim": RECOVERY_BATCH},
            )
        ).fetchall()
        candidates = [(str(r[0]), str(r[1])) for r in rows]
    else:
        cutoff = now - timedelta(seconds=STALE_PROCESSING_SECONDS)
        jobs = (
            await db.execute(
                select(DocumentScanJob).where(
                    DocumentScanJob.status == JOB_PROCESSING,
                    DocumentScanJob.leased_at < cutoff,
                )
            )
        ).scalars().all()
        candidates = [(str(j.id), str(j.organisation_id)) for j in jobs]

    from app.db import set_tenant_guc

    for job_id, org_id in candidates:
        await set_tenant_guc(db, org_id)
        job = await db.get(DocumentScanJob, job_id)
        if job is None or job.status != JOB_PROCESSING:
            continue
        lease = job.lease_token
        job.status = JOB_FAILED
        job.last_error = "stale_processing_reclaimed"
        job.lease_token = None
        job.updated_at = now
        if lease:
            att = (
                await db.execute(
                    select(DocumentScanAttempt).where(
                        DocumentScanAttempt.job_id == job.id,
                        DocumentScanAttempt.worker_lease == lease,
                        DocumentScanAttempt.status == ATTEMPT_CLAIMED,
                    )
                )
            ).scalar_one_or_none()
            if att is not None:
                att.status = ATTEMPT_SUPERSEDED
                att.detail = "stale_processing_reclaimed"
        n += 1
    await db.flush()
    return n


async def list_scan_candidates(
    db: AsyncSession, *, limit: int = RECOVERY_BATCH
) -> list[tuple[str, str]]:
    """Return (job_id, organisation_id) for claimable scan jobs.

    PostgreSQL path uses SECURITY DEFINER discovery (no USING true required).
    SQLite / non-Postgres keeps the direct ORM query for unit tests.
    """
    from sqlalchemy import text as sa_text

    dialect = _dialect_name(db)
    if dialect == "postgresql":
        rows = (
            await db.execute(
                sa_text(
                    "SELECT job_id, organisation_id "
                    "FROM grantpilot_list_claimable_scan_jobs(:lim, :max_att)"
                ),
                {"lim": limit, "max_att": MAX_ATTEMPTS},
            )
        ).fetchall()
        return [(str(r[0]), str(r[1])) for r in rows]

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
    """Claim, read storage bytes, scan, bind verdict only with valid lease."""
    if expected_organisation_id:
        from app.db import set_tenant_guc

        await set_tenant_guc(db, expected_organisation_id)

    job = await claim_scan_job(db, job_id)
    if not job:
        current = await db.get(DocumentScanJob, job_id)
        if current and current.status == JOB_COMPLETED:
            return {"status": "already_completed", "job_id": job_id}
        if current and current.status == JOB_DEAD:
            return {"status": JOB_DEAD, "job_id": job_id, "detail": "max_attempts_exhausted"}
        return {"status": "not_claimable", "job_id": job_id}

    lease = job.lease_token or ""
    attempt_number = job.attempts

    if expected_organisation_id and job.organisation_id != expected_organisation_id:
        ok = await _complete_with_lease(
            db,
            job,
            expected_lease=lease,
            final_status=JOB_FAILED,
            attempt_status=ATTEMPT_FAILED,
            last_error="organisation_context_mismatch",
            detail="organisation_context_mismatch",
        )
        return {
            "status": JOB_FAILED if ok else "lease_lost",
            "detail": "organisation_context_mismatch",
            "job_id": job_id,
        }

    from app.db import set_tenant_guc

    await set_tenant_guc(db, job.organisation_id)

    doc = await db.get(Document, job.document_id)
    if not doc or doc.organisation_id != job.organisation_id:
        ok = await _complete_with_lease(
            db,
            job,
            expected_lease=lease,
            final_status=JOB_FAILED,
            attempt_status=ATTEMPT_FAILED,
            last_error="document_not_found",
            detail="document_not_found",
        )
        return {
            "status": JOB_FAILED if ok else "lease_lost",
            "detail": "document_not_found",
            "job_id": job_id,
        }

    if (doc.content_hash or "") != job.content_hash:
        ok = await _complete_with_lease(
            db,
            job,
            expected_lease=lease,
            final_status=JOB_FAILED,
            attempt_status=ATTEMPT_FAILED,
            last_error="content_hash_mismatch_stale_job",
            detail="content_hash_mismatch_stale_job",
        )
        return {
            "status": JOB_FAILED if ok else "lease_lost",
            "detail": "content_hash_mismatch_stale_job",
            "job_id": job_id,
        }

    try:
        data = storage_service.get_backend().get_bytes(job.organisation_id, doc.storage_key)
    except Exception as exc:  # noqa: BLE001
        ok = await _complete_with_lease(
            db,
            job,
            expected_lease=lease,
            final_status=JOB_FAILED,
            attempt_status=ATTEMPT_FAILED,
            last_error=f"storage_read:{exc}",
            detail=str(exc),
        )
        return {
            "status": JOB_FAILED if ok else "lease_lost",
            "detail": str(exc),
            "job_id": job_id,
        }

    actual_hash = hashlib.sha256(data).hexdigest()
    if actual_hash != job.content_hash:
        ok = await _complete_with_lease(
            db,
            job,
            expected_lease=lease,
            final_status=JOB_FAILED,
            attempt_status=ATTEMPT_FAILED,
            last_error="storage_hash_mismatch",
            detail="storage_hash_mismatch",
        )
        return {
            "status": JOB_FAILED if ok else "lease_lost",
            "detail": "storage_hash_mismatch",
            "job_id": job_id,
        }

    await db.refresh(job)
    if job.status != JOB_PROCESSING or job.lease_token != lease:
        return {
            "status": "lease_lost",
            "job_id": job_id,
            "attempt": attempt_number,
            "detail": "lease_superseded_before_scan",
        }

    engine = scanner or get_scanner()
    verdict = guarded_scan_bytes(
        data, content_hash=job.content_hash, scanner=engine
    )

    if verdict.outcome == ScanOutcome.CLEAN:
        ok = await _complete_with_lease(
            db,
            job,
            expected_lease=lease,
            final_status=JOB_COMPLETED,
            attempt_status=ATTEMPT_COMPLETED,
            outcome=verdict.outcome.value,
            detail=verdict.detail,
            scanner_id=verdict.scanner_id,
            scanner_version=verdict.scanner_version,
            signature_version=verdict.signature_version,
            scanned_at=verdict.scanned_at,
        )
        if not ok:
            return {"status": "lease_lost", "job_id": job_id, "detail": "lease_lost_on_complete"}
        apply_scan_result(doc, clean=True, result=f"{verdict.scanner_id}:clean")
        await db.flush()
        return {
            "status": JOB_COMPLETED,
            "job_id": job.id,
            "outcome": verdict.outcome.value,
            "document_id": doc.id,
            "scan_status": doc.scan_status,
            "scanner_id": verdict.scanner_id,
            "attempt": attempt_number,
            "lease": lease,
        }

    if verdict.outcome == ScanOutcome.INFECTED:
        ok = await _complete_with_lease(
            db,
            job,
            expected_lease=lease,
            final_status=JOB_COMPLETED,
            attempt_status=ATTEMPT_COMPLETED,
            outcome=verdict.outcome.value,
            detail=verdict.detail,
            scanner_id=verdict.scanner_id,
            scanner_version=verdict.scanner_version,
            signature_version=verdict.signature_version,
            scanned_at=verdict.scanned_at,
        )
        if not ok:
            return {"status": "lease_lost", "job_id": job_id, "detail": "lease_lost_on_complete"}
        apply_scan_result(doc, clean=False, result=(verdict.detail or "infected")[:64])
        await db.flush()
        return {
            "status": JOB_COMPLETED,
            "job_id": job.id,
            "outcome": verdict.outcome.value,
            "document_id": doc.id,
            "scan_status": doc.scan_status,
            "scanner_id": verdict.scanner_id,
            "attempt": attempt_number,
        }

    doc.scan_status = SCAN_PENDING
    ok = await _complete_with_lease(
        db,
        job,
        expected_lease=lease,
        final_status=JOB_FAILED,
        attempt_status=ATTEMPT_FAILED,
        outcome=verdict.outcome.value,
        detail=verdict.detail,
        scanner_id=verdict.scanner_id,
        scanner_version=verdict.scanner_version,
        signature_version=verdict.signature_version,
        scanned_at=verdict.scanned_at,
        last_error=f"fail_closed:{verdict.outcome.value}:{verdict.detail or ''}",
    )
    await db.flush()
    return {
        "status": JOB_FAILED if ok else "lease_lost",
        "job_id": job.id,
        "outcome": verdict.outcome.value,
        "document_id": doc.id,
        "scan_status": doc.scan_status,
        "scanner_id": verdict.scanner_id,
        "attempt": attempt_number,
    }


def dispatch_scan_task(job_id: str, organisation_id: str) -> dict[str, Any]:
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
