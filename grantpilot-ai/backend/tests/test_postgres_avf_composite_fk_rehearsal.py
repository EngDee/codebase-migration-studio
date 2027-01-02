"""AVF post-upgrade rehearsal (EXPECTED head 20270102_0036)."""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql") and SUPER_URL.startswith("postgresql")
EXPECTED_ALEMBIC_HEAD = "20270102_0036"

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires PostgreSQL super + app URLs with migrations through current head",
)


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def super_engine():
    eng = create_async_engine(SUPER_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest.mark.asyncio
async def test_populated_avf_constraints_after_head(super_engine, app_engine):
    org_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    doc_id = str(uuid.uuid4())
    fact_id = str(uuid.uuid4())
    avf_id = str(uuid.uuid4())
    opp_id = str(uuid.uuid4())

    super_f = _factory(super_engine)
    async with super_f() as session:
        rev = (
            await session.execute(text("SELECT version_num FROM alembic_version"))
        ).scalar()
        assert rev == EXPECTED_ALEMBIC_HEAD, (
            f"expected alembic head {EXPECTED_ALEMBIC_HEAD}, got {rev!r}"
        )

        await session.execute(
            text(
                "INSERT INTO organisations (id, name) VALUES (:id, :name) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": org_id, "name": "AVF Rehearsal"},
        )
        await session.execute(
            text(
                "INSERT INTO funding_opportunities "
                "(id, title, opportunity_type, verification_status, status, record_type) "
                "VALUES (:id, 'AVF R', 'grant', 'verified', 'active', 'open_call')"
            ),
            {"id": opp_id},
        )
        await session.execute(
            text(
                "INSERT INTO applications "
                "(id, organisation_id, opportunity_id, status) "
                "VALUES (:id, :org, :opp, 'draft')"
            ),
            {"id": app_id, "org": org_id, "opp": opp_id},
        )
        await session.execute(
            text(
                "INSERT INTO application_versions "
                "(id, organisation_id, application_id, version_number, status, package_hash) "
                "VALUES (:id, :org, :app, 1, 'frozen', :hash)"
            ),
            {"id": version_id, "org": org_id, "app": app_id, "hash": "d" * 64},
        )
        await session.execute(
            text(
                "INSERT INTO documents "
                "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
                "VALUES (:id, :org, 'r.pdf', 'other', 1, :sk, :ch)"
            ),
            {"id": doc_id, "org": org_id, "sk": f"{org_id}/r.pdf", "ch": "e" * 64},
        )
        await session.execute(
            text(
                "INSERT INTO document_facts "
                "(id, organisation_id, document_id, fact_key, fact_value, status) "
                "VALUES (:id, :org, :doc, 'k', 'v', 'confirmed')"
            ),
            {"id": fact_id, "org": org_id, "doc": doc_id},
        )
        await session.execute(
            text(
                "INSERT INTO application_version_facts "
                "(id, organisation_id, version_id, document_fact_id, document_id, "
                " fact_key, fact_value, content_hash) "
                "VALUES (:id, :org, :ver, :fact, :doc, 'k', 'v', :ch)"
            ),
            {
                "id": avf_id,
                "org": org_id,
                "ver": version_id,
                "fact": fact_id,
                "doc": doc_id,
                "ch": "e" * 64,
            },
        )
        await session.commit()

        for name in (
            "uq_document_facts_id_doc_org",
            "ck_avf_fact_provenance_nullability",
            "fk_avf_document_fact_doc_org",
        ):
            found = (
                await session.execute(
                    text("SELECT 1 FROM pg_constraint WHERE conname = :n"),
                    {"n": name},
                )
            ).scalar()
            assert found, f"missing constraint {name}"

    app_factory = _factory(app_engine)
    async with app_factory() as app_session:
        await app_session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        with pytest.raises((IntegrityError, DBAPIError)):
            await app_session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, :fact, :doc, 'k', 'v', :ch)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": org_id,
                    "ver": version_id,
                    "fact": fact_id,
                    "doc": str(uuid.uuid4()),
                    "ch": "e" * 64,
                },
            )
            await app_session.commit()
        await app_session.rollback()
