"""PostgreSQL concurrency: fact confirmation vs freeze; dual-action approval."""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Application, ApplicationVersionFact, ApprovalToken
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
async def test_concurrent_confirm_and_freeze_consistent_snapshot(app_engine):
    """True concurrent confirm ∥ freeze: frozen snapshot is consistent with lock order.

    Both paths serialize on the application row (FOR UPDATE).
    Outcomes after both commit:
    - If confirm wins first: frozen version includes the confirmed fact.
    - If freeze wins first: frozen version has zero facts (fact was still pending);
      live document_facts becomes confirmed afterward.
    Never: partial/orphan AVF rows or a frozen fact whose live status was never confirmed
    at snapshot time beyond these two serializations.
    """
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
            return "confirmed"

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

    confirm_result, version_id = await asyncio.gather(confirm(), freeze())
    assert confirm_result == "confirmed"
    assert version_id

    async with factory() as session:
        await session.execute(
            text("SELECT set_config('app.current_org_id', :org, false)"),
            {"org": org_id},
        )
        live = (
            await session.execute(
                text(
                    "SELECT status FROM document_facts "
                    "WHERE id = :id AND organisation_id = :org"
                ),
                {"id": fact_id, "org": org_id},
            )
        ).scalar_one()
        assert live == "confirmed"

        facts = list(
            (
                await session.execute(
                    select(ApplicationVersionFact).where(
                        ApplicationVersionFact.version_id == version_id
                    )
                )
            ).scalars().all()
        )
        # Exactly one of the two serializations: include confirmed fact, or empty snapshot.
        assert len(facts) in (0, 1), facts
        if len(facts) == 1:
            assert facts[0].document_fact_id == fact_id
            assert facts[0].fact_value == "REG-1"
            assert facts[0].document_id == doc_id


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
