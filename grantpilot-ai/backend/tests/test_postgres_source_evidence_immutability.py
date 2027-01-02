"""S1-04 Phase B: runtime roles cannot UPDATE/DELETE/TRUNCATE source_evidence."""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
WORKER_URL = os.getenv("GRANTPILOT_WORKER_DATABASE_URL", "")
SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")

READY = APP_URL.startswith("postgresql") and WORKER_URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL + GRANTPILOT_WORKER_DATABASE_URL",
)

TABLE = "source_evidence"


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


@pytest_asyncio.fixture
async def super_engine():
    if not SUPER_URL.startswith("postgresql"):
        pytest.skip("GRANTPILOT_DATABASE_URL required")
    eng = create_async_engine(SUPER_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest.mark.asyncio
async def test_source_evidence_trigger_exists(super_engine):
    factory = _factory(super_engine)
    async with factory() as session:
        name = (
            await session.execute(
                text(
                    "SELECT tgname FROM pg_trigger t "
                    "JOIN pg_class c ON c.oid = t.tgrelid "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relname = 'source_evidence' "
                    "AND NOT t.tgisinternal AND tgname = 'source_evidence_immutable'"
                )
            )
        ).scalar()
        assert name == "source_evidence_immutable"


@pytest.mark.asyncio
async def test_app_privileges_on_source_evidence(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, :t, 'SELECT')"),
                {"t": TABLE},
            )
        ).scalar() is True
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, :t, 'INSERT')"),
                {"t": TABLE},
            )
        ).scalar() is True
        for priv in ("UPDATE", "DELETE", "TRUNCATE"):
            ok = (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, :t, :p)"),
                    {"t": TABLE, "p": priv},
                )
            ).scalar()
            assert ok is False, f"app must not have effective {priv} on {TABLE}"


@pytest.mark.asyncio
async def test_worker_privileges_on_source_evidence(worker_engine):
    factory = _factory(worker_engine)
    async with factory() as session:
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, :t, 'SELECT')"),
                {"t": TABLE},
            )
        ).scalar() is True
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, :t, 'INSERT')"),
                {"t": TABLE},
            )
        ).scalar() is True
        for priv in ("UPDATE", "DELETE", "TRUNCATE"):
            ok = (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, :t, :p)"),
                    {"t": TABLE, "p": priv},
                )
            ).scalar()
            assert ok is False, f"worker must not have effective {priv} on {TABLE}"


@pytest.mark.asyncio
async def test_app_update_delete_truncate_fail(app_engine, super_engine):
    """Privilege revoke and/or trigger must reject mutation attempts."""
    factory = _factory(app_engine)
    super_factory = _factory(super_engine)

    opp_id = str(uuid.uuid4())
    ev_id = str(uuid.uuid4())
    async with super_factory() as session:
        await session.execute(
            text(
                "INSERT INTO funding_opportunities "
                "(id, title, opportunity_type, verification_status, status, record_type) "
                "VALUES (:id, 'SE Imm', 'grant', 'unverified', 'active', 'open_call')"
            ),
            {"id": opp_id},
        )
        await session.execute(
            text(
                "INSERT INTO source_evidence "
                "(id, opportunity_id, version_number, source_url, retrieved_at, "
                " verification_decision) "
                "VALUES (:id, :opp, 1, 'https://example.org/x', now(), 'pending')"
            ),
            {"id": ev_id, "opp": opp_id},
        )
        await session.commit()

    async with factory() as session:
        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(text(f"TRUNCATE TABLE {TABLE}"))
            await session.commit()
        await session.rollback()

        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(
                text(
                    f"UPDATE {TABLE} SET verification_notes = 'tamper' WHERE id = :id"
                ),
                {"id": ev_id},
            )
            await session.commit()
        await session.rollback()

        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(
                text(f"DELETE FROM {TABLE} WHERE id = :id"),
                {"id": ev_id},
            )
            await session.commit()
        await session.rollback()

        # INSERT still allowed
        new_id = str(uuid.uuid4())
        await session.execute(
            text(
                "INSERT INTO source_evidence "
                "(id, opportunity_id, version_number, source_url, retrieved_at, "
                " verification_decision, supersedes_id) "
                "VALUES (:id, :opp, 2, 'https://example.org/x', now(), 'verified', :prev)"
            ),
            {"id": new_id, "opp": opp_id, "prev": ev_id},
        )
        await session.commit()


@pytest.mark.asyncio
async def test_worker_cannot_mutate_source_evidence(worker_engine):
    factory = _factory(worker_engine)
    async with factory() as session:
        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(text(f"TRUNCATE TABLE {TABLE}"))
            await session.commit()
        await session.rollback()

        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(
                text(f"UPDATE {TABLE} SET verification_notes = 'x' WHERE false")
            )
            await session.commit()
        await session.rollback()

        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(text(f"DELETE FROM {TABLE} WHERE false"))
            await session.commit()
        await session.rollback()
