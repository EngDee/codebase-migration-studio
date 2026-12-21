"""R4: approval binding integrity through real decide and consume paths."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app import storage as storage_service
from app.db import Base, SessionLocal, engine, init_db
from app.main import app as fastapi_app
from app.models import (
    Application,
    ApplicationDocument,
    ApplicationVersion,
    ApprovalToken,
    Document,
    FundingOpportunity,
)
from app.services.application_versions import freeze_application_version
from app.services.package_hash import content_hash_bytes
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
    payload = b"matrix-evidence"
    content_hash = content_hash_bytes(payload)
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
        await db.flush()
        storage_key = f"{org_id}/{app.id}_matrix.pdf"
        storage_service.get_backend().put_bytes(org_id, storage_key, payload, "application/pdf")
        doc = Document(
            organisation_id=org_id,
            filename="matrix.pdf",
            category="registration",
            size_bytes=len(payload),
            storage_key=storage_key,
            content_hash=content_hash,
        )
        db.add(doc)
        await db.flush()
        db.add(
            ApplicationDocument(
                organisation_id=org_id,
                application_id=app.id,
                document_id=doc.id,
                role="registration",
            )
        )
        await db.commit()
        await db.refresh(app)
        return app


@pytest.mark.asyncio
async def test_unbound_legacy_token_rejected_at_decide_and_consume():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="unbound@example.com")
        org_id = data["organisation_id"]
        application = await _seed(org_id)

        async with SessionLocal() as db:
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
            app_row = await db.get(Application, application.id)
            app_row.status = "approved"
            await db.commit()

            with pytest.raises(Exception):
                await decide_approval(
                    db,
                    token_value="legacy-unbound-token-value",
                    organisation_id=org_id,
                    decide="approved",
                    decided_by=data["user_id"],
                )

            # Force approved unbound for consume path
            token.status = "approved"
            await db.commit()

            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=application.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id="00000000-0000-0000-0000-000000000001",
                    package_hash="a" * 64,
                )


@pytest.mark.asyncio
async def test_tampered_snapshot_fails_decide_and_consume():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="tamper@example.com")
        org_id = data["organisation_id"]
        application = await _seed(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db, application=app_row, organisation_id=org_id
            )
            token = await issue_approval_token(
                db,
                application=app_row,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=version.id,
                package_hash=version.package_hash,
            )
            await db.commit()
            token_value = token.token
            version_id = version.id

            # Tamper frozen proposal snapshot (SQLite tests have no DB triggers)
            vrow = await db.get(ApplicationVersion, version_id)
            vrow.proposal_snapshot_json = '{"title": "TAMPERED", "sections": [], "mode": "deterministic"}'
            await db.commit()

            with pytest.raises(Exception):
                await decide_approval(
                    db,
                    token_value=token_value,
                    organisation_id=org_id,
                    decide="approved",
                    decided_by=data["user_id"],
                )

        # Fresh freeze + approve then tamper before consume
        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            app_row.status = "draft"
            version = await freeze_application_version(
                db, application=app_row, organisation_id=org_id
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

            vrow = await db.get(ApplicationVersion, vid)
            vrow.proposal_snapshot_json = '{"title": "TAMPERED2", "sections": [], "mode": "deterministic"}'
            await db.commit()

            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=application.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=vid,
                    package_hash=ph,
                )


@pytest.mark.asyncio
async def test_wrong_version_hash_expired_double_and_newer_version():
    """Wrong binding, one-time consume, and newer version isolation.

    Sequence (respects production approval-state guard):
    1. Reject wrong package hash / wrong version at issue.
    2. Approve token bound to v1.
    3. Reject wrong version / wrong hash at consume.
    4. Consume v1 once while application is still approved.
    5. Second consume of v1 fails.
    6. Freeze v2 via valid draft path.
    7. Consumed v1 token cannot authorise v2.
    8. v2 requires its own approval before external action.
    """
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="wrongbind@example.com")
        org_id = data["organisation_id"]
        application = await _seed(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            v1 = await freeze_application_version(
                db, application=app_row, organisation_id=org_id
            )
            await db.commit()

            # Wrong package hash at issue
            with pytest.raises(Exception):
                await issue_approval_token(
                    db,
                    application=app_row,
                    action="external_submit",
                    requested_by=data["user_id"],
                    application_version_id=v1.id,
                    package_hash="0" * 64,
                )

            # Wrong version id at issue
            with pytest.raises(Exception):
                await issue_approval_token(
                    db,
                    application=app_row,
                    action="external_submit",
                    requested_by=data["user_id"],
                    application_version_id="00000000-0000-0000-0000-000000000000",
                    package_hash=v1.package_hash,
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

            # Wrong version at consume (while still approved)
            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_row.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id="00000000-0000-0000-0000-000000000099",
                    package_hash=v1.package_hash,
                )

            # Wrong hash at consume (while still approved)
            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_row.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=v1.id,
                    package_hash="f" * 64,
                )

            # Consume v1 once while application is still approved
            await consume_approval_for_external_action(
                db,
                application_id=app_row.id,
                organisation_id=org_id,
                action="external_submit",
                application_version_id=v1.id,
                package_hash=v1.package_hash,
            )
            await db.commit()

            # Second consumption of the same binding must fail
            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_row.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=v1.id,
                    package_hash=v1.package_hash,
                )

            # Create version 2 through valid draft → freeze sequence
            app_row.status = "draft"
            await db.flush()
            v2 = await freeze_application_version(
                db, application=app_row, organisation_id=org_id
            )
            await db.commit()
            assert v2.version_number == v1.version_number + 1

            # Consumed v1 token cannot authorise v2 (token already consumed +
            # wrong binding relative to the original token)
            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_row.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=v2.id,
                    package_hash=v2.package_hash,
                )

            # A new version requires its own approval before external action
            with pytest.raises(Exception):
                await consume_approval_for_external_action(
                    db,
                    application_id=app_row.id,
                    organisation_id=org_id,
                    action="external_submit",
                    application_version_id=v2.id,
                    package_hash=v2.package_hash,
                )


@pytest.mark.asyncio
async def test_expired_token_rejected_at_consume():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="expire@example.com")
        org_id = data["organisation_id"]
        application = await _seed(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db, application=app_row, organisation_id=org_id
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


@pytest.mark.asyncio
async def test_concurrent_consumers_only_one_succeeds():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="raceconsume@example.com")
        org_id = data["organisation_id"]
        application = await _seed(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, application.id)
            version = await freeze_application_version(
                db, application=app_row, organisation_id=org_id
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
            vid, ph, aid = version.id, version.package_hash, app_row.id

        async def _consume() -> str:
            async with SessionLocal() as db:
                try:
                    await consume_approval_for_external_action(
                        db,
                        application_id=aid,
                        organisation_id=org_id,
                        action="external_submit",
                        application_version_id=vid,
                        package_hash=ph,
                    )
                    await db.commit()
                    return "ok"
                except Exception:
                    await db.rollback()
                    return "fail"

        results = await asyncio.gather(_consume(), _consume())
        assert results.count("ok") == 1
        assert results.count("fail") == 1
