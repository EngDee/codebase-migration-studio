"""PostgreSQL RLS: org A cannot read org B tenant rows when GUC is set.

Skipped unless GRANTPILOT_DATABASE_URL is PostgreSQL (CI postgres-rls job).
"""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
IS_PG = URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(not IS_PG, reason="PostgreSQL-only RLS tests")


@pytest_asyncio.fixture
async def pg_session():
    engine = create_async_engine(URL, echo=False)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.mark.asyncio
async def test_rls_blocks_cross_tenant_profile_read(pg_session: AsyncSession):
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    profile_a = str(uuid.uuid4())
    profile_b = str(uuid.uuid4())

    # organisations is not RLS-scoped
    await pg_session.execute(
        text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
        {"id": org_a, "name": "Org A"},
    )
    await pg_session.execute(
        text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
        {"id": org_b, "name": "Org B"},
    )

    # startup_profiles is RLS-scoped — GUC must match organisation_id (WITH CHECK)
    await pg_session.execute(
        text("SELECT set_config('app.current_org_id', :org, true)"),
        {"org": org_a},
    )
    await pg_session.execute(
        text(
            "INSERT INTO startup_profiles (id, organisation_id, company_name) "
            "VALUES (:id, :org, :name)"
        ),
        {"id": profile_a, "org": org_a, "name": "Company A"},
    )

    await pg_session.execute(
        text("SELECT set_config('app.current_org_id', :org, true)"),
        {"org": org_b},
    )
    await pg_session.execute(
        text(
            "INSERT INTO startup_profiles (id, organisation_id, company_name) "
            "VALUES (:id, :org, :name)"
        ),
        {"id": profile_b, "org": org_b, "name": "Company B"},
    )
    await pg_session.commit()

    # As org A — should only see A
    await pg_session.execute(
        text("SELECT set_config('app.current_org_id', :org, true)"),
        {"org": org_a},
    )
    rows = (
        await pg_session.execute(text("SELECT organisation_id, company_name FROM startup_profiles"))
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == org_a
    assert rows[0][1] == "Company A"

    # As org B
    await pg_session.execute(
        text("SELECT set_config('app.current_org_id', :org, true)"),
        {"org": org_b},
    )
    rows_b = (
        await pg_session.execute(text("SELECT organisation_id FROM startup_profiles"))
    ).fetchall()
    assert len(rows_b) == 1
    assert rows_b[0][0] == org_b

    # Empty GUC must not leak both orgs
    await pg_session.execute(text("SELECT set_config('app.current_org_id', '', true)"))
    empty = (await pg_session.execute(text("SELECT count(*) FROM startup_profiles"))).scalar()
    assert empty == 0
