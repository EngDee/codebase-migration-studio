"""Auth session boundaries and upload validation."""
import io

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import Base, engine, init_db
from app.main import app
from tests.auth_helpers import TRUSTED_ORIGIN, csrf_headers, register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_invalid_login_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await register_session(client, email="user@example.com")
        bad = await client.post(
            "/api/v1/auth/login",
            json={"email": "user@example.com", "password": "wrong-password"},
            headers={"Origin": TRUSTED_ORIGIN},
        )
        assert bad.status_code == 401


@pytest.mark.asyncio
async def test_revoked_session_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="revoke@example.com")
        csrf = data["csrf_token"]
        await client.post("/api/v1/auth/logout", headers=csrf_headers(csrf))
        res = await client.get("/api/v1/profile")
        assert res.status_code == 401


@pytest.mark.asyncio
async def test_upload_rejects_disallowed_mime():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="mime@example.com")
        csrf = data["csrf_token"]
        files = {
            "file": ("evil.exe", io.BytesIO(b"MZ\x90"), "application/x-msdownload")
        }
        up = await client.post(
            "/api/v1/documents",
            headers=csrf_headers(csrf),
            files=files,
            data={"category": "other"},
        )
        assert up.status_code == 400
        assert "not allowed" in up.text.lower() or "content type" in up.text.lower()


@pytest.mark.asyncio
async def test_upload_rejects_empty_file():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="empty@example.com")
        csrf = data["csrf_token"]
        files = {"file": ("empty.txt", io.BytesIO(b""), "text/plain")}
        up = await client.post(
            "/api/v1/documents",
            headers=csrf_headers(csrf),
            files=files,
            data={"category": "other"},
        )
        assert up.status_code == 400
