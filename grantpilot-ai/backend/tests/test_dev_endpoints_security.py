"""Dev/E2E endpoints must never be reachable under production configuration."""
import os

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, engine, init_db
from app.main import app
from app.api import dev as dev_mod


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


def test_production_env_disables_dev_endpoints(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "production")
    monkeypatch.setenv("GRANTPILOT_E2E_SEED", "true")
    assert dev_mod._dev_endpoints_enabled() is False


def test_test_env_allows_dev_endpoints(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    monkeypatch.delenv("GRANTPILOT_E2E_SEED", raising=False)
    assert dev_mod._dev_endpoints_enabled() is True


def test_staging_requires_explicit_seed_flag(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "staging")
    monkeypatch.delenv("GRANTPILOT_E2E_SEED", raising=False)
    assert dev_mod._dev_endpoints_enabled() is False
    monkeypatch.setenv("GRANTPILOT_E2E_SEED", "1")
    assert dev_mod._dev_endpoints_enabled() is True


@pytest.mark.asyncio
async def test_seed_endpoint_404_when_production(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "production")
    monkeypatch.setenv("GRANTPILOT_E2E_SEED", "true")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "prod-seed@example.com",
                "password": "password123",
                "organisation_name": "Prod Org",
            },
        )
        # Registration may still work in process; seed must not
        assert reg.status_code == 200, reg.text
        token = reg.json()["access_token"]
        seed = await client.post(
            "/api/v1/dev/seed-e2e-opportunity",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert seed.status_code == 404
        assert "Not found" in seed.text


@pytest.mark.asyncio
async def test_seed_endpoint_ok_in_test(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    monkeypatch.setenv("GRANTPILOT_E2E_SEED", "true")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "test-seed@example.com",
                "password": "password123",
                "organisation_name": "Test Org",
            },
        )
        assert reg.status_code == 200, reg.text
        token = reg.json()["access_token"]
        seed = await client.post(
            "/api/v1/dev/seed-e2e-opportunity",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert seed.status_code == 200, seed.text
        body = seed.json()
        assert body["id"] == "e2e-verified-climate-grant"
        assert body["verification_status"] == "verified"


@pytest.mark.asyncio
async def test_seed_requires_auth(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        seed = await client.post("/api/v1/dev/seed-e2e-opportunity")
        assert seed.status_code == 401
