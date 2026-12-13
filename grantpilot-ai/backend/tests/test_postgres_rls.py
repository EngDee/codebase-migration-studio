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
async def pg_engine():
    engine = create_async_engine(URL, echo=False)
    yield engine
    await engine.dispose()


async def _set_org(session: AsyncSession, org_id: str, *, local: bool = False) -> None:
    # local=False → session-level GUC survives commit boundaries
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org, :local)"),
        {"org": org_id, "local": local},
    )


@pytest.mark.asyncio
async def test_rls_blocks_cross_tenant_profile_read(pg_engine):
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    profile_a = str(uuid.uuid4())
    profile_b = str(uuid.uuid4())

    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as session:
        # Seed orgs (no RLS on organisations)
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_a, "name": "Org A"},
        )
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_b, "name": "Org B"},
        )

        # Profile inserts require matching GUC (WITH CHECK under FORCE RLS)
        await _set_org(session, org_a, local=False)
        await session.execute(
            text(
                "INSERT INTO startup_profiles (id, organisation_id, company_name) "
                "VALUES (:id, :org, :name)"
            ),
            {"id": profile_a, "org": org_a, "name": "Company A"},
        )

        await _set_org(session, org_b, local=False)
        await session.execute(
            text(
                "INSERT INTO startup_profiles (id, organisation_id, company_name) "
                "VALUES (:id, :org, :name)"
            ),
            {"id": profile_b, "org": org_b, "name": "Company B"},
        )
        await session.commit()

    # Fresh connection — verify isolation without leftover session state
    async with factory() as session:
        await _set_org(session, org_a, local=False)
        rows = (
            await session.execute(
                text("SELECT organisation_id, company_name FROM startup_profiles ORDER BY company_name")
            )
        ).fetchall()
        assert len(rows) == 1, f"org A expected 1 row, got {rows!r}"
        assert rows[0][0] == org_a
        assert rows[0][1] == "Company A"

        await _set_org(session, org_b, local=False)
        rows_b = (
            await session.execute(text("SELECT organisation_id FROM startup_profiles"))
        ).fetchall()
        assert len(rows_b) == 1, f"org B expected 1 row, got {rows_b!r}"
        assert rows_b[0][0] == org_b

        await session.execute(text("SELECT set_config('app.current_org_id', '', false)"))
        empty = (await session.execute(text("SELECT count(*) FROM startup_profiles"))).scalar()
        assert empty == 0, f"empty GUC must hide all tenant rows, got count={empty}"


@pytest.mark.asyncio
async def test_rls_policy_exists_on_tenant_tables(pg_engine):
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT tablename, rowsecurity
                    FROM pg_tables
                    WHERE schemaname = 'public'
                      AND tablename IN ('startup_profiles', 'documents', 'saved_opportunities', 'applications')
                    """
                )
            )
        ).fetchall()
        by_name = {r[0]: r[1] for r in rows}
        assert by_name.get("startup_profiles") is True
        assert by_name.get("documents") is True
        assert by_name.get("saved_opportunities") is True
        assert by_name.get("applications") is True
