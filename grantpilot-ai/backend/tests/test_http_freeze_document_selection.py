"""R2/R3: HTTP freeze uses saved associations only; no document_ids override."""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.main import app as fastapi_app
from app.models import (
    Application,
    ApplicationDocument,
    ApplicationVersionDocument,
    ApplicationVersionFact,
    Document,
    DocumentFact,
    FundingOpportunity,
    StartupProfile,
)
from tests.auth_helpers import csrf_headers, register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _seed_draft_app(org_id: str, user_id: str) -> str:
    async with SessionLocal() as db:
        db.add(
            StartupProfile(
                organisation_id=org_id,
                company_name="Freeze Co",
                country="KE",
                sector="tech",
            )
        )
        opp = FundingOpportunity(
            title="HTTP Freeze Grant",
            funder="Test",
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
            draft_json=None,
            quality_json=None,
            created_by=user_id,
        )
        db.add(application)
        await db.commit()
        await db.refresh(application)
        return application.id


@pytest.mark.asyncio
async def test_http_freeze_selected_docs_and_confirmed_facts_only():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="httpfreeze@example.com")
        headers = csrf_headers(data["csrf_token"])
        org_id = data["organisation_id"]
        app_id = await _seed_draft_app(org_id, data["user_id"])

        async with SessionLocal() as db:
            d1 = Document(
                organisation_id=org_id,
                filename="selected1.pdf",
                category="registration",
                size_bytes=10,
                storage_key=f"{org_id}/s1.pdf",
                content_hash="a" * 64,
            )
            d2 = Document(
                organisation_id=org_id,
                filename="selected2.pdf",
                category="other",
                size_bytes=11,
                storage_key=f"{org_id}/s2.pdf",
                content_hash="b" * 64,
            )
            d3 = Document(
                organisation_id=org_id,
                filename="unselected.pdf",
                category="other",
                size_bytes=12,
                storage_key=f"{org_id}/u.pdf",
                content_hash="c" * 64,
            )
            db.add_all([d1, d2, d3])
            await db.flush()

            confirmed = DocumentFact(
                organisation_id=org_id,
                document_id=d1.id,
                fact_key="reg_number",
                fact_value="REG-1",
                status="confirmed",
                confirmed_by=data["user_id"],
            )
            unconfirmed = DocumentFact(
                organisation_id=org_id,
                document_id=d1.id,
                fact_key="draft_note",
                fact_value="pending",
                status="pending",
            )
            other_doc_confirmed = DocumentFact(
                organisation_id=org_id,
                document_id=d3.id,
                fact_key="should_exclude",
                fact_value="no",
                status="confirmed",
                confirmed_by=data["user_id"],
            )
            db.add_all([confirmed, unconfirmed, other_doc_confirmed])
            # Associate only d1 and d2
            db.add_all(
                [
                    ApplicationDocument(
                        organisation_id=org_id,
                        application_id=app_id,
                        document_id=d1.id,
                        role="registration",
                    ),
                    ApplicationDocument(
                        organisation_id=org_id,
                        application_id=app_id,
                        document_id=d2.id,
                        role="other",
                    ),
                ]
            )
            await db.commit()
            await db.refresh(d1)
            await db.refresh(d2)
            await db.refresh(d3)
            await db.refresh(confirmed)
            id1, id2, id3 = d1.id, d2.id, d3.id
            confirmed_id = confirmed.id

        # Generate draft so fingerprint is stored
        draft = await client.post(
            f"/api/v1/applications/{app_id}/run-draft",
            headers=headers,
        )
        assert draft.status_code == 200, draft.text

        # Freeze without document_ids
        freeze = await client.post(
            f"/api/v1/applications/{app_id}/versions",
            headers=headers,
            json={"freeze_note": "two docs"},
        )
        assert freeze.status_code == 200, freeze.text
        version_id = freeze.json()["id"]

        async with SessionLocal() as db:
            docs = list(
                (
                    await db.execute(
                        select(ApplicationVersionDocument).where(
                            ApplicationVersionDocument.version_id == version_id
                        )
                    )
                ).scalars().all()
            )
            frozen_doc_ids = {r.document_id for r in docs}
            assert frozen_doc_ids == {id1, id2}
            assert id3 not in frozen_doc_ids

            facts = list(
                (
                    await db.execute(
                        select(ApplicationVersionFact).where(
                            ApplicationVersionFact.version_id == version_id
                        )
                    )
                ).scalars().all()
            )
            fact_ids = {f.document_fact_id for f in facts}
            assert confirmed_id in fact_ids
            assert len(facts) == 1
            assert all(f.document_id in {id1, id2} for f in facts)


@pytest.mark.asyncio
async def test_http_freeze_rejects_document_ids_override():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="org1final@example.com")
        headers = csrf_headers(data["csrf_token"])
        app_id = await _seed_draft_app(data["organisation_id"], data["user_id"])

        freeze = await client.post(
            f"/api/v1/applications/{app_id}/versions",
            headers=headers,
            json={"document_ids": ["00000000-0000-0000-0000-000000000099"]},
        )
        assert freeze.status_code == 422, freeze.text
