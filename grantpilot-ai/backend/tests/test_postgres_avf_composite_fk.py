"""R2: application_version_facts composite FK + provenance CHECK (migration 0023).

Requires a PostgreSQL database with migrations applied through 20261220_0023.
Uses GRANTPILOT_RLS_DATABASE_URL (app role) when available.
"""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL (PostgreSQL with migration 0023)",
)


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _seed_version_graph(session: AsyncSession) -> dict[str, str]:
    """Minimal org/app/version/document/fact graph for FK tests."""
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    opp_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    doc_a = str(uuid.uuid4())
    doc_b = str(uuid.uuid4())
    fact_id = str(uuid.uuid4())

    await session.execute(
        text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
        {"id": org_a, "name": "AVF Org A"},
    )
    await session.execute(
        text("INSERT INTO organisations (id, name) VALUES (:id, :name)"),
        {"id": org_b, "name": "AVF Org B"},
    )
    await session.execute(
        text(
            "INSERT INTO users (id, email, password_hash) "
            "VALUES (:id, :email, :ph)"
        ),
        {"id": user_id, "email": f"avf-{user_id[:8]}@example.com", "ph": "x"},
    )
    await session.execute(
        text(
            "INSERT INTO funding_opportunities "
            "(id, title, opportunity_type, verification_status, status, record_type) "
            "VALUES (:id, :title, 'grant', 'verified', 'active', 'open_call')"
        ),
        {"id": opp_id, "title": "AVF Grant"},
    )
    await session.execute(
        text(
            "INSERT INTO applications "
            "(id, organisation_id, opportunity_id, status) "
            "VALUES (:id, :org, :opp, 'draft')"
        ),
        {"id": app_id, "org": org_a, "opp": opp_id},
    )
    await session.execute(
        text(
            "INSERT INTO application_versions "
            "(id, organisation_id, application_id, version_number, status, package_hash) "
            "VALUES (:id, :org, :app, 1, 'frozen', :hash)"
        ),
        {"id": version_id, "org": org_a, "app": app_id, "hash": "a" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO documents "
            "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
            "VALUES (:id, :org, 'a.pdf', 'other', 1, :sk, :ch)"
        ),
        {"id": doc_a, "org": org_a, "sk": f"{org_a}/a.pdf", "ch": "b" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO documents "
            "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
            "VALUES (:id, :org, 'b.pdf', 'other', 1, :sk, :ch)"
        ),
        {"id": doc_b, "org": org_a, "sk": f"{org_a}/b.pdf", "ch": "c" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO document_facts "
            "(id, organisation_id, document_id, fact_key, fact_value, status) "
            "VALUES (:id, :org, :doc, 'reg', 'R-1', 'confirmed')"
        ),
        {"id": fact_id, "org": org_a, "doc": doc_a},
    )
    await session.commit()
    return {
        "org_a": org_a,
        "org_b": org_b,
        "app_id": app_id,
        "version_id": version_id,
        "doc_a": doc_a,
        "doc_b": doc_b,
        "fact_id": fact_id,
    }


@pytest.mark.asyncio
async def test_constraints_exist_after_migration(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        for name in (
            "uq_document_facts_id_doc_org",
            "ck_avf_fact_provenance_nullability",
            "fk_avf_document_fact_doc_org",
        ):
            exists = (
                await session.execute(
                    text("SELECT 1 FROM pg_constraint WHERE conname = :n"),
                    {"n": name},
                )
            ).scalar()
            assert exists, f"missing constraint {name}"


@pytest.mark.asyncio
async def test_valid_fact_document_org_accepted(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        ids = await _seed_version_graph(session)
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": ids["org_a"]},
        )
        row_id = str(uuid.uuid4())
        await session.execute(
            text(
                "INSERT INTO application_version_facts "
                "(id, organisation_id, version_id, document_fact_id, document_id, "
                " fact_key, fact_value, content_hash) "
                "VALUES (:id, :org, :ver, :fact, :doc, 'reg', 'R-1', :ch)"
            ),
            {
                "id": row_id,
                "org": ids["org_a"],
                "ver": ids["version_id"],
                "fact": ids["fact_id"],
                "doc": ids["doc_a"],
                "ch": "b" * 64,
            },
        )
        await session.commit()


@pytest.mark.asyncio
async def test_wrong_document_pairing_rejected(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        ids = await _seed_version_graph(session)
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": ids["org_a"]},
        )
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, :fact, :doc, 'reg', 'R-1', :ch)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids["org_a"],
                    "ver": ids["version_id"],
                    "fact": ids["fact_id"],
                    "doc": ids["doc_b"],  # fact belongs to doc_a
                    "ch": "c" * 64,
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_wrong_tenant_pairing_rejected(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        ids = await _seed_version_graph(session)
        # Attempt to insert AVF for org_b referencing org_a fact
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, :fact, :doc, 'reg', 'R-1', :ch)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids["org_b"],
                    "ver": ids["version_id"],
                    "fact": ids["fact_id"],
                    "doc": ids["doc_a"],
                    "ch": "b" * 64,
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_missing_fact_rejected(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        ids = await _seed_version_graph(session)
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": ids["org_a"]},
        )
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, :fact, :doc, 'reg', 'R-1', :ch)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids["org_a"],
                    "ver": ids["version_id"],
                    "fact": str(uuid.uuid4()),
                    "doc": ids["doc_a"],
                    "ch": "b" * 64,
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_nullable_provenance_accepted(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        ids = await _seed_version_graph(session)
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": ids["org_a"]},
        )
        await session.execute(
            text(
                "INSERT INTO application_version_facts "
                "(id, organisation_id, version_id, document_fact_id, document_id, "
                " fact_key, fact_value, content_hash) "
                "VALUES (:id, :org, :ver, NULL, NULL, 'snapshot', 'pure', '')"
            ),
            {
                "id": str(uuid.uuid4()),
                "org": ids["org_a"],
                "ver": ids["version_id"],
            },
        )
        await session.commit()


@pytest.mark.asyncio
async def test_partial_null_provenance_rejected(app_engine):
    factory = _factory(app_engine)
    async with factory() as session:
        ids = await _seed_version_graph(session)
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": ids["org_a"]},
        )
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, :fact, NULL, 'reg', 'R-1', '')"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids["org_a"],
                    "ver": ids["version_id"],
                    "fact": ids["fact_id"],
                },
            )
            await session.commit()
        await session.rollback()

        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO application_version_facts "
                    "(id, organisation_id, version_id, document_fact_id, document_id, "
                    " fact_key, fact_value, content_hash) "
                    "VALUES (:id, :org, :ver, NULL, :doc, 'reg', 'R-1', '')"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": ids["org_a"],
                    "ver": ids["version_id"],
                    "doc": ids["doc_a"],
                },
            )
            await session.commit()
        await session.rollback()
