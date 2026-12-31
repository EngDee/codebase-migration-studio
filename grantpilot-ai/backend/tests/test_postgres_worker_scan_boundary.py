"""P0 SEC-03: worker scan discovery boundary via SECURITY DEFINER functions."""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
WORKER_URL = os.getenv("GRANTPILOT_WORKER_DATABASE_URL", "")
READY = WORKER_URL.startswith("postgresql") and SUPER_URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_WORKER_DATABASE_URL + GRANTPILOT_DATABASE_URL",
)


@pytest_asyncio.fixture
async def super_engine():
    eng = create_async_engine(SUPER_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def worker_engine():
    eng = create_async_engine(WORKER_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest.mark.asyncio
async def test_definer_lists_claimable_jobs_without_guc(super_engine, worker_engine):
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    job_a = str(uuid.uuid4())
    job_b = str(uuid.uuid4())
    doc_a = str(uuid.uuid4())
    doc_b = str(uuid.uuid4())

    async with _factory(super_engine)() as s:
        for oid, name in ((org_a, "WA"), (org_b, "WB")):
            await s.execute(
                text(
                    "INSERT INTO organisations (id, name) VALUES (:id, :n) "
                    "ON CONFLICT (id) DO NOTHING"
                ),
                {"id": oid, "n": name},
            )
        for did, oid in ((doc_a, org_a), (doc_b, org_b)):
            await s.execute(
                text(
                    "INSERT INTO documents (id, organisation_id, filename, content_type, "
                    "storage_key, content_hash, size_bytes) "
                    "VALUES (:id, :oid, 'f.bin', 'application/octet-stream', :sk, :ch, 1) "
                    "ON CONFLICT (id) DO NOTHING"
                ),
                {"id": did, "oid": oid, "sk": f"k-{did}", "ch": "a" * 64},
            )
        for jid, oid, did in ((job_a, org_a, doc_a), (job_b, org_b, doc_b)):
            await s.execute(
                text(
                    "INSERT INTO document_scan_jobs "
                    "(id, organisation_id, document_id, content_hash, status, attempts) "
                    "VALUES (:id, :oid, :did, :ch, 'pending', 0) "
                    "ON CONFLICT (id) DO NOTHING"
                ),
                {"id": jid, "oid": oid, "did": did, "ch": "a" * 64},
            )
        await s.commit()

    async with _factory(worker_engine)() as w:
        rows = (
            await w.execute(
                text("SELECT job_id, organisation_id FROM grantpilot_list_claimable_scan_jobs(50, 5)")
            )
        ).fetchall()
        found = {str(r[0]): str(r[1]) for r in rows}
        assert job_a in found and found[job_a] == org_a
        assert job_b in found and found[job_b] == org_b

    async with _factory(super_engine)() as s:
        await s.execute(text("DELETE FROM document_scan_jobs WHERE id IN (:a, :b)"), {"a": job_a, "b": job_b})
        await s.execute(text("DELETE FROM documents WHERE id IN (:a, :b)"), {"a": doc_a, "b": doc_b})
        await s.execute(text("DELETE FROM organisations WHERE id IN (:a, :b)"), {"a": org_a, "b": org_b})
        await s.commit()


@pytest.mark.asyncio
async def test_worker_list_scan_candidates_service(super_engine, worker_engine):
    from app.services.document_scan_jobs import list_scan_candidates

    org = str(uuid.uuid4())
    job = str(uuid.uuid4())
    doc = str(uuid.uuid4())

    async with _factory(super_engine)() as s:
        await s.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, 'WB2') ON CONFLICT DO NOTHING"),
            {"id": org},
        )
        await s.execute(
            text(
                "INSERT INTO documents (id, organisation_id, filename, content_type, "
                "storage_key, content_hash, size_bytes) "
                "VALUES (:id, :oid, 'f.bin', 'application/octet-stream', :sk, :ch, 1) "
                "ON CONFLICT DO NOTHING"
            ),
            {"id": doc, "oid": org, "sk": f"k-{doc}", "ch": "b" * 64},
        )
        await s.execute(
            text(
                "INSERT INTO document_scan_jobs "
                "(id, organisation_id, document_id, content_hash, status, attempts) "
                "VALUES (:id, :oid, :did, :ch, 'pending', 0) ON CONFLICT DO NOTHING"
            ),
            {"id": job, "oid": org, "did": doc, "ch": "b" * 64},
        )
        await s.commit()

    async with _factory(worker_engine)() as w:
        candidates = await list_scan_candidates(w, limit=100)
        assert any(jid == job and oid == org for jid, oid in candidates)

    async with _factory(super_engine)() as s:
        await s.execute(text("DELETE FROM document_scan_jobs WHERE id = :id"), {"id": job})
        await s.execute(text("DELETE FROM documents WHERE id = :id"), {"id": doc})
        await s.execute(text("DELETE FROM organisations WHERE id = :id"), {"id": org})
        await s.commit()
