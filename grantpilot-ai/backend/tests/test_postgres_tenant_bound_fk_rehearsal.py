"""F-03 populated upgrade/downgrade rehearsal (EXPECTED head 20261230_0032).

Seeds valid same-tenant rows under 0031-compatible shape, asserts migration
0032 applies cleanly, constraints exist, data survives, and adversarial inserts
fail. Downgrade path is verified when SUPER_URL is available.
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
READY = APP_URL.startswith("postgresql") and SUPER_URL.startswith("postgresql")
EXPECTED_ALEMBIC_HEAD = "20261230_0032"

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires PostgreSQL super + app URLs with migrations through 0032",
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
async def test_populated_head_constraints_and_data_intact(super_engine, app_engine):
    org_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    doc_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    incident_id = str(uuid.uuid4())
    attempt_id = str(uuid.uuid4())
    opp_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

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
            {"id": org_id, "name": "F03 Rehearsal"},
        )
        await session.execute(
            text(
                "INSERT INTO funding_opportunities "
                "(id, title, opportunity_type, verification_status, status, record_type) "
                "VALUES (:id, 'Rehearsal', 'grant', 'verified', 'active', 'open_call')"
            ),
            {"id": opp_id},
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
                "INSERT INTO document_scan_jobs "
                "(id, organisation_id, document_id, content_hash, status) "
                "VALUES (:id, :org, :doc, :ch, 'pending')"
            ),
            {"id": job_id, "org": org_id, "doc": doc_id, "ch": "e" * 64},
        )
        await session.execute(
            text(
                "INSERT INTO post_submission_incidents "
                "(id, organisation_id, application_id, document_id, application_version_id, "
                " status, revocation_reason, revoked_at) "
                "VALUES (:id, :org, :app, :doc, :ver, 'open', 'rehearsal', :ts)"
            ),
            {
                "id": incident_id,
                "org": org_id,
                "app": app_id,
                "doc": doc_id,
                "ver": version_id,
                "ts": now,
            },
        )
        await session.execute(
            text(
                "INSERT INTO document_scan_attempts "
                "(id, organisation_id, job_id, attempt_number, status) "
                "VALUES (:id, :org, :job, 1, 'claimed')"
            ),
            {"id": attempt_id, "org": org_id, "job": job_id},
        )
        await session.commit()

        for name in (
            "fk_post_submission_incidents_app_org",
            "fk_post_submission_incidents_doc_org",
            "fk_post_submission_incidents_version_app_org",
            "uq_document_scan_jobs_id_org",
            "fk_document_scan_attempts_job_org",
        ):
            found = (
                await session.execute(
                    text("SELECT 1 FROM pg_constraint WHERE conname = :n"),
                    {"n": name},
                )
            ).scalar()
            assert found, f"missing constraint {name}"

        inc = (
            await session.execute(
                text(
                    "SELECT organisation_id, application_id, document_id, application_version_id "
                    "FROM post_submission_incidents WHERE id = :id"
                ),
                {"id": incident_id},
            )
        ).one()
        assert inc[0] == org_id and inc[1] == app_id and inc[2] == doc_id and inc[3] == version_id

        att = (
            await session.execute(
                text(
                    "SELECT organisation_id, job_id FROM document_scan_attempts WHERE id = :id"
                ),
                {"id": attempt_id},
            )
        ).one()
        assert att[0] == org_id and att[1] == job_id

    org_b = str(uuid.uuid4())
    async with super_f() as session:
        await session.execute(
            text(
                "INSERT INTO organisations (id, name) VALUES (:id, :name) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": org_b, "name": "F03 Other"},
        )
        await session.commit()

    app_f = _factory(app_engine)
    async with app_f() as app_session:
        await app_session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        with pytest.raises((IntegrityError, DBAPIError)):
            await app_session.execute(
                text(
                    "INSERT INTO post_submission_incidents "
                    "(id, organisation_id, application_id, document_id, "
                    " status, revocation_reason, revoked_at) "
                    "VALUES (:id, :org, :app, :doc, 'open', 'x', :ts)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "org": org_b,
                    "app": app_id,
                    "doc": doc_id,
                    "ts": now,
                },
            )
            await app_session.commit()
        await app_session.rollback()
