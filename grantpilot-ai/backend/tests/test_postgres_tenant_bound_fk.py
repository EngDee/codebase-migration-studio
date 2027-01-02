"""F-03: tenant-bound composite FK adversarial tests (migration 20261231_0035).

Requires PostgreSQL with migrations through current head (20270102_0036).
Uses GRANTPILOT_RLS_DATABASE_URL (app role) and optional GRANTPILOT_DATABASE_URL
(superuser) for catalog checks.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
WORKER_URL = os.getenv("GRANTPILOT_WORKER_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql")

EXPECTED_ALEMBIC_HEAD = "20270102_0036"
EXPECTED_CONSTRAINTS = (
    "fk_post_submission_incidents_app_org",
    "fk_post_submission_incidents_doc_org",
    "fk_post_submission_incidents_version_app_org",
    "uq_document_scan_jobs_id_org",
    "fk_document_scan_attempts_job_org",
)

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL (PostgreSQL with migrations through current head)",
)


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def super_engine():
    if not SUPER_URL.startswith("postgresql"):
        pytest.skip("GRANTPILOT_DATABASE_URL required for catalog/seed as superuser")
    eng = create_async_engine(SUPER_URL, echo=False)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _set_org(session: AsyncSession, org_id: str) -> None:
    await session.execute(
        text("SELECT set_config('app.current_org_id', :org, false)"),
        {"org": org_id},
    )


async def _seed_org_graph(session: AsyncSession, *, org_id: str, label: str) -> dict[str, str]:
    opp_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    doc_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())

    await session.execute(
        text(
            "INSERT INTO organisations (id, name) VALUES (:id, :name) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {"id": org_id, "name": f"F03 {label}"},
    )
    await session.execute(
        text(
            "INSERT INTO funding_opportunities "
            "(id, title, opportunity_type, verification_status, status, record_type) "
            "VALUES (:id, :title, 'grant', 'verified', 'active', 'open_call')"
        ),
        {"id": opp_id, "title": f"F03 Grant {label}"},
    )
    await session.execute(
        text(
            "INSERT INTO applications "
            "(id, organisation_id, opportunity_id, status) "
            "VALUES (:id, :org, :opp, 'submitted')"
        ),
        {"id": app_id, "org": org_id, "opp": opp_id},
    )
    await session.execute(
        text(
            "INSERT INTO application_versions "
            "(id, organisation_id, application_id, version_number, status, package_hash) "
            "VALUES (:id, :org, :app, 1, 'frozen', :hash)"
        ),
        {"id": version_id, "org": org_id, "app": app_id, "hash": "a" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO documents "
            "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
            "VALUES (:id, :org, 'f03.pdf', 'other', 1, :sk, :ch)"
        ),
        {"id": doc_id, "org": org_id, "sk": f"{org_id}/f03.pdf", "ch": "b" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO document_scan_jobs "
            "(id, organisation_id, document_id, content_hash, status) "
            "VALUES (:id, :org, :doc, :ch, 'pending')"
        ),
        {"id": job_id, "org": org_id, "doc": doc_id, "ch": "b" * 64},
    )
    return {
        "org_id": org_id,
        "opp_id": opp_id,
        "app_id": app_id,
        "version_id": version_id,
        "doc_id": doc_id,
        "job_id": job_id,
    }


@pytest.mark.asyncio
async def test_alembic_head_and_constraints_present(super_engine):
    factory = _factory(super_engine)
    async with factory() as session:
        rev = (
            await session.execute(text("SELECT version_num FROM alembic_version"))
        ).scalar()
        assert rev == EXPECTED_ALEMBIC_HEAD, (
            f"expected alembic head {EXPECTED_ALEMBIC_HEAD}, got {rev!r}"
        )
        for name in EXPECTED_CONSTRAINTS:
            found = (
                await session.execute(
                    text("SELECT 1 FROM pg_constraint WHERE conname = :n"),
                    {"n": name},
                )
            ).scalar()
            assert found, f"missing constraint {name}"


@pytest.mark.asyncio
async def test_same_tenant_incident_and_scan_attempt_succeed(super_engine, app_engine):
    org_a = str(uuid.uuid4())
    super_f = _factory(super_engine)
    async with super_f() as session:
        g = await _seed_org_graph(session, org_id=org_a, label="same")
        await session.commit()

    app_f = _factory(app_engine)
    async with app_f() as session:
        await _set_org(session, org_a)
        now = datetime.now(timezone.utc)
        await session.execute(
            text(
                "INSERT INTO post_submission_incidents "
                "(id, organisation_id, application_id, document_id, application_version_id, "
                " status, revocation_reason, revoked_at) "
                "VALUES (:id, :org, :app, :doc, :ver, 'open', 'malware', :ts)"
            ),
            {
                "id": str(uuid.uuid4()),
                "org": org_a,
                "app": g["app_id"],
                "doc": g["doc_id"],
                "ver": g["version_id"],
                "ts": now,
            },
        )
        await session.execute(
            text(
                "INSERT INTO post_submission_incidents "
                "(id, organisation_id, application_id, document_id, application_version_id, "
                " status, revocation_reason, revoked_at) "
                "VALUES (:id, :org, :app, :doc, NULL, 'open', 'malware', :ts)"
            ),
            {
                "id": str(uuid.uuid4()),
                "org": org_a,
                "app": g["app_id"],
                "doc": g["doc_id"],
                "ts": now,
            },
        )
        await session.execute(
            text(
                "INSERT INTO document_scan_attempts "
                "(id, organisation_id, job_id, attempt_number, status) "
                "VALUES (:id, :org, :job, 1, 'claimed')"
            ),
            {"id": str(uuid.uuid4()), "org": org_a, "job": g["job_id"]},
        )
        await session.commit()


@pytest.mark.asyncio
async def test_cross_tenant_application_rejected(super_engine, app_engine):
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    super_f = _factory(super_engine)
    async with super_f() as session:
        ga = await _seed_org_graph(session, org_id=org_a, label="A")
        gb = await _seed_org_graph(session, org_id=org_b, label="B")
        await session.commit()

    app_f = _factory(app_engine)
    async with app_f() as session:
        await _set_org(session, org_a)
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO post_submission_incidents "
                    "(id, organisation_id, application_id, document_id, "
                    " status, revocation_reason, revoked_at) "
                    "VALUES (:id, :org, :app, :doc, 'open', 'x', :ts)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": org_a,
                    "app": gb["app_id"],
                    "doc": ga["doc_id"],
                    "ts": datetime.now(timezone.utc),
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_cross_tenant_document_rejected(super_engine, app_engine):
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    super_f = _factory(super_engine)
    async with super_f() as session:
        ga = await _seed_org_graph(session, org_id=org_a, label="A2")
        gb = await _seed_org_graph(session, org_id=org_b, label="B2")
        await session.commit()

    app_f = _factory(app_engine)
    async with app_f() as session:
        await _set_org(session, org_a)
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO post_submission_incidents "
                    "(id, organisation_id, application_id, document_id, "
                    " status, revocation_reason, revoked_at) "
                    "VALUES (:id, :org, :app, :doc, 'open', 'x', :ts)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": org_a,
                    "app": ga["app_id"],
                    "doc": gb["doc_id"],
                    "ts": datetime.now(timezone.utc),
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_invalid_version_to_application_rejected(super_engine, app_engine):
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    super_f = _factory(super_engine)
    async with super_f() as session:
        ga = await _seed_org_graph(session, org_id=org_a, label="A3")
        gb = await _seed_org_graph(session, org_id=org_b, label="B3")
        await session.commit()

    app_f = _factory(app_engine)
    async with app_f() as session:
        await _set_org(session, org_a)
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO post_submission_incidents "
                    "(id, organisation_id, application_id, document_id, application_version_id, "
                    " status, revocation_reason, revoked_at) "
                    "VALUES (:id, :org, :app, :doc, :ver, 'open', 'x', :ts)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": org_a,
                    "app": ga["app_id"],
                    "doc": ga["doc_id"],
                    "ver": gb["version_id"],
                    "ts": datetime.now(timezone.utc),
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_cross_tenant_scan_job_rejected(super_engine, app_engine):
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    super_f = _factory(super_engine)
    async with super_f() as session:
        ga = await _seed_org_graph(session, org_id=org_a, label="A4")
        gb = await _seed_org_graph(session, org_id=org_b, label="B4")
        await session.commit()

    app_f = _factory(app_engine)
    async with app_f() as session:
        await _set_org(session, org_a)
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO document_scan_attempts "
                    "(id, organisation_id, job_id, attempt_number, status) "
                    "VALUES (:id, :org, :job, 1, 'claimed')"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": org_a,
                    "job": gb["job_id"],
                },
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_composite_fk_enforced_for_table_owner_role(super_engine):
    """Composite FKs are permanent DB constraints; table-owner connections still cannot insert cross-tenant references."""
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    factory = _factory(super_engine)
    async with factory() as session:
        ga = await _seed_org_graph(session, org_id=org_a, label="S1")
        gb = await _seed_org_graph(session, org_id=org_b, label="S2")
        await session.commit()

        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO post_submission_incidents "
                    "(id, organisation_id, application_id, document_id, "
                    " status, revocation_reason, revoked_at) "
                    "VALUES (:id, :org, :app, :doc, 'open', 'x', :ts)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": org_a,
                    "app": gb["app_id"],
                    "doc": ga["doc_id"],
                    "ts": datetime.now(timezone.utc),
                },
            )
            await session.commit()
        await session.rollback()

        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO document_scan_attempts "
                    "(id, organisation_id, job_id, attempt_number, status) "
                    "VALUES (:id, :org, :job, 99, 'claimed')"
                ),
                {"id": str(uuid.uuid4()), "org": org_a, "job": gb["job_id"]},
            )
            await session.commit()
        await session.rollback()


@pytest.mark.asyncio
async def test_worker_role_cannot_bypass_composite_fk(super_engine):
    if not WORKER_URL.startswith("postgresql"):
        pytest.skip("GRANTPILOT_WORKER_DATABASE_URL required for worker role test")
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    super_f = _factory(super_engine)
    async with super_f() as session:
        ga = await _seed_org_graph(session, org_id=org_a, label="W1")
        gb = await _seed_org_graph(session, org_id=org_b, label="W2")
        await session.commit()

    worker_eng = create_async_engine(WORKER_URL, echo=False)
    try:
        worker_f = _factory(worker_eng)
        async with worker_f() as session:
            with pytest.raises((IntegrityError, DBAPIError)):
                await session.execute(
                    text(
                        "INSERT INTO document_scan_attempts "
                        "(id, organisation_id, job_id, attempt_number, status) "
                        "VALUES (:id, :org, :job, 1, 'claimed')"
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "org": org_a,
                        "job": gb["job_id"],
                    },
                )
                await session.commit()
            await session.rollback()
    finally:
        await worker_eng.dispose()
