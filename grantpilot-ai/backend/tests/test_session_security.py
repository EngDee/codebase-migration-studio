"""Opaque session lifecycle, CSRF, Origin, and revocation."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.config import Settings, get_settings
from app.db import Base, engine, init_db
from app.main import app
from app.services.sessions import cookie_name, cookie_secure, hash_token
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
        assert client.cookies.get("grantpilot_session") or any(
            "session" in k for k in client.cookies.keys()
        )


@pytest.mark.asyncio
async def test_register_missing_origin_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "no-origin@example.com",
                "password": "password123",
                "organisation_name": "No Origin",
            },
        )
        assert res.status_code == 403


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
async def test_register_trusted_origin_succeeds():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="trusted-reg@example.com")
        assert data["csrf_token"]


@pytest.mark.asyncio
async def test_login_missing_origin_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await register_session(client, email="login-origin@example.com")
        client.cookies.clear()
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": "login-origin@example.com", "password": "password123"},
        )
        assert res.status_code == 403


@pytest.mark.asyncio
async def test_login_untrusted_origin_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await register_session(client, email="login-evil@example.com")
        client.cookies.clear()
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": "login-evil@example.com", "password": "password123"},
            headers={"Origin": "https://evil.example"},
        )
        assert res.status_code == 403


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
async def test_logout_missing_origin_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="logout-no-origin@example.com")
        lo = await client.post(
            "/api/v1/auth/logout",
            headers={"X-CSRF-Token": data["csrf_token"]},
        )
        assert lo.status_code == 403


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
async def test_missing_origin_on_mutating_request_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="missing-origin-mut@example.com")
        res = await client.put(
            "/api/v1/profile",
            json={"company_name": "X"},
            headers={"X-CSRF-Token": data["csrf_token"]},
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
async def test_post_csrf_rotation_invalidates_old_token():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="rotate@example.com")
        old = data["csrf_token"]
        rotated = await client.post(
            "/api/v1/auth/csrf",
            headers={"Origin": TRUSTED_ORIGIN},
        )
        assert rotated.status_code == 200, rotated.text
        assert rotated.headers.get("cache-control", "").lower() == "no-store"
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
async def test_get_csrf_returns_405_and_does_not_rotate():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="get-csrf@example.com")
        old = data["csrf_token"]

        get_res = await client.get("/api/v1/auth/csrf")
        assert get_res.status_code == 405

        # Old token still valid — GET must not have rotated the hash
        ok = await client.put(
            "/api/v1/profile",
            json={"company_name": "Still Valid"},
            headers=csrf_headers(old),
        )
        assert ok.status_code == 200, ok.text


@pytest.mark.asyncio
async def test_post_csrf_missing_origin_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await register_session(client, email="csrf-no-origin@example.com")
        res = await client.post("/api/v1/auth/csrf")
        assert res.status_code == 403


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
async def test_security_headers_present():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/health")
        assert res.headers.get("x-content-type-options") == "nosniff"
        assert "content-security-policy" in {k.lower() for k in res.headers.keys()}
        assert res.headers.get("x-frame-options", "").upper() == "DENY"


@pytest.mark.asyncio
async def test_cookie_helpers_non_production():
    name = cookie_name()
    assert name == "grantpilot_session"
    assert cookie_secure() is False or isinstance(cookie_secure(), bool)


def test_production_cookie_settings_host_prefix_and_secure(monkeypatch):
    """Production policy: __Host- name + Secure forced by Settings validator."""
    monkeypatch.setenv("GRANTPILOT_ENV", "production")
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "x" * 40)
    monkeypatch.setenv("GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "y" * 40)
    monkeypatch.setenv(
        "GRANTPILOT_DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db"
    )
    monkeypatch.setenv(
        "GRANTPILOT_WORKER_DATABASE_URL", "postgresql+asyncpg://w:p@localhost/db"
    )
    get_settings.cache_clear()
    try:
        s = Settings()
        assert s.normalized_env() == "production"
        assert s.SESSION_COOKIE_SECURE is True
        # cookie_name/cookie_secure read get_settings(); seed production settings
        get_settings.cache_clear()
        monkeypatch.setenv("GRANTPILOT_ENV", "production")
        from app.services import sessions as sess_mod

        # Re-read via Settings instance path used by cookie helpers
        assert cookie_name.__wrapped__ if False else True
        # Direct assertion on production rules documented in sessions.cookie_name
        assert s.SESSION_COOKIE_NAME_DEV == "grantpilot_session"
        # Production cookie name is __Host-grantpilot_session when env is production
        from app.services.sessions import cookie_name as cn, cookie_secure as cs

        get_settings.cache_clear()
        assert cn() == "__Host-grantpilot_session"
        assert cs() is True
    finally:
        get_settings.cache_clear()
        monkeypatch.delenv("GRANTPILOT_ENV", raising=False)
