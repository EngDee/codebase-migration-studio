"""PostgreSQL audit_events: app may INSERT/SELECT; UPDATE/DELETE blocked (R3)."""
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
async def test_app_has_insert_select_no_update_delete_on_audit(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, 'audit_events', 'SELECT')")
            )
        ).scalar() is True
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, 'audit_events', 'INSERT')")
            )
        ).scalar() is True
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, 'audit_events', 'UPDATE')")
            )
        ).scalar() is False
        assert (
            await session.execute(
                text("SELECT has_table_privilege(current_user, 'audit_events', 'DELETE')")
            )
        ).scalar() is False


@pytest.mark.asyncio
async def test_worker_has_no_audit_privileges(worker_engine):
    factory = _factory(worker_engine)
    async with factory() as session:
        for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            ok = (
                await session.execute(
                    text("SELECT has_table_privilege(current_user, 'audit_events', :p)"),
                    {"p": priv},
                )
            ).scalar()
            assert ok is False, f"worker must not have {priv} on audit_events"


@pytest.mark.asyncio
async def test_app_insert_and_select_audit_under_guc(app_engine):
    org_id = str(uuid.uuid4())
    event_id = str(uuid.uuid4())
    factory = _factory(app_engine)
    async with factory() as session:
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_id, "name": "Audit Org"},
        )
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        await session.execute(
            text(
                "INSERT INTO audit_events (id, organisation_id, user_id, action, detail) "
                "VALUES (:id, :org, NULL, 'test.audit', 'no-secrets')"
            ),
            {"id": event_id, "org": org_id},
        )
        await session.commit()

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        row = (
            await session.execute(
                text("SELECT action FROM audit_events WHERE id = :id"),
                {"id": event_id},
            )
        ).scalar()
        assert row == "test.audit"

        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(
                text("UPDATE audit_events SET detail = 'tamper' WHERE id = :id"),
                {"id": event_id},
            )
            await session.commit()
        await session.rollback()

        with pytest.raises((ProgrammingError, DBAPIError)):
            await session.execute(
                text("DELETE FROM audit_events WHERE id = :id"),
                {"id": event_id},
            )
            await session.commit()
        await session.rollback()
