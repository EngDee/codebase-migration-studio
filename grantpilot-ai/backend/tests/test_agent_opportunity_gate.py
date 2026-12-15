"""Agent endpoints must enforce the shared opportunity gate (no alternate bypass)."""
from datetime import datetime, timedelta, timezone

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
                id="opp-verified-agent",
                title="Verified Open Call",
                funder="Test",
                opportunity_type="grant",
                record_type="open_call",
                summary="Climate adaptation support in Kenya for early stage organisations with enough depth.",
                verification_status="verified",
                countries="KE",
                sectors="Climate",
                status="active",
                source_url="https://www.undp.org/example",
            )
        )
        db.add(
            FundingOpportunity(
                id="opp-unverified-agent",
                title="Unverified",
                record_type="open_call",
                summary="x" * 80,
                verification_status="unverified",
                status="active",
            )
        )
        db.add(
            FundingOpportunity(
                id="opp-sample-agent",
                title="Sample",
                record_type="open_call",
                summary="x" * 80,
                verification_status="sample",
                status="active",
            )
        )
        db.add(
            FundingOpportunity(
                id="opp-expired-agent",
                title="Expired",
                record_type="open_call",
                summary="x" * 80,
                verification_status="verified",
                status="active",
                deadline=datetime.now(timezone.utc) - timedelta(days=1),
            )
        )
        db.add(
            FundingOpportunity(
                id="opp-portfolio-agent",
                title="Portfolio",
                record_type="project_portfolio",
                summary="x" * 80,
                verification_status="verified",
                status="active",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _auth(client: AsyncClient) -> dict:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "agent-gate@example.com",
            "password": "password123",
            "organisation_name": "Agent Gate Org",
        },
    )
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    await client.put(
        "/api/v1/profile",
        headers=headers,
        json={
            "company_name": "Agent Co",
            "country": "Kenya",
            "sector": "Climate & environment",
            "stage": "Early stage",
            "summary": "Climate adaptation work",
        },
    )
    return headers


@pytest.mark.asyncio
async def test_agent_eligibility_allows_verified_open_call():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _auth(client)
        ok = await client.post(
            "/api/v1/agents/eligibility",
            headers=headers,
            json={"opportunity_id": "opp-verified-agent"},
        )
        assert ok.status_code == 200, ok.text


@pytest.mark.asyncio
async def test_agent_endpoints_block_unusable_records(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_DEMO_MODE", "false")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _auth(client)
        for opp_id in (
            "opp-unverified-agent",
            "opp-sample-agent",
            "opp-expired-agent",
            "opp-portfolio-agent",
        ):
            elig = await client.post(
                "/api/v1/agents/eligibility",
                headers=headers,
                json={"opportunity_id": opp_id},
            )
            assert elig.status_code == 400, f"eligibility {opp_id}: {elig.text}"
            prop = await client.post(
                "/api/v1/agents/proposal",
                headers=headers,
                json={"opportunity_id": opp_id},
            )
            assert prop.status_code == 400, f"proposal {opp_id}: {prop.text}"
