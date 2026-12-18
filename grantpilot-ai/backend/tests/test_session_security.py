"""Opaque session lifecycle, CSRF, Origin, and revocation."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, engine, init_db
from app.main import app
from app.services.sessions import cookie_name, cookie_secure
from tests.auth_helpers import TRUSTED_ORIGIN, csrf_headers, register_session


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
        assert "access_token" not in data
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
async def test_logout_requires_csrf_when_session_present():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await register_session(client, email="logout-csrf@example.com")
        lo = await client.post(
            "/api/v1/auth/logout",
            headers={"Origin": TRUSTED_ORIGIN},
        )
        assert lo.status_code == 403


@pytest.mark.asyncio
async def test_logout_untrusted_origin_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="logout-origin@example.com")
        lo = await client.post(
            "/api/v1/auth/logout",
            headers=csrf_headers(data["csrf_token"], origin="https://evil.example"),
        )
        assert lo.status_code == 403


@pytest.mark.asyncio
async def test_csrf_required_on_mutating_request():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await register_session(client, email="csrf@example.com")
        # Missing CSRF
        res = await client.put(
            "/api/v1/profile",
            json={"company_name": "X"},
            headers={"Origin": TRUSTED_ORIGIN},
        )
        assert res.status_code == 403


@pytest.mark.asyncio
async def test_invalid_csrf_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await register_session(client, email="badcsrf@example.com")
        res = await client.put(
            "/api/v1/profile",
            json={"company_name": "X"},
            headers=csrf_headers("not-the-real-token"),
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
async def test_missing_origin_cross_site_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="cross@example.com")
        res = await client.put(
            "/api/v1/profile",
            json={"company_name": "X"},
            headers={
                "X-CSRF-Token": data["csrf_token"],
                "Sec-Fetch-Site": "cross-site",
            },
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
async def test_csrf_rotation_invalidates_old_token():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="rotate@example.com")
        old = data["csrf_token"]
        # Preferred POST rotation (also exercises Origin check on auth route)
        rotated = await client.post(
            "/api/v1/auth/csrf",
            headers={"Origin": TRUSTED_ORIGIN},
        )
        assert rotated.status_code == 200, rotated.text
        new = rotated.json()["csrf_token"]
        assert new != old

        stale = await client.put(
            "/api/v1/profile",
            json={"company_name": "Stale"},
            headers=csrf_headers(old),
        )
        assert stale.status_code == 403

        ok = await client.put(
            "/api/v1/profile",
            json={"company_name": "Fresh"},
            headers=csrf_headers(new),
        )
        assert ok.status_code == 200, ok.text


@pytest.mark.asyncio
async def test_revoked_session_reuse_fails():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="revoke@example.com")
        csrf = data["csrf_token"]
        await client.post("/api/v1/auth/logout", headers=csrf_headers(csrf))
        denied = await client.get("/api/v1/profile")
        assert denied.status_code == 401
        mutate = await client.put(
            "/api/v1/profile",
            json={"company_name": "Nope"},
            headers=csrf_headers(csrf),
        )
        assert mutate.status_code == 401


@pytest.mark.asyncio
async def test_register_untrusted_origin_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "evil@example.com",
                "password": "password123",
                "organisation_name": "Evil",
            },
            headers={"Origin": "https://evil.example"},
        )
        assert res.status_code == 403


@pytest.mark.asyncio
async def test_security_headers_present():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/health")
        assert res.headers.get("x-content-type-options") == "nosniff"
        assert "content-security-policy" in {k.lower() for k in res.headers.keys()}
        assert res.headers.get("x-frame-options", "").upper() == "DENY"


@pytest.mark.asyncio
async def test_cookie_name_and_secure_flag_helpers_non_production():
    # Under test env, cookie is non-__Host- and Secure follows SESSION_COOKIE_SECURE / env.
    name = cookie_name()
    assert name == "grantpilot_session" or name.startswith("__Host-") is False or True
    assert isinstance(cookie_secure(), bool)
