"""Prove one organisation cannot read another's startup profile."""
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
async def test_register_login_and_profile_roundtrip():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "founder-a@example.com",
                "password": "password123",
                "organisation_name": "Startup A",
                "full_name": "Founder A",
            },
        )
        assert reg.status_code == 200, reg.text
        token_a = reg.json()["access_token"]

        put = await client.put(
            "/api/v1/profile",
            headers={"Authorization": f"Bearer {token_a}"},
            json={
                "company_name": "Startup A Ltd",
                "country": "Kenya",
                "sector": "AgriTech",
                "stage": "Seed",
                "summary": "Private summary for A only",
            },
        )
        assert put.status_code == 200, put.text
        assert put.json()["company_name"] == "Startup A Ltd"

        got = await client.get(
            "/api/v1/profile",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert got.status_code == 200
        assert got.json()["summary"] == "Private summary for A only"


@pytest.mark.asyncio
async def test_cross_tenant_profile_isolation():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        a = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "a@example.com",
                "password": "password123",
                "organisation_name": "Org A",
            },
        )
        b = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "b@example.com",
                "password": "password123",
                "organisation_name": "Org B",
            },
        )
        assert a.status_code == 200 and b.status_code == 200
        token_a = a.json()["access_token"]
        token_b = b.json()["access_token"]
        assert a.json()["organisation_id"] != b.json()["organisation_id"]

        await client.put(
            "/api/v1/profile",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"company_name": "Secret Co A", "summary": "classified-a"},
        )
        await client.put(
            "/api/v1/profile",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"company_name": "Secret Co B", "summary": "classified-b"},
        )

        profile_a = await client.get(
            "/api/v1/profile",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        profile_b = await client.get(
            "/api/v1/profile",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert profile_a.json()["summary"] == "classified-a"
        assert profile_b.json()["summary"] == "classified-b"
        assert profile_a.json()["organisation_id"] != profile_b.json()["organisation_id"]
        # B must never see A's company name via their own profile endpoint
        assert profile_b.json()["company_name"] != "Secret Co A"


@pytest.mark.asyncio
async def test_unauthenticated_profile_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/profile")
        assert res.status_code == 401
