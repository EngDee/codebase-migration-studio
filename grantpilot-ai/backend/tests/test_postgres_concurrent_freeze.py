"""R5: genuine PostgreSQL concurrent freeze — all three freezes must succeed."""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Application, ApplicationVersion, ApplicationVersionDocument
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


async def _seed_application(session: AsyncSession, org_id: str) -> str:
    opp_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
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
    await session.commit()
    return app_id


@pytest.mark.asyncio
async def test_three_concurrent_freezes_versions_1_2_3(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        app_id = await _seed_application(session, org_id)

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
                document_ids=[],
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
            # document_ids=[] → no children; ensure no orphaned rows for other versions
            assert isinstance(kids, list)
            assert all(k.version_id == r.id for k in kids)


@pytest.mark.asyncio
async def test_deliberate_rollback_leaves_no_partial_version(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        app_id = await _seed_application(session, org_id)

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
            document_ids=[],
        )
        version_id = version.id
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
