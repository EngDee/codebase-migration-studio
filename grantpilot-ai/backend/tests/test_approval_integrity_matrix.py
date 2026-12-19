"""R4: approval binding integrity matrix."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app as fastapi_app
from app.models import Application, ApprovalToken, FundingOpportunity
from app.services.application_versions import freeze_application_version
from app.workflow import (
    consume_approval_for_external_action,
    decide_approval,
    issue_approval_token,
)
from tests.auth_helpers import register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _seed(org_id: str, status: str = "draft") -> Application:
    async with SessionLocal() as db:
        opp = FundingOpportunity(
            title="Matrix Grant",
            funder="T",
            opportunity_type="grant",
            verification_status="verified",
            status="active",
            record_type="open_call",
        )
        db.add(opp)
        await db.flush()
        app = Application(
            organisation_id=org_id,
            opportunity_id=opp.id,
            status=status,
            eligibility_json='{"score": 1}',
            draft_json='{"title": "D", "sections": [], "mode": "deterministic"}',
            quality_json='{"approved_for_pending": true}',
        )
        db.add(app)
        await db.commit()
        await db.refresh(app)
        return app


@pytest.mark.asyncio
async def test_unbound_legacy_token_rejected_at_decide():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="unbound@example.com")
        org_id = data["organisation_id"]
        application = await _seed(org_id)

        async with SessionLocal() as db:
            # Manually insert unbound token (legacy)
            token = ApprovalToken(
                token="legacy-unbound-token-value",
                application_id=application.id,
                organisation_id=org_id,
                action="external_submit",
                status="pending",
                application_version_id=None,
                package_hash=None,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            db.add(token)
            await db.commit()

            with pytest.raises(Exception):
                await decide_approval(
                    db,
                    token_value="legacy-unbound-token-value",
                    organisation_id=org_id,
                    decide="approved",
                    decided_by=data["user_id"],
                )


@pytest.mark.asyncio
async def test_wrong_version_and_hash_rejected():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="wrongbind@example.com")
        org_id = data["organisation_id"]
        application = await _seed(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            v1 = await freeze_application_version(
                db, application=app_row, organisation_id=org_id, document_ids=[]
            )
            await db.commit()

            with pytest.raises(Exception):
                await issue_approval_token(
                    db,
                    application=app_row,
                    action="external_submit",
                    requested_by=data["user_id"],
                    application_version_id=v1.id,
                    package_hash="0" * 64,
                )

            with pytest.raises(Exception):
                await issue_approval_token(
                    db,
                    application=app_row,
                    action="external_submit",
                    requested_by=data["user_id"],
                    application_version_id="00000000-0000-0000-0000-000000000000",
                    package_hash=v1.package_hash,
                )


@pytest.mark.asyncio
async def test_expired_token_and_double_consume():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="expire@example.com")
        org_id = data["organisation_id"]
        application = await _seed(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db, application=app_row, organisation_id=org_id, document_ids=[]
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            token.status = "approved"
            token.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            app_row.status = "approved"
            await db.commit()

            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_row.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=version.id,
                    package_hash=version.package_hash,
                )

        # Fresh non-expired for double-consume
        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db, application=app_row, organisation_id=org_id, document_ids=[]
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            token.status = "approved"
            app_row.status = "approved"
            await db.commit()
            vid, ph = version.id, version.package_hash
            aid = app_row.id

            await consume_approval_for_external_action(
                db,
                application_id=aid,
                organisation_id=org_id,
                action="external_submit",
                application_version_id=vid,
                package_hash=ph,
            )
            await db.commit()

            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=aid,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=vid,
                    package_hash=ph,
                )


@pytest.mark.asyncio
async def test_new_version_after_approval_does_not_authorize_old_binding_only():
    """Newer freeze does not invalidate prior token binding to older version."""
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="newver@example.com")
        org_id = data["organisation_id"]
        application = await _seed(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            v1 = await freeze_application_version(
                db, application=app_row, organisation_id=org_id, document_ids=[]
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=v1.id,
                package_hash=v1.package_hash,
            )
            token.status = "approved"
            app_row.status = "approved"
            await db.commit()

            # Create v2
            v2 = await freeze_application_version(
                db, application=app_row, organisation_id=org_id, document_ids=[]
            )
            await db.commit()
            assert v2.version_number == v1.version_number + 1

            # Old binding still required for consume of that token
            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_row.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=v2.id,
                    package_hash=v2.package_hash,
                )

            # Correct old binding succeeds
            await consume_approval_for_external_action(
                db,
                application_id=app_row.id,
                organisation_id=org_id,
                action="external_submit",
                application_version_id=v1.id,
                package_hash=v1.package_hash,
            )
