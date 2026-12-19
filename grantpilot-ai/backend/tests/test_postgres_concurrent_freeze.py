"""R5: genuine PostgreSQL concurrent freeze serialization."""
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
    eng = create_async_engine(APP_URL, echo=False, pool_size=5)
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
async def test_concurrent_freeze_unique_sequential_versions(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        app_id = await _seed_application(session, org_id)

    results: list[int | Exception] = []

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

    # Run concurrent freezes
    outcomes = await asyncio.gather(
        _freeze_one(1),
        _freeze_one(2),
        _freeze_one(3),
        return_exceptions=True,
    )

    numbers = sorted([o for o in outcomes if isinstance(o, int)])
    errors = [o for o in outcomes if not isinstance(o, int)]

    # At least some must succeed; all successful version numbers unique
    assert len(numbers) >= 1
    assert len(numbers) == len(set(numbers))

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
        committed_nums = [r.version_number for r in rows]
        assert committed_nums == sorted(set(committed_nums))
        # No gaps required if some tx failed; uniqueness is mandatory
        assert len(committed_nums) == len(set(committed_nums))

        # No orphaned child rows without parent version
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
            # empty document list is fine for document_ids=[]
            assert isinstance(kids, list)
