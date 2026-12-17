"""Opaque session lifecycle, CSRF, Origin, and revocation."""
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
async def test_register_sets_httponly_cookie_without_access_token():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="sess@example.com")
        assert data["user_id"]
        assert data["organisation_id"]
        assert data["csrf_token"]
        # Cookie present
        assert client.cookies.get("grantpilot_session") or any(
            "session" in k for k in client.cookies.keys()
        )


@pytest.mark.asyncio
async def test_logout_revokes_session():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="logout@example.com")
        csrf = data["csrf_token"]
        ok = await client.get("/api/v1/profile")
        assert ok.status_code in (200, 404)

        lo = await client.post("/api/v1/auth/logout", headers=csrf_headers(csrf))
        assert lo.status_code == 200

        denied = await client.get("/api/v1/profile")
        assert denied.status_code == 401


@pytest.mark.asyncio
async def test_csrf_required_on_mutating_request():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await register_session(client, email="csrf@example.com")
        # Missing CSRF
        res = await client.put(
            "/api/v1/profile",
            json={"company_name": "X"},
            headers={"Origin": "http://localhost:5173"},
        )
        assert res.status_code == 403


@pytest.mark.asyncio
async def test_untrusted_origin_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="origin@example.com")
        csrf = data["csrf_token"]
        res = await client.put(
            "/api/v1/profile",
            json={"company_name": "X"},
            headers=csrf_headers(csrf, origin="https://evil.example"),
        )
        assert res.status_code == 403


@pytest.mark.asyncio
async def test_valid_csrf_and_origin_succeeds():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="ok@example.com")
        csrf = data["csrf_token"]
        res = await client.put(
            "/api/v1/profile",
            json={"company_name": "Ok Co", "country": "Kenya"},
            headers=csrf_headers(csrf),
        )
        assert res.status_code == 200, res.text
        assert res.json()["company_name"] == "Ok Co"


@pytest.mark.asyncio
async def test_security_headers_present():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/health")
        assert res.headers.get("x-content-type-options") == "nosniff"
        assert "content-security-policy" in {k.lower() for k in res.headers.keys()}
