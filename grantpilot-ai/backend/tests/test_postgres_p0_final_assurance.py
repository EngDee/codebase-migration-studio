"""P0 final assurance: R1 retry parity, R2 EXECUTE privileges, R4 worker GUC fail-closed.

Requires real PostgreSQL roles (superuser, grantpilot_app, grantpilot_worker).
Skipped when those DSNs are absent. Not a SQLite substitute.
"""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
WORKER_URL = os.getenv("GRANTPILOT_WORKER_DATABASE_URL", "")
READY = (
    SUPER_URL.startswith("postgresql")
    and APP_URL.startswith("postgresql")
    and WORKER_URL.startswith("postgresql")
)

EXPECTED_HEAD = "20270102_0036"

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires SUPER + APP + WORKER PostgreSQL DSNs",
)


@pytest_asyncio.fixture
async def super_engine():
    eng = create_async_engine(SUPER_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def worker_engine():
    eng = create_async_engine(WORKER_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _seed_job(session, *, org_id, job_id, doc_id, attempts, status="pending"):
    await session.execute(
        text("INSERT INTO organisations (id, name) VALUES (:id, :n) ON CONFLICT (id) DO NOTHING"),
        {"id": org_id, "n": f"org-{org_id[:8]}"},
    )
    await session.execute(
        text(
            "INSERT INTO documents (id, organisation_id, filename, content_type, "
            "storage_key, content_hash, size_bytes) "
            "VALUES (:id, :oid, 'f.bin', 'application/octet-stream', :sk, :ch, 1) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {"id": doc_id, "oid": org_id, "sk": f"k-{doc_id}", "ch": "c" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO document_scan_jobs "
            "(id, organisation_id, document_id, content_hash, status, attempts) "
            "VALUES (:id, :oid, :did, :ch, :st, :att) "
            "ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status, attempts = EXCLUDED.attempts"
        ),
        {"id": job_id, "oid": org_id, "did": doc_id, "ch": "c" * 64, "st": status, "att": attempts},
    )


async def _cleanup(session, org_id, job_ids, doc_ids):
    """Delete children first; remove org only after all docs for that org are gone."""
    if isinstance(job_ids, str):
        job_ids = [job_ids]
    if isinstance(doc_ids, str):
        doc_ids = [doc_ids]
    for jid in job_ids:
        await session.execute(text("DELETE FROM document_scan_jobs WHERE id = :id"), {"id": jid})
    for did in doc_ids:
        await session.execute(text("DELETE FROM documents WHERE id = :id"), {"id": did})
    await session.execute(text("DELETE FROM organisations WHERE id = :id"), {"id": org_id})


@pytest.mark.asyncio
async def test_r1_head_is_0036(super_engine):
    async with _factory(super_engine)() as s:
        rev = (await s.execute(text("SELECT version_num FROM alembic_version"))).scalar()
        assert rev == EXPECTED_HEAD, rev


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "max_att,attempts,expect_found",
    [(5, 0, True), (5, 4, True), (5, 5, False), (3, 2, True), (3, 3, False), (7, 6, True), (7, 7, False)],
)
async def test_r1_claimable_respects_max_attempts(super_engine, worker_engine, max_att, attempts, expect_found):
    org, job, doc = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    async with _factory(super_engine)() as s:
        await _seed_job(s, org_id=org, job_id=job, doc_id=doc, attempts=attempts)
        await s.commit()
    async with _factory(worker_engine)() as w:
        rows = (
            await w.execute(
                text("SELECT job_id FROM grantpilot_list_claimable_scan_jobs(:lim, :max_att)"),
                {"lim": 200, "max_att": max_att},
            )
        ).fetchall()
        ids = {str(r[0]) for r in rows}
        assert (job in ids) is expect_found
    async with _factory(super_engine)() as s:
        await _cleanup(s, org, job, doc)
        await s.commit()


@pytest.mark.asyncio
async def test_r1_service_passes_max_attempts(super_engine, worker_engine, monkeypatch):
    from app.services import document_scan_jobs as mod

    monkeypatch.setattr(mod, "MAX_ATTEMPTS", 3)
    org = str(uuid.uuid4())
    job_ok, job_over = str(uuid.uuid4()), str(uuid.uuid4())
    doc_ok, doc_over = str(uuid.uuid4()), str(uuid.uuid4())
    async with _factory(super_engine)() as s:
        await _seed_job(s, org_id=org, job_id=job_ok, doc_id=doc_ok, attempts=2)
        await _seed_job(s, org_id=org, job_id=job_over, doc_id=doc_over, attempts=3)
        await s.commit()
    async with _factory(worker_engine)() as w:
        ids = {jid for jid, _ in await mod.list_scan_candidates(w, limit=200)}
        assert job_ok in ids and job_over not in ids
    async with _factory(super_engine)() as s:
        await _cleanup(s, org, [job_ok, job_over], [doc_ok, doc_over])
        await s.commit()


@pytest.mark.asyncio
async def test_r2_function_privileges_catalog(super_engine):
    async with _factory(super_engine)() as s:
        for reg in (
            "grantpilot_list_claimable_scan_jobs(integer,integer)",
            "grantpilot_list_stale_scan_jobs(integer,integer)",
        ):
            fn_sig = reg.replace(",", ", ")
            pub = (
                await s.execute(
                    text("SELECT has_function_privilege('public', :fn, 'EXECUTE')"),
                    {"fn": fn_sig},
                )
            ).scalar()
            assert pub is False, fn_sig
            app = (
                await s.execute(
                    text("SELECT has_function_privilege('grantpilot_app', :fn, 'EXECUTE')"),
                    {"fn": fn_sig},
                )
            ).scalar()
            assert app is False, fn_sig
            worker = (
                await s.execute(
                    text("SELECT has_function_privilege('grantpilot_worker', :fn, 'EXECUTE')"),
                    {"fn": fn_sig},
                )
            ).scalar()
            assert worker is True, fn_sig

            row = (
                await s.execute(
                    text(
                        """
                        SELECT p.prosecdef, COALESCE(p.proconfig, ARRAY[]::text[])
                        FROM pg_proc p
                        WHERE p.oid = to_regprocedure(:reg)
                        """
                    ),
                    {"reg": reg},
                )
            ).fetchone()
            assert row is not None, f"missing function {reg}"
            assert row[0] is True, f"not SECURITY DEFINER: {reg}"
            cfg = " ".join(row[1] or [])
            assert "search_path" in cfg, f"search_path not set on {reg}: {cfg!r}"


@pytest.mark.asyncio
async def test_r2_app_execute_denied_at_runtime(app_engine):
    async with _factory(app_engine)() as s:
        with pytest.raises(Exception) as excinfo:
            await s.execute(text("SELECT job_id FROM grantpilot_list_claimable_scan_jobs(10, 5)"))
            await s.commit()
        msg = str(excinfo.value).lower()
        assert "permission" in msg or "denied" in msg or "privilege" in msg


@pytest.mark.asyncio
async def test_r2_worker_execute_allowed(worker_engine):
    async with _factory(worker_engine)() as w:
        rows = (
            await w.execute(text("SELECT job_id FROM grantpilot_list_claimable_scan_jobs(5, 5)"))
        ).fetchall()
        assert isinstance(rows, list)


@pytest.mark.asyncio
async def test_r4_worker_select_update_without_guc(super_engine, worker_engine):
    org, wrong, job, doc = (str(uuid.uuid4()) for _ in range(4))
    async with _factory(super_engine)() as s:
        await _seed_job(s, org_id=org, job_id=job, doc_id=doc, attempts=0)
        await s.commit()
    async with _factory(worker_engine)() as w:
        await w.execute(text("SELECT set_config('app.current_org_id', '', true)"))
        assert (
            await w.execute(text("SELECT id FROM document_scan_jobs WHERE id = :id"), {"id": job})
        ).fetchall() == []
        upd = await w.execute(
            text("UPDATE document_scan_jobs SET last_error = 'x' WHERE id = :id"), {"id": job}
        )
        assert upd.rowcount == 0
        await w.rollback()
        await w.execute(text("SELECT set_config('app.current_org_id', :org, true)"), {"org": wrong})
        assert (
            await w.execute(text("SELECT id FROM document_scan_jobs WHERE id = :id"), {"id": job})
        ).fetchall() == []
        upd2 = await w.execute(
            text("UPDATE document_scan_jobs SET last_error = 'y' WHERE id = :id"), {"id": job}
        )
        assert upd2.rowcount == 0
        await w.rollback()
        await w.execute(text("SELECT set_config('app.current_org_id', :org, true)"), {"org": org})
        assert (
            len(
                (
                    await w.execute(
                        text("SELECT id FROM document_scan_jobs WHERE id = :id"), {"id": job})
                    )
                ).fetchall()
            )
            == 1
        )
        upd3 = await w.execute(
            text("UPDATE document_scan_jobs SET last_error = 'scoped' WHERE id = :id"), {"id": job}
        )
        assert upd3.rowcount == 1
        await w.commit()
    async with _factory(super_engine)() as s:
        await _cleanup(s, org, job, doc)
        await s.commit()
