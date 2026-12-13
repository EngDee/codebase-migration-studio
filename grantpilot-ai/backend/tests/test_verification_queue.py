"""Verification queue — only platform admins; never auto-verify."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, engine, init_db
from app.main import app
from app.models import FundingOpportunity, User
from app.db import SessionLocal


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_verification_flow():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "verifier@example.com",
                "password": "password123",
                "organisation_name": "Verify Org",
            },
        )
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Promote to platform admin
        async with SessionLocal() as db:
            from sqlalchemy import select

            user = (await db.execute(select(User).where(User.email == "verifier@example.com"))).scalar_one()
            user.is_platform_admin = True
            db.add(
                FundingOpportunity(
                    title="Needs review",
                    source_url="https://www.grants.gov/example",
                    opportunity_type="grant",
                    verification_status="unverified",
                )
            )
            await db.commit()
            opp_id = (await db.execute(select(FundingOpportunity))).scalar_one().id

        queue = await client.get("/api/v1/admin/verification/queue", headers=headers)
        assert queue.status_code == 200, queue.text
        assert queue.json()["count"] >= 1

        decided = await client.post(
            f"/api/v1/admin/verification/queue/{opp_id}",
            headers=headers,
            json={"decision": "verified", "notes": "Checked official page"},
        )
        assert decided.status_code == 200, decided.text
        assert decided.json()["verification_status"] == "verified"
