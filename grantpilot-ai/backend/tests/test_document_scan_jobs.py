"""S1-02 durable document scan jobs — adversarial matrix (no live clamd required)."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from app.config import get_settings, reload_settings
from app.db import Base, SessionLocal, engine, init_db
from app.models import Document, Organisation
from app.models_document_scan import DocumentScanJob
from app.services.document_scan_jobs import (
    JOB_COMPLETED,
    JOB_FAILED,
    JOB_PENDING,
    JOB_PROCESSING,
    claim_scan_job,
    enqueue_document_scan,
    process_scan_job,
    reclaim_stale_scan_jobs,
)
from app.services.scanner.protocol import ScanOutcome, ScanVerdict
from app.services.upload_scan import SCAN_AVAILABLE, SCAN_PENDING, SCAN_QUARANTINED
from app import storage as storage_service


def _base_env(monkeypatch, **extra):
    monkeypatch.setenv("GRANTPILOT_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "test-jwt-secret-not-for-production-use-xx")
    monkeypatch.setenv(
        "GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "test-settings-encryption-key-32b!!"
    )
    monkeypatch.setenv("GRANTPILOT_SCANNER_BACKEND", "unavailable")
    monkeypatch.setenv("GRANTPILOT_UPLOAD_SCAN_ENABLED", "true")
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    for k, v in extra.items():
        monkeypatch.setenv(k, v)
    reload_settings()
    storage_service.get_backend.cache_clear()


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    _base_env(monkeypatch, GRANTPILOT_STORAGE_ROOT=str(tmp_path / "store"))
    yield
    # Do not reload_settings here — monkeypatch still holds patched env.
    # conftest clears the cache after all fixture teardowns complete.
    storage_service.get_backend.cache_clear()
    get_settings.cache_clear()


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


class _ScriptedScanner:
    def __init__(self, outcome: ScanOutcome, detail: str = ""):
        self.outcome = outcome
        self.detail = detail
        self.calls = 0

    def identity(self) -> str:
        return "scripted"

    def scan_bytes(self, data: bytes, *, content_hash: str) -> ScanVerdict:
        self.calls += 1
        return ScanVerdict(
            outcome=self.outcome,
            content_hash=content_hash,
            scanner_id="scripted",
            scanner_version="test",
            signature_version="0",
            detail=self.detail or self.outcome.value,
        )


async def _seed_doc_with_bytes(db, data: bytes) -> tuple[Organisation, Document]:
    org = Organisation(id=str(uuid.uuid4()), name="Scan Org")
    db.add(org)
    await db.flush()
    content_hash = hashlib.sha256(data).hexdigest()
    storage_key = f"{org.id}/scan-doc.bin"
    storage_service.get_backend().put_bytes(org.id, storage_key, data, "application/octet-stream")
    doc = Document(
        id=str(uuid.uuid4()),
        organisation_id=org.id,
        filename="scan-doc.bin",
        category="other",
        size_bytes=len(data),
        storage_key=storage_key,
        content_hash=content_hash,
        scan_status=SCAN_PENDING,
    )
    db.add(doc)
    await db.flush()
    return org, doc


@pytest.mark.asyncio
async def test_enqueue_idempotent_same_hash():
    async with SessionLocal() as db:
        org, doc = await _seed_doc_with_bytes(db, b"clean-bytes-aaa")
        j1 = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        j2 = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        await db.commit()
        assert j1.id == j2.id
        assert j1.status == JOB_PENDING


@pytest.mark.asyncio
async def test_process_clean_binds_and_marks_available():
    data = b"perfectly-clean-content"
    scanner = _ScriptedScanner(ScanOutcome.CLEAN, detail="stream: OK")
    async with SessionLocal() as db:
        org, doc = await _seed_doc_with_bytes(db, data)
        job = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        await db.commit()
        job_id = job.id

    async with SessionLocal() as db:
        result = await process_scan_job(db, job_id, scanner=scanner)
        await db.commit()
        assert result["status"] == JOB_COMPLETED
        assert result["outcome"] == ScanOutcome.CLEAN.value
        doc2 = await db.get(Document, result["document_id"])
        assert doc2.scan_status == SCAN_AVAILABLE
        assert doc2.scan_content_hash == doc2.content_hash
        assert "scripted:clean" in (doc2.scan_result or "")


@pytest.mark.asyncio
async def test_process_infected_quarantines():
    data = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    scanner = _ScriptedScanner(ScanOutcome.INFECTED, detail="stream: Eicar-Test-Signature FOUND")
    async with SessionLocal() as db:
        org, doc = await _seed_doc_with_bytes(db, data)
        job = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        await db.commit()
        job_id = job.id

    async with SessionLocal() as db:
        result = await process_scan_job(db, job_id, scanner=scanner)
        await db.commit()
        assert result["status"] == JOB_COMPLETED
        assert result["outcome"] == ScanOutcome.INFECTED.value
        doc2 = await db.get(Document, result["document_id"])
        assert doc2.scan_status == SCAN_QUARANTINED


@pytest.mark.asyncio
async def test_unavailable_fail_closed_keeps_pending():
    scanner = _ScriptedScanner(ScanOutcome.UNAVAILABLE, detail="down")
    async with SessionLocal() as db:
        org, doc = await _seed_doc_with_bytes(db, b"maybe-clean")
        job = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        await db.commit()
        job_id = job.id

    async with SessionLocal() as db:
        result = await process_scan_job(db, job_id, scanner=scanner)
        await db.commit()
        assert result["status"] == JOB_FAILED
        assert result["outcome"] == ScanOutcome.UNAVAILABLE.value
        doc2 = await db.get(Document, result["document_id"])
        assert doc2.scan_status == SCAN_PENDING
        assert doc2.scan_content_hash is None or doc2.scan_status != SCAN_AVAILABLE


@pytest.mark.asyncio
async def test_storage_hash_mismatch_fails_closed():
    scanner = _ScriptedScanner(ScanOutcome.CLEAN)
    async with SessionLocal() as db:
        org, doc = await _seed_doc_with_bytes(db, b"original")
        job = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        # Mutate stored bytes without updating content_hash / job binding.
        storage_service.get_backend().put_bytes(
            org.id, doc.storage_key, b"mutated-payload", "application/octet-stream"
        )
        await db.commit()
        job_id = job.id

    async with SessionLocal() as db:
        result = await process_scan_job(db, job_id, scanner=scanner)
        await db.commit()
        assert result["status"] == JOB_FAILED
        assert result["detail"] == "storage_hash_mismatch"
        assert scanner.calls == 0
        job_row = await db.get(DocumentScanJob, job_id)
        doc2 = await db.get(Document, job_row.document_id)
        assert doc2.scan_status == SCAN_PENDING


@pytest.mark.asyncio
async def test_stale_processing_reclaim():
    async with SessionLocal() as db:
        org, doc = await _seed_doc_with_bytes(db, b"stale")
        job = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        job.status = JOB_PROCESSING
        job.leased_at = datetime.now(timezone.utc) - timedelta(hours=2)
        await db.commit()
        job_id = job.id

        n = await reclaim_stale_scan_jobs(db)
        await db.commit()
        assert n == 1
        # Bulk UPDATE does not sync identity-map attributes; expire and re-load.
        db.expire_all()  # sync API — do not await
        refreshed = await db.get(DocumentScanJob, job_id)
        assert refreshed is not None
        assert refreshed.status == JOB_FAILED
        assert "stale" in (refreshed.last_error or "")


@pytest.mark.asyncio
async def test_concurrent_claim_only_one_wins():
    async with SessionLocal() as db:
        org, doc = await _seed_doc_with_bytes(db, b"race")
        job = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        await db.commit()
        job_id = job.id

    async with SessionLocal() as db1:
        claimed1 = await claim_scan_job(db1, job_id)
        await db1.commit()
        assert claimed1 is not None
        assert claimed1.status == JOB_PROCESSING

    async with SessionLocal() as db2:
        claimed2 = await claim_scan_job(db2, job_id)
        await db2.commit()
        assert claimed2 is None


@pytest.mark.asyncio
async def test_already_completed_not_reprocessed():
    scanner = _ScriptedScanner(ScanOutcome.CLEAN)
    async with SessionLocal() as db:
        org, doc = await _seed_doc_with_bytes(db, b"once")
        job = await enqueue_document_scan(db, document=doc, organisation_id=org.id)
        await db.commit()
        job_id = job.id

    async with SessionLocal() as db:
        r1 = await process_scan_job(db, job_id, scanner=scanner)
        await db.commit()
        assert r1["status"] == JOB_COMPLETED

    async with SessionLocal() as db:
        r2 = await process_scan_job(db, job_id, scanner=scanner)
        await db.commit()
        assert r2["status"] == "already_completed"
        assert scanner.calls == 1
