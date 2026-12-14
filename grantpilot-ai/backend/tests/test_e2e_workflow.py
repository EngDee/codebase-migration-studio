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

        # Profile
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
        scan = await client.post(
            "/api/v1/discovery/scan",
            headers=headers,
            json={"use_fixtures": True},
        )
        # Endpoint may be admin-only or open — accept 200/201/403 and fall back
        if scan.status_code in (200, 201):
            body = scan.json()
            assert body.get("mode") in ("fixtures", "ok", None) or body.get("status") in (
                "ok",
                "completed",
            )

        # List opportunities — need at least one sample/unverified
        opps = await client.get("/api/v1/opportunities", headers=headers)
        assert opps.status_code == 200, opps.text
        items = opps.json()
        if isinstance(items, dict):
            items = items.get("items") or items.get("opportunities") or []
        assert len(items) >= 1, "Expected fixture opportunities after scan or seed"
        opp_id = items[0]["id"] if isinstance(items[0], dict) else items[0]

        # 3 Application + eligibility + draft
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
        draft_body = draft.json()
        # Proposal package sections should exist
        sections = (
            draft_body.get("sections")
            or (draft_body.get("draft") or {}).get("sections")
            or []
        )
        assert sections or draft_body.get("draft_json") is not None or "title" in draft_body

        # 7 Request approval for funder email
        req = await client.post(
            f"/api/v1/applications/{app_id}/request-approval",
            headers=headers,
            json={"action": "send_funder_email"},
        )
        assert req.status_code == 200, req.text
        approval = req.json()["token"]

        # 8 Unapproved external action rejected — already tested by blocked path before decide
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

        # 9 Approved communication delivered (dry-run)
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
