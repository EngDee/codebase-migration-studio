"""Approval gate: external submit blocked without founder-approved token."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FundingOpportunity


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    async with SessionLocal() as db:
        db.add(
            FundingOpportunity(
                id="opp-approve-1",
                title="Verified Approval Test Grant",
                funder="Test Agency",
                opportunity_type="grant",
                record_type="open_call",
                summary=(
                    "This opportunity supports climate projects in Kenya for early stage teams. "
                    "Extra text ensures eligibility source depth for tests."
                ),
                verification_status="verified",
                countries="KE",
                sectors="Climate",
                source_url="https://www.undp.org/kenya/example-call",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _auth_client() -> tuple[AsyncClient, str]:
    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "approver@example.com",
            "password": "password123",
            "organisation_name": "Approve Org",
        },
    )
    assert reg.status_code == 200, reg.text
    token = reg.json()["access_token"]
    await client.put(
        "/api/v1/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "company_name": "Approve Org Ltd",
            "country": "Kenya",
            "sector": "Climate & environment",
            "stage": "Early stage",
            "summary": "Climate adaptation cooperative.",
        },
    )
    return client, token


@pytest.mark.asyncio
async def test_external_submit_blocked_without_approval():
    client, token = await _auth_client()
    headers = {"Authorization": f"Bearer {token}"}
    try:
        created = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-approve-1"},
        )
        assert created.status_code == 200, created.text
        app_id = created.json()["id"]

        blocked = await client.post(
            f"/api/v1/applications/{app_id}/external-submit",
            headers=headers,
            json={},
        )
        assert blocked.status_code == 403
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_full_approval_flow_allows_submit():
    client, token = await _auth_client()
    headers = {"Authorization": f"Bearer {token}"}
    try:
        created = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-approve-1"},
        )
        app_id = created.json()["id"]

        elig = await client.post(f"/api/v1/applications/{app_id}/run-eligibility", headers=headers)
        assert elig.status_code == 200, elig.text
        assert elig.json()["status"] == "eligibility"

        draft = await client.post(f"/api/v1/applications/{app_id}/run-draft", headers=headers)
        assert draft.status_code == 200, draft.text
        assert draft.json()["status"] == "draft"

        req = await client.post(
            f"/api/v1/applications/{app_id}/request-approval",
            headers=headers,
            json={"action": "external_submit"},
        )
        assert req.status_code == 200, req.text
        approval_token = req.json()["token"]
        assert req.json()["application_status"] == "pending_approval"

        mid = await client.post(
            f"/api/v1/applications/{app_id}/external-submit",
            headers=headers,
            json={},
        )
        assert mid.status_code == 403

        decided = await client.post(
            "/api/v1/applications/approvals/decide",
            headers=headers,
            json={"token": approval_token, "decide": "approved"},
        )
        assert decided.status_code == 200, decided.text
        assert decided.json()["application_status"] == "approved"

        submitted = await client.post(
            f"/api/v1/applications/{app_id}/external-submit",
            headers=headers,
            json={"note": "Founder confirmed package export"},
        )
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["status"] == "submitted"

        again = await client.post(
            f"/api/v1/applications/{app_id}/external-submit",
            headers=headers,
            json={},
        )
        assert again.status_code == 403
    finally:
        await client.aclose()
