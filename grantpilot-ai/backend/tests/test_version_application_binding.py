"""R1: version must belong to the same application as the token.
R4: concurrent decide — only one decision succeeds.
"""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app import storage as storage_service
from app.db import Base, SessionLocal, engine, init_db
from app.main import app as fastapi_app
from app.models import Application, ApplicationDocument, ApprovalToken, Document, FundingOpportunity
from app.services.application_versions import freeze_application_version
from app.services.package_hash import content_hash_bytes
from app.workflow import decide_approval, issue_approval_token
from tests.auth_helpers import register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _seed(org_id: str, title: str = "A") -> tuple[str, str]:
    payload = b"binding-evidence"
    content_hash = content_hash_bytes(payload)
    async with SessionLocal() as db:
        opp = FundingOpportunity(
            title=title,
            funder="T",
            opportunity_type="grant",
            verification_status="verified",
            status="active",
            record_type="open_call",
        )
        db.add(opp)
        await db.flush()
        application = Application(
            organisation_id=org_id,
            opportunity_id=opp.id,
            status="draft",
            eligibility_json='{"score": 1}',
            draft_json='{"title": "D", "sections": [], "mode": "deterministic"}',
            quality_json='{"approved_for_pending": true}',
        )
        db.add(application)
        await db.flush()
        storage_key = f"{org_id}/{application.id}_b.pdf"
        storage_service.get_backend().put_bytes(org_id, storage_key, payload, "application/pdf")
        doc = Document(
            organisation_id=org_id,
            filename="b.pdf",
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
                application_id=application.id,
                document_id=doc.id,
                role="registration",
            )
        )
        await db.commit()
        await db.refresh(application)
        await db.refresh(doc)
        return application.id, doc.id


@pytest.mark.asyncio
async def test_decide_rejects_version_from_different_application_same_org():
    """Same organisation, wrong application version binding — must fail."""
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="bind-wrong-app@example.com")
        org_id = data["organisation_id"]
        app1_id, doc1 = await _seed(org_id, "App1")
        app2_id, doc2 = await _seed(org_id, "App2")

        async with SessionLocal() as db:
            app1 = await db.get(Application, app1_id)
            app2 = await db.get(Application, app2_id)
            v1 = await freeze_application_version(
                db, application=app1, organisation_id=org_id
            )
            v2 = await freeze_application_version(
                db, application=app2, organisation_id=org_id
            )
            # Token for app1 but try to bind app2's version id (simulate tamper)
            token = await issue_approval_token(
                db,
                application=app1,
                action="external_submit",
                requested_by=data["user_id"],
                application_version_id=v1.id,
                package_hash=v1.package_hash,
            )
            # Force token to point at wrong application version (same org)
            token.application_version_id = v2.id
            token.package_hash = v2.package_hash
            await db.commit()
            token_value = token.token

        async with SessionLocal() as db:
            with pytest.raises(Exception) as exc:
                await decide_approval(
                    db,
                    token_value=token_value,
                    organisation_id=org_id,
                    decide="approved",
                    decided_by=data["user_id"],
                )
            msg = str(exc.value).lower()
            assert (
                "does not belong" in msg
                or "application version" in msg
                or "400" in msg
            ), f"Expected wrong-application rejection, got: {exc.value}"
            row = (
                await db.execute(select(ApprovalToken).where(ApprovalToken.token == token_value))
            ).scalar_one()
            assert row.status == "pending"


@pytest.mark.asyncio
async def test_concurrent_decide_only_one_succeeds():
    """R4: two concurrent decisions — exactly one wins."""
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="bind-concurrent@example.com")
        org_id = data["organisation_id"]
        app_id, doc_id = await _seed(org_id)

        async with SessionLocal() as db:
            app_row = await db.get(Application, app_id)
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

        async def _decide(decision: str):
            async with SessionLocal() as db:
                try:
                    row = await decide_approval(
                        db,
                        token_value=token_value,
                        organisation_id=org_id,
                        decide=decision,
                        decided_by=data["user_id"],
                    )
                    await db.commit()
                    return row.status
                except Exception as exc:
                    await db.rollback()
                    return f"err:{exc}"

        results = await asyncio.gather(_decide("approved"), _decide("rejected"))
        successes = [r for r in results if r in ("approved", "rejected")]
        assert len(successes) == 1, f"Expected exactly one success, got {results}"

        async with SessionLocal() as db:
            row = (
                await db.execute(select(ApprovalToken).where(ApprovalToken.token == token_value))
            ).scalar_one()
            assert row.status in ("approved", "rejected")
            assert row.status == successes[0]
