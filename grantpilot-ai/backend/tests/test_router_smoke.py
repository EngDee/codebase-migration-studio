"""Smoke: refactored routers keep public paths."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, engine, init_db
from app.main import app


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_health_and_auth_paths():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        h = await client.get("/health")
        assert h.status_code == 200
        assert h.json()["service"] == "grantpilot-ai"

        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "router@example.com",
                "password": "password123",
                "organisation_name": "Router Org",
            },
        )
        assert reg.status_code == 200, reg.text
        token = reg.json()["access_token"]

        me = await client.get(
            "/api/v1/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me.status_code == 200

        opps = await client.get(
            "/api/v1/opportunities",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert opps.status_code == 200
        assert isinstance(opps.json(), list)
