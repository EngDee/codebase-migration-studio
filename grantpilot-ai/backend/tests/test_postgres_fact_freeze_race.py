"""PostgreSQL concurrency: fact confirmation vs freeze; dual-action approval."""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Application, ApplicationVersion, ApplicationVersionFact, ApprovalToken
from app.services.application_versions import freeze_application_version
from app.workflow import issue_approval_token

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql")

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL (PostgreSQL)",
)


@pytest_asyncio.fixture
async def app_engine():
    eng = create_async_engine(APP_URL, echo=False, pool_size=8)
    yield eng
    await eng.dispose()


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _seed(session: AsyncSession, org_id: str) -> tuple[str, str, str]:
    opp_id = str(uuid.uuid4())
    app_id = str(uuid.uuid4())
    doc_id = str(uuid.uuid4())
    fact_id = str(uuid.uuid4())
    await session.execute(
        text("INSERT INTO organisations (id, name) VALUES (:id, :name) ON CONFLICT DO NOTHING"),
        {"id": org_id, "name": "Race Org"},
    )
    await session.execute(
        text(
            "INSERT INTO funding_opportunities "
            "(id, title, opportunity_type, verification_status, status, record_type) "
            "VALUES (:id, 'R', 'grant', 'verified', 'active', 'open_call')"
        ),
        {"id": opp_id},
    )
    await session.execute(
        text(
            "INSERT INTO applications "
            "(id, organisation_id, opportunity_id, status, draft_json) "
            "VALUES (:id, :org, :opp, 'draft', "
            "'{\"title\": \"D\", \"sections\": [], \"mode\": \"deterministic\", "
            "\"generation_meta\": {\"evidence_selection_fingerprint\": \"x\"}}')"
        ),
        {"id": app_id, "org": org_id, "opp": opp_id},
    )
    await session.execute(
        text(
            "INSERT INTO documents "
            "(id, organisation_id, filename, category, size_bytes, storage_key, content_hash) "
            "VALUES (:id, :org, 'e.pdf', 'registration', 10, :sk, :ch)"
        ),
        {"id": doc_id, "org": org_id, "sk": f"{org_id}/e.pdf", "ch": "b" * 64},
    )
    await session.execute(
        text(
            "INSERT INTO application_documents "
            "(id, organisation_id, application_id, document_id, role) "
            "VALUES (:id, :org, :app, :doc, 'registration')"
        ),
        {"id": str(uuid.uuid4()), "org": org_id, "app": app_id, "doc": doc_id},
    )
    await session.execute(
        text(
            "INSERT INTO document_facts "
            "(id, organisation_id, document_id, fact_key, fact_value, status, confidence) "
            "VALUES (:id, :org, :doc, 'reg_number', 'REG-1', 'pending', 0.9)"
        ),
        {"id": fact_id, "org": org_id, "doc": doc_id},
    )
    await session.commit()
    return app_id, doc_id, fact_id


@pytest.mark.asyncio
async def test_confirm_then_freeze_sees_confirmed_fact(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        app_id, doc_id, fact_id = await _seed(session, org_id)

    async def confirm():
        async with factory() as session:
            await session.execute(
                text("SELECT set_config('app.current_org_id', :org, false)"),
                {"org": org_id},
            )
            # Serialize against application row like production confirm path
            await session.execute(
                text("SELECT id FROM applications WHERE id = :id FOR UPDATE"),
                {"id": app_id},
            )
            await session.execute(
                text(
                    "UPDATE document_facts SET status = 'confirmed' "
                    "WHERE id = :id AND organisation_id = :org"
                ),
                {"id": fact_id, "org": org_id},
            )
            await session.commit()

    async def freeze():
        async with factory() as session:
            await session.execute(
                text("SELECT set_config('app.current_org_id', :org, false)"),
                {"org": org_id},
            )
            app = await session.get(Application, app_id)
            version = await freeze_application_version(
                session, application=app, organisation_id=org_id
            )
            await session.commit()
            return version.id

    await confirm()
    version_id = await freeze()

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        facts = list(
            (
                await session.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version_id
                    )
                )
            ).scalars().all()
        )
        assert len(facts) == 1
        assert facts[0].document_fact_id == fact_id
        assert facts[0].fact_value == "REG-1"


@pytest.mark.asyncio
async def test_concurrent_different_action_approval_only_one_pending(app_engine):
    factory = _factory(app_engine)
    org_id = str(uuid.uuid4())
    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        app_id, doc_id, fact_id = await _seed(session, org_id)
        await session.execute(
            text(
                "UPDATE document_facts SET status = 'confirmed' "
                "WHERE id = :id"
            ),
            {"id": fact_id},
        )
        app = await session.get(Application, app_id)
        version = await freeze_application_version(
            session, application=app, organisation_id=org_id
        )
        await session.commit()
        version_id = version.id
        package_hash = version.package_hash

    async def issue(action: str):
        async with factory() as session:
            await session.execute(
                text("SELECT set_config('app.current_org_id', :org, false)"),
                {"org": org_id},
            )
            app = await session.get(Application, app_id)
            try:
                token = await issue_approval_token(
                    session,
                    application=app,
                    action=action,
                    requested_by=None,
                    application_version_id=version_id,
                    package_hash=package_hash,
                )
                await session.commit()
                return ("ok", token.id, action)
            except Exception as exc:  # noqa: BLE001
                await session.rollback()
                return ("err", str(exc), action)

    results = await asyncio.gather(
        issue("external_submit"),
        issue("send_funder_email"),
    )
    oks = [r for r in results if r[0] == "ok"]
    errs = [r for r in results if r[0] == "err"]
    assert len(oks) == 1, results
    assert len(errs) == 1, results

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        pending = list(
            (
                await session.execute(
                    select(ApprovalToken).where(
                        ApprovalToken.application_id == app_id,
                        ApprovalToken.application_version_id == version_id,
                        ApprovalToken.status == "pending",
                    )
                )
            ).scalars().all()
        )
        assert len(pending) == 1
        app = await session.get(Application, app_id)
        assert app.status == "pending_approval"
