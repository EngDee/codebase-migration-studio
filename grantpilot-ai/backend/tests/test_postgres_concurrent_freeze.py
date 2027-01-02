"""R5: genuine PostgreSQL concurrent freeze — all three freezes must succeed."""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import (
    Application,
    ApplicationVersion,
    ApplicationVersionDocument,
    ApplicationVersionFact,
)
from app.services.application_versions import freeze_application_version

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL (PostgreSQL)",
)


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False, pool_size=6)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _seed_application_with_evidence(
    session: AsyncSession, org_id: str
) -> tuple[str, str, str]:
    """Seed application + one document + association + confirmed fact.

    Returns (app_id, doc_id, fact_id). Associations must exist before freeze;
    freeze never accepts document_ids or creates ApplicationDocument rows.
    """
    opp_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    doc_id = str(uuid.uuid4())
    fact_id = str(uuid.uuid4())
    await session.execute(
        text("INSERT INTO organisations (id, name) VALUES (:id, :name) ON CONFLICT DO NOTHING"),
        {"id": org_id, "name": "Concurrent Org"},
    )
    await session.execute(
        text(
            "INSERT INTO funding_opportunities "
            "(id, title, opportunity_type, verification_status, status, record_type) "
            "VALUES (:id, 'C', 'grant', 'verified', 'active', 'open_call')"
        ),
        {"id": opp_id},
    )
    await session.execute(
        text(
            "INSERT INTO applications "
            "(id, organisation_id, opportunity_id, status, draft_json) "
            "VALUES (:id, :org, :opp, 'draft', '{\"title\": \"D\", \"sections\": [], \"mode\": \"deterministic\"}')"
        ),
        {"id": app_id, "org": org_id, "opp": opp_id},
    )
    await session.execute(
        text(
            "INSERT INTO documents "
            "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
            "VALUES (:id, :org, 'evidence.pdf', 'registration', 32, :sk, :ch)"
        ),
        {
            "id": doc_id,
            "org": org_id,
            "sk": f"{org_id}/evidence.pdf",
            "ch": "a" * 64,
        },
    )
    # Required: saved association before freeze (R3)
    await session.execute(
        text(
            "INSERT INTO application_documents "
            "(id, organisation_id, application_id, document_id, role) "
            "VALUES (:id, :org, :app, :doc, 'registration')"
        ),
        {
            "id": str(uuid.uuid4()),
            "org": org_id,
            "app": app_id,
            "doc": doc_id,
        },
    )
    await session.execute(
        text(
            "INSERT INTO document_facts "
            "(id, organisation_id, document_id, fact_key, fact_value, status, confidence) "
            "VALUES (:id, :org, :doc, 'reg_number', 'REG-CONCURRENT', 'confirmed', 0.9)"
        ),
        {"id": fact_id, "org": org_id, "doc": doc_id},
    )
    await session.commit()
    return app_id, doc_id, fact_id


@pytest.mark.asyncio
async def test_three_concurrent_freezes_versions_1_2_3(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        app_id, doc_id, fact_id = await _seed_application_with_evidence(session, org_id)

    async def _freeze_one(idx: int) -> int:
        async with factory() as session:
            await session.execute(
                text("SELECT set_config('app.current_org_id', :org, false)"),
                {"org": org_id},
            )
            app = await session.get(Application, app_id)
            assert app is not None
            version = await freeze_application_version(
                session,
                application=app,
                organisation_id=org_id,
                freeze_note=f"concurrent-{idx}",
            )
            await session.commit()
            return version.version_number

    outcomes = await asyncio.gather(
        _freeze_one(1),
        _freeze_one(2),
        _freeze_one(3),
    )

    # All three must succeed with exact version numbers 1, 2, 3
    assert sorted(outcomes) == [1, 2, 3]

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        rows = list(
            (
                await session.execute(
                    select(ApplicationVersion)
                    .where(ApplicationVersion.application_id == app_id)
                    .order_by(ApplicationVersion.version_number)
                )
            ).scalars().all()
        )
        assert [r.version_number for r in rows] == [1, 2, 3]
        assert len({r.package_hash for r in rows}) == 3

        for r in rows:
            kids = list(
                (
                    await session.execute(
                        select(ApplicationVersionDocument).where(
                            ApplicationVersionDocument.version_id == r.id
                        )
                    )
                ).scalars().all()
            )
            assert len(kids) == 1
            assert kids[0].document_id == doc_id
            assert kids[0].version_id == r.id

            fact_kids = list(
                (
                    await session.execute(
                        select(ApplicationVersionFact).where(
                            ApplicationVersionFact.version_id == r.id
                        )
                    )
                ).scalars().all()
            )
            assert len(fact_kids) == 1
            assert fact_kids[0].document_fact_id == fact_id
            assert fact_kids[0].document_id == doc_id


@pytest.mark.asyncio
async def test_deliberate_rollback_leaves_no_partial_version(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        app_id, doc_id, fact_id = await _seed_application_with_evidence(session, org_id)

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        app = await session.get(Application, app_id)
        version = await freeze_application_version(
            session,
            application=app,
            organisation_id=org_id,
            freeze_note="will-rollback",
        )
        version_id = version.id
        # Child rows exist before rollback
        kids = list(
            (
                await session.execute(
                    select(ApplicationVersionDocument).where(
                        ApplicationVersionDocument.version_id == version_id
                    )
                )
            ).scalars().all()
        )
        assert len(kids) == 1
        fact_kids = list(
            (
                await session.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version_id
                    )
                )
            ).scalars().all()
        )
        assert len(fact_kids) == 1
        await session.rollback()

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        gone = await session.get(ApplicationVersion, version_id)
        assert gone is None
        count = (
            await session.execute(
                select(ApplicationVersion).where(ApplicationVersion.application_id == app_id)
            )
        ).scalars().all()
        assert list(count) == []
        orphan_docs = list(
            (
                await session.execute(
                    select(ApplicationVersionDocument).where(
                        ApplicationVersionDocument.version_id == version_id
                    )
                )
            ).scalars().all()
        )
        assert orphan_docs == []
        orphan_facts = list(
            (
                await session.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version_id
                    )
                )
            ).scalars().all()
        )
        assert orphan_facts == []
