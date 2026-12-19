"""R1: runtime roles cannot UPDATE/DELETE/TRUNCATE version tables."""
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

READY = APP_URL.startswith("postgresql") and WORKER_URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL + GRANTPILOT_WORKER_DATABASE_URL",
)

IMMUTABLE = (
    "application_versions",
    "application_version_documents",
    "application_version_facts",
)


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


@pytest.mark.asyncio
async def test_app_privileges_on_version_tables(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        for table in IMMUTABLE:
            assert (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, :t, 'SELECT')"),
                    {"t": table},
                )
            ).scalar() is True
            assert (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, :t, 'INSERT')"),
                    {"t": table},
                )
            ).scalar() is True
            assert (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, :t, 'UPDATE')"),
                    {"t": table},
                )
            ).scalar() is False, f"app must not UPDATE {table}"
            assert (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, :t, 'DELETE')"),
                    {"t": table},
                )
            ).scalar() is False, f"app must not DELETE {table}"
            assert (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, :t, 'TRUNCATE')"),
                    {"t": table},
                )
            ).scalar() is False, f"app must not TRUNCATE {table}"


@pytest.mark.asyncio
async def test_worker_privileges_on_version_tables(worker_engine):
    factory = _factory(worker_engine)
    async with factory() as session:
        for table in IMMUTABLE:
            assert (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, :t, 'SELECT')"),
                    {"t": table},
                )
            ).scalar() is True
            for priv in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                ok = (
                    await session.execute(
                        text("SELECT has_table_privilege(current_user, :t, :p)"),
                        {"t": table, "p": priv},
                    )
                ).scalar()
                assert ok is False, f"worker must not have {priv} on {table}"


@pytest.mark.asyncio
async def test_app_update_delete_truncate_fail(app_engine):
    """Exercise UPDATE, DELETE, TRUNCATE independently; each must fail."""
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())

    async with factory() as session:
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_id, "name": "Immutability Org"},
        )
        await session.execute(
            text(
                "INSERT INTO funding_opportunities (id, title, opportunity_type, verification_status, status) "
                "VALUES (:id, 'T', 'grant', 'verified', 'active')"
            ),
            {"id": str(uuid.uuid4())},
        )
        # Minimal application row for FK when possible — version insert may still
        # require application; privilege checks do not depend on a live row for TRUNCATE.
        await session.commit()

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )

        # TRUNCATE — must fail (privilege or equivalent)
        for table in IMMUTABLE:
            with pytest.raises((ProgrammingError, DBAPIError)):
                await session.execute(text(f"TRUNCATE TABLE {table}"))
                await session.commit()
            await session.rollback()

        # UPDATE / DELETE against empty tables still exercise privilege/trigger path
        for table in IMMUTABLE:
            with pytest.raises((ProgrammingError, DBAPIError)):
                await session.execute(
                    text(f"UPDATE {table} SET organisation_id = organisation_id WHERE false")
                )
                await session.commit()
            await session.rollback()

            with pytest.raises((ProgrammingError, DBAPIError)):
                await session.execute(text(f"DELETE FROM {table} WHERE false"))
                await session.commit()
            await session.rollback()


@pytest.mark.asyncio
async def test_worker_cannot_mutate_version_tables(worker_engine):
    factory = _factory(worker_engine)
    async with factory() as session:
        for table in IMMUTABLE:
            with pytest.raises((ProgrammingError, DBAPIError)):
                await session.execute(text(f"TRUNCATE TABLE {table}"))
                await session.commit()
            await session.rollback()

            with pytest.raises((ProgrammingError, DBAPIError)):
                await session.execute(
                    text(f"UPDATE {table} SET organisation_id = organisation_id WHERE false")
                )
                await session.commit()
            await session.rollback()

            with pytest.raises((ProgrammingError, DBAPIError)):
                await session.execute(text(f"DELETE FROM {table} WHERE false"))
                await session.commit()
            await session.rollback()
