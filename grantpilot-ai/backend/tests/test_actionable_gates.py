"""Unverified and non-actionable records cannot enter applications."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import FundingOpportunity
from tests.auth_helpers import auth_headers_for


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    async with SessionLocal() as db:
        db.add(
            FundingOpportunity(
                id="opp-unverified",
                title="Unverified Open Call",
                funder="Test",
                opportunity_type="grant",
                record_type="open_call",
                verification_status="unverified",
                source_url="https://www.grants.gov/search-results-detail/1",
            )
        )
        db.add(
            FundingOpportunity(
                id="opp-portfolio",
                title="AfDB Portfolio Project",
                funder="African Development Bank",
                opportunity_type="other",
                record_type="project_portfolio",
                verification_status="verified",
                source_url="https://www.afdb.org/en/projects-and-operations/p-xx",
            )
        )
        db.add(
            FundingOpportunity(
                id="opp-verified-call",
                title="Verified Climate Open Call",
                funder="Test Agency",
                opportunity_type="grant",
                record_type="open_call",
                verification_status="verified",
                source_url="https://www.grants.gov/search-results-detail/2",
                countries="KE,US",
                sectors="Climate",
            )
        )
        await db.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_unverified_cannot_create_application():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await auth_headers_for(client, email="gate1@example.com", organisation_name="Gate Org")
        bad = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-unverified"},
        )
        assert bad.status_code == 400
        assert "not verified" in bad.text.lower()


@pytest.mark.asyncio
async def test_portfolio_cannot_create_application():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await auth_headers_for(client, email="gate2@example.com", organisation_name="Gate Org 2")
        bad = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-portfolio"},
        )
        assert bad.status_code == 400
        assert "not actionable" in bad.text.lower() or "portfolio" in bad.text.lower()


@pytest.mark.asyncio
async def test_verified_open_call_can_create_application():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await auth_headers_for(client, email="gate3@example.com", organisation_name="Gate Org 3")
        ok = await client.post(
            "/api/v1/applications",
            headers=headers,
            json={"opportunity_id": "opp-verified-call"},
        )
        assert ok.status_code in (200, 201), ok.text
