"""Follow-up email requires approved send_funder_email token."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FundingOpportunity
from app.services.email import clear_dry_run_outbox, get_dry_run_outbox


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    clear_dry_run_outbox()
    await init_db()
    async with SessionLocal() as db:
        db.add(
            FundingOpportunity(
                id="opp-mail-1",
                title="[SAMPLE] Mail Test Grant",
                funder="Fixture Fund",
                opportunity_type="grant",
                summary=(
                    "Climate adaptation support in Kenya for early stage organisations. "
                    "Enough summary text for eligibility depth checks during setup."
                ),
                verification_status="sample",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    clear_dry_run_outbox()


async def _setup_approved_app(client: AsyncClient, token: str, action: str) -> str:
    headers = {"Authorization": f"Bearer {token}"}
    await client.put(
        "/api/v1/profile",
        headers=headers,
        json={
            "company_name": "Mail Org",
            "country": "Kenya",
            "sector": "Climate & environment",
            "stage": "Early stage",
            "summary": "Climate work",
        },
    )
    created = await client.post(
        "/api/v1/applications",
        headers=headers,
        json={"opportunity_id": "opp-mail-1"},
    )
    app_id = created.json()["id"]
    await client.post(f"/api/v1/applications/{app_id}/run-eligibility", headers=headers)
    await client.post(f"/api/v1/applications/{app_id}/run-draft", headers=headers)
    req = await client.post(
        f"/api/v1/applications/{app_id}/request-approval",
        headers=headers,
        json={"action": action},
    )
    assert req.status_code == 200, req.text
    approval = req.json()["token"]
    decided = await client.post(
        "/api/v1/applications/approvals/decide",
        headers=headers,
        json={"token": approval, "decide": "approved"},
    )
    assert decided.status_code == 200, decided.text
    return app_id


@pytest.mark.asyncio
async def test_follow_up_blocked_without_email_approval():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "mail1@example.com",
                "password": "password123",
                "organisation_name": "Mail Org 1",
            },
        )
        token = reg.json()["access_token"]
        # Approve external_submit only — not send_funder_email
        app_id = await _setup_approved_app(client, token, "external_submit")
        blocked = await client.post(
            "/api/v1/communications/follow-up",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Introduction",
                "body": "We would like to introduce our organisation and ask about the process.",
            },
        )
        assert blocked.status_code == 403
        assert get_dry_run_outbox() == []


@pytest.mark.asyncio
async def test_follow_up_sends_after_email_approval():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "mail2@example.com",
                "password": "password123",
                "organisation_name": "Mail Org 2",
            },
        )
        token = reg.json()["access_token"]
        app_id = await _setup_approved_app(client, token, "send_funder_email")
        sent = await client.post(
            "/api/v1/communications/follow-up",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Question about application process",
                "body": "Hello, we are preparing materials and would like to confirm eligibility documentation.",
            },
        )
        assert sent.status_code == 200, sent.text
        assert sent.json()["status"] == "dry_run"
        assert sent.json()["message_id"]
        outbox = get_dry_run_outbox()
        assert len(outbox) == 1
        assert outbox[0].to_addresses == ["funder@example.org"]

        # Token consumed
        again = await client.post(
            "/api/v1/communications/follow-up",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "application_id": app_id,
                "to_email": "funder@example.org",
                "subject": "Second try",
                "body": "Should not send without a new approval token from the founder.",
            },
        )
        assert again.status_code == 403
