"""R1: runtime roles cannot UPDATE/DELETE/TRUNCATE version tables; effective privileges."""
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
async def test_runtime_roles_not_superuser_not_owner(app_engine, worker_engine):
    for eng in (app_engine, worker_engine):
        factory = _factory(eng)
        async with factory() as session:
            superuser = (await session.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"))).scalar()
            assert superuser is False
            bypass = (await session.execute(text("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user"))).scalar()
            assert bypass is False
            for table in IMMUTABLE:
                owner = (
                    await session.execute(
                        text(
                            "SELECT tableowner FROM pg_tables "
                            "WHERE schemaname = 'public' AND tablename = :t"
                        ),
                        {"t": table},
                    )
                ).scalar()
                me = (await session.execute(text("SELECT current_user"))).scalar()
                assert owner != me, f"{me} must not own {table}"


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
            for priv in ("UPDATE", "DELETE", "TRUNCATE"):
                ok = (
                    await session.execute(
                        text("SELECT has_table_privilege(current_user, :t, :p)"),
                        {"t": table, "p": priv},
                    )
                ).scalar()
                assert ok is False, f"app must not have effective {priv} on {table}"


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
                assert ok is False, f"worker must not have effective {priv} on {table}"


@pytest.mark.asyncio
async def test_public_and_role_grants_do_not_restore_mutation(app_engine):
    """has_table_privilege includes PUBLIC and inherited memberships."""
    factory = _factory(app_engine)
    async with factory() as session:
        for table in IMMUTABLE:
            for priv in ("UPDATE", "DELETE", "TRUNCATE"):
                # Explicit check via information_schema-style effective privilege
                ok = (
                    await session.execute(
                        text("SELECT has_table_privilege(current_user, :t, :p)"),
                        {"t": table, "p": priv},
                    )
                ).scalar()
                assert ok is False


@pytest.mark.asyncio
async def test_app_update_delete_truncate_fail(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())

    async with factory() as session:
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_id, "name": "Immutability Org"},
        )
        await session.commit()

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )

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
