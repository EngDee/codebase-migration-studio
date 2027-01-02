"""End-to-end fixture workflow: discover → verify → match → draft → freeze → approve → communicate."""
import io

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FundingOpportunity
from app.services.email import clear_dry_run_outbox, get_dry_run_outbox
from tests.auth_helpers import csrf_headers, register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    clear_dry_run_outbox()
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    clear_dry_run_outbox()


@pytest.mark.asyncio
async def test_fixture_e2e_discovery_to_approved_communication():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(
            client,
            email="e2e-founder@example.com",
            organisation_name="E2E Climate Coop",
        )
        headers = csrf_headers(data["csrf_token"])

        await client.put(
            "/api/v1/profile",
            headers=headers,
            json={
                "company_name": "E2E Climate Coop",
                "country": "Kenya",
                "sector": "Climate & environment",
                "stage": "Early stage",
                "summary": "Community climate adaptation cooperative serving smallholders in Kenya.",
            },
        )

        scan = await client.post("/api/v1/discovery/run", headers=headers)
        assert scan.status_code == 200, scan.text
        body = scan.json()
        assert body.get("job_id"), body
        assert body.get("status") in ("accepted", "ok")

        async with SessionLocal() as db:
            rows = list((await db.execute(select(FundingOpportunity))).scalars().all())
            assert rows
            for r in rows:
                r.verification_status = "verified"
                r.record_type = "open_call"
                r.countries = r.countries or "KE"
            await db.commit()
            opp_id = rows[0].id

        opps = await client.get("/api/v1/opportunities")
        assert opps.status_code == 200, opps.text
        payload = opps.json()
        items = payload if isinstance(payload, list) else (
            payload.get("items") or payload.get("opportunities") or []
        )
        assert len(items) >= 1, "Expected verified opportunities after human verification"

        created = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": opp_id},
        )
        assert created.status_code in (200, 201), created.text
        app_id = created.json()["id"]

        # R3 contract: upload evidence and associate before draft/freeze
        files = {"file": ("e2e-evidence.pdf", io.BytesIO(b"%PDF-1.4 e2e evidence"), "application/pdf")}
        up = await client.post(
            "/api/v1/documents",
            headers=headers,
            files=files,
            data={"category": "registration"},
        )
        assert up.status_code == 200, up.text
        doc_id = up.json()["id"]
        assoc = await client.put(
            f"/api/v1/applications/{app_id}/documents",
            headers=headers,
            json={"document_ids": [doc_id]},
        )
        assert assoc.status_code == 200, assoc.text
        assert len(assoc.json()) == 1

        elig = await client.post(
            f"/api/v1/applications/{app_id}/run-eligibility", headers=headers
        )
        assert elig.status_code == 200, elig.text

        draft = await client.post(
            f"/api/v1/applications/{app_id}/run-draft", headers=headers
        )
        assert draft.status_code == 200, draft.text

        freeze = await client.post(
            f"/api/v1/applications/{app_id}/versions",
            headers=headers,
            json={"freeze_note": "e2e package"},
        )
        assert freeze.status_code == 200, freeze.text
        version = freeze.json()
        version_id = version["id"]
        package_hash = version["package_hash"]

        subject = "Question about application process"
        msg_body = "Hello, we are preparing materials and would like to confirm documentation."
        req = await client.post(
            f"/api/v1/applications/{app_id}/request-approval",
            headers=headers,
            json={
                "action": "send_funder_email",
                "application_version_id": version_id,
                "package_hash": package_hash,
                "to_email": "funder@example.org",
                "subject": subject,
                "body": msg_body,
            },
        )
        assert req.status_code == 200, req.text
        preview = req.json().get("message_preview") or {}
        assert "Sent via GrantPilot" in (preview.get("body") or "")
        approval = req.json()["token"]

        blocked = await client.post(
            "/api/v1/communications/follow-up",
            headers=headers,
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Introduction",
                "body": "We would like to introduce our organisation.",
                "application_version_id": version_id,
                "package_hash": package_hash,
            },
        )
        assert blocked.status_code == 403

        decided = await client.post(
            "/api/v1/applications/approvals/decide",
            headers=headers,
            json={"token": approval, "decide": "approved"},
        )
        assert decided.status_code == 200, decided.text

        sent = await client.post(
            "/api/v1/communications/follow-up",
            headers=headers,
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": subject,
                "body": msg_body,
                "application_version_id": version_id,
                "package_hash": package_hash,
            },
        )
        assert sent.status_code == 200, sent.text
        assert sent.json()["approval_token_status"] == "consumed"
        assert sent.json().get("content_digest")
        assert sent.json().get("outbox_id")

        funder_mail = [
            m
            for m in get_dry_run_outbox()
            if "funder@example.org" in (m.to_addresses or [])
        ]
        assert len(funder_mail) == 1
