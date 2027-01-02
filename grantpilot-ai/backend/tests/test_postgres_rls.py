"""PostgreSQL RLS: org A cannot read org B tenant rows when GUC is set.

IMPORTANT: Postgres Docker POSTGRES_USER is a superuser and bypasses RLS
even with FORCE ROW LEVEL SECURITY. Tests must use GRANTPILOT_RLS_DATABASE_URL
(a NOSUPERUSER / NOBYPASSRLS role).

Skipped unless a Postgres RLS URL is configured (CI postgres-rls job).
"""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL") or os.getenv("GRANTPILOT_DATABASE_URL", "")
IS_PG = URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(not IS_PG, reason="PostgreSQL-only RLS tests")


@pytest_asyncio.fixture
async def pg_engine():
    engine = create_async_engine(URL, echo=False)
    yield engine
    await engine.dispose()


async def _set_org(session: AsyncSession, org_id: str) -> None:
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org, false)"),
        {"org": org_id},
    )


@pytest.mark.asyncio
async def test_connection_is_not_superuser(pg_engine):
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        is_super = (await session.execute(text("SELECT current_setting('is_superuser')"))).scalar()
        assert is_super == "off", (
            "RLS tests must not run as a superuser (superusers bypass FORCE RLS). "
            "Use GRANTPILOT_RLS_DATABASE_URL with a NOSUPERUSER role."
        )


@pytest.mark.asyncio
async def test_rls_blocks_cross_tenant_profile_read(pg_engine):
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    profile_a = str(uuid.uuid4())
    profile_b = str(uuid.uuid4())

    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as session:
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_a, "name": "Org A"},
        )
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_b, "name": "Org B"},
        )

        await _set_org(session, org_a)
        await session.execute(
            text(
                "INSERT INTO startup_profiles (id, organisation_id, company_name) "
                "VALUES (:id, :org, :name)"
            ),
            {"id": profile_a, "org": org_a, "name": "Company A"},
        )

        await _set_org(session, org_b)
        await session.execute(
            text(
                "INSERT INTO startup_profiles (id, organisation_id, company_name) "
                "VALUES (:id, :org, :name)"
            ),
            {"id": profile_b, "org": org_b, "name": "Company B"},
        )
        await session.commit()

    async with factory() as session:
        await _set_org(session, org_a)
        rows = (
            await session.execute(
                text("SELECT organisation_id, company_name FROM startup_profiles ORDER BY company_name")
            )
        ).fetchall()
        assert len(rows) == 1, f"org A expected 1 row, got {rows!r}"
        assert rows[0][0] == org_a
        assert rows[0][1] == "Company A"

        await _set_org(session, org_b)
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
                      AND tablename IN (
                        'startup_profiles', 'documents', 'saved_opportunities',
                        'applications', 'email_outbox'
                      )
                    """
                )
            )
        ).fetchall()
        by_name = {r[0]: r[1] for r in rows}
        assert by_name.get("startup_profiles") is True
        assert by_name.get("documents") is True
        assert by_name.get("saved_opportunities") is True
        assert by_name.get("applications") is True
        assert by_name.get("email_outbox") is True


@pytest.mark.asyncio
async def test_rls_email_outbox_isolation(pg_engine):
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    row_a = str(uuid.uuid4())
    row_b = str(uuid.uuid4())

    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as session:
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_a, "name": "Outbox Org A"},
        )
        await session.execute(
            text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
            {"id": org_b, "name": "Outbox Org B"},
        )

        await _set_org(session, org_a)
        await session.execute(
            text(
                """
                INSERT INTO email_outbox (
                    id, organisation_id, to_addresses_json, subject, body,
                    content_digest, status, attempts, idempotency_key
                ) VALUES (
                    :id, :org, :to_json, :subject, :body,
                    :digest, 'pending', 0, :idem
                )
                """
            ),
            {
                "id": row_a,
                "org": org_a,
                "to_json": '["a@example.com"]',
                "subject": "A",
                "body": "body-a",
                "digest": "d" * 64,
                "idem": f"idem-a-{row_a[:8]}",
            },
        )

        await _set_org(session, org_b)
        await session.execute(
            text(
                """
                INSERT INTO email_outbox (
                    id, organisation_id, to_addresses_json, subject, body,
                    content_digest, status, attempts, idempotency_key
                ) VALUES (
                    :id, :org, :to_json, :subject, :body,
                    :digest, 'pending', 0, :idem
                )
                """
            ),
            {
                "id": row_b,
                "org": org_b,
                "to_json": '["b@example.com"]',
                "subject": "B",
                "body": "body-b",
                "digest": "e" * 64,
                "idem": f"idem-b-{row_b[:8]}",
            },
        )
        await session.commit()

    async with factory() as session:
        await _set_org(session, org_a)
        rows = (await session.execute(text("SELECT id FROM email_outbox"))).fetchall()
        assert len(rows) == 1
        assert rows[0][0] == row_a

        # Cross-tenant update must affect 0 rows
        upd = await session.execute(
            text("UPDATE email_outbox SET subject = 'hacked' WHERE id = :id"),
            {"id": row_b},
        )
        assert upd.rowcount == 0

        # Cross-tenant insert under wrong org must fail WITH CHECK
        with pytest.raises(Exception):
            await session.execute(
                text(
                    """
                    INSERT INTO email_outbox (
                        id, organisation_id, to_addresses_json, subject, body,
                        content_digest, status, attempts, idempotency_key
                    ) VALUES (
                        :id, :org, '[]', 'x', 'y', :digest, 'pending', 0, :idem
                    )
                    """
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": org_b,
                    "digest": "f" * 64,
                    "idem": f"idem-bad-{uuid.uuid4().hex[:8]}",
                },
            )
            await session.commit()
        await session.rollback()

        await session.execute(text("SELECT set_config('app.current_org_id', '', false)"))
        empty = (await session.execute(text("SELECT count(*) FROM email_outbox"))).scalar()
        assert empty == 0
