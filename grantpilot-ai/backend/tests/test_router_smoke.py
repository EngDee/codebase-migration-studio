"""Smoke: refactored routers keep public paths."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, engine, init_db
from app.main import app
from tests.auth_helpers import register_session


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

        data = await register_session(
            client, email="router@example.com", organisation_name="Router Org"
        )
        assert data.get("csrf_token")
        assert "access_token" not in data

        me = await client.get("/api/v1/profile")
        assert me.status_code == 200

        opps = await client.get("/api/v1/opportunities")
        assert opps.status_code == 200
        assert isinstance(opps.json(), list)
