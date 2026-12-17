"""Prove one organisation cannot read another's startup profile."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, engine, init_db
from app.main import app
from tests.auth_helpers import csrf_headers, register_session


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
        data = await register_session(
            client,
            email="founder-a@example.com",
            organisation_name="Startup A",
        )
        csrf = data["csrf_token"]
        headers = csrf_headers(csrf)

        put = await client.put(
            "/api/v1/profile",
            headers=headers,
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

        got = await client.get("/api/v1/profile")
        assert got.status_code == 200
        assert got.json()["summary"] == "Private summary for A only"


@pytest.mark.asyncio
async def test_cross_tenant_profile_isolation():
    transport = ASGITransport(app=app)
    # Separate clients so session cookies do not overwrite each other
    async with AsyncClient(transport=transport, base_url="http://test") as client_a:
        async with AsyncClient(transport=transport, base_url="http://test") as client_b:
            a = await register_session(client_a, email="a@example.com", organisation_name="Org A")
            b = await register_session(client_b, email="b@example.com", organisation_name="Org B")
            assert a["organisation_id"] != b["organisation_id"]

            await client_a.put(
                "/api/v1/profile",
                headers=csrf_headers(a["csrf_token"]),
                json={"company_name": "Secret Co A", "summary": "classified-a"},
            )
            await client_b.put(
                "/api/v1/profile",
                headers=csrf_headers(b["csrf_token"]),
                json={"company_name": "Secret Co B", "summary": "classified-b"},
            )

            profile_a = await client_a.get("/api/v1/profile")
            profile_b = await client_b.get("/api/v1/profile")
            assert profile_a.json()["summary"] == "classified-a"
            assert profile_b.json()["summary"] == "classified-b"
            assert profile_a.json()["organisation_id"] != profile_b.json()["organisation_id"]
            assert profile_b.json()["company_name"] != "Secret Co A"


@pytest.mark.asyncio
async def test_unauthenticated_profile_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/profile")
        assert res.status_code == 401
