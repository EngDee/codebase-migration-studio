"""End-to-end fixture workflow: discover → match → draft → approve → communicate."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.services.email import clear_dry_run_outbox, get_dry_run_outbox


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
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "e2e-founder@example.com",
                "password": "password123",
                "organisation_name": "E2E Climate Coop",
            },
        )
        assert reg.status_code == 200, reg.text
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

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

        # 1–2 Fixture discovery (offline)
        scan = await client.post("/api/v1/discovery/run", headers=headers)
        assert scan.status_code == 200, scan.text
        body = scan.json()
        assert body.get("status") == "ok"
        assert body.get("mode") == "fixtures"

        opps = await client.get("/api/v1/opportunities", headers=headers)
        assert opps.status_code == 200, opps.text
        payload = opps.json()
        items = payload if isinstance(payload, list) else (
            payload.get("items") or payload.get("opportunities") or []
        )
        assert len(items) >= 1, "Expected fixture opportunities after discovery run"
        opp_id = items[0]["id"]

        # 3–6 Application pipeline
        created = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": opp_id},
        )
        assert created.status_code in (200, 201), created.text
        app_id = created.json()["id"]

        elig = await client.post(
            f"/api/v1/applications/{app_id}/run-eligibility", headers=headers
        )
        assert elig.status_code == 200, elig.text

        draft = await client.post(
            f"/api/v1/applications/{app_id}/run-draft", headers=headers
        )
        assert draft.status_code == 200, draft.text

        # 7 Request approval
        req = await client.post(
            f"/api/v1/applications/{app_id}/request-approval",
            headers=headers,
            json={"action": "send_funder_email"},
        )
        assert req.status_code == 200, req.text
        approval = req.json()["token"]

        # 8 Unapproved external action rejected
        blocked = await client.post(
            "/api/v1/communications/follow-up",
            headers=headers,
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Introduction",
                "body": "We would like to introduce our organisation.",
            },
        )
        assert blocked.status_code == 403

        decided = await client.post(
            "/api/v1/applications/approvals/decide",
            headers=headers,
            json={"token": approval, "decide": "approved"},
        )
        assert decided.status_code == 200, decided.text

        # 9 Approved communication (dry-run) with content digest
        sent = await client.post(
            "/api/v1/communications/follow-up",
            headers=headers,
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Question about application process",
                "body": "Hello, we are preparing materials and would like to confirm documentation.",
            },
        )
        assert sent.status_code == 200, sent.text
        assert sent.json()["approval_token_status"] == "consumed"
        assert sent.json().get("content_digest")

        funder_mail = [
            m
            for m in get_dry_run_outbox()
            if "funder@example.org" in (m.to_addresses or [])
        ]
        assert len(funder_mail) == 1
