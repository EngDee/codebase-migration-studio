"""Auth session expiry and upload validation boundaries."""
from datetime import datetime, timedelta, timezone
import io

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from jose import jwt

from app.config import get_settings
from app.db import Base, engine, init_db
from app.main import app


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_expired_jwt_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "expire@example.com",
                "password": "password123",
                "organisation_name": "Expire Org",
            },
        )
        assert reg.status_code == 200, reg.text
        user_id = reg.json()["user_id"]
        org_id = reg.json()["organisation_id"]

        settings = get_settings()
        expired = jwt.encode(
            {
                "sub": user_id,
                "org": org_id,
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            settings.GRANTPILOT_JWT_SECRET,
            algorithm=settings.JWT_ALGORITHM,
        )
        res = await client.get(
            "/api/v1/profile",
            headers={"Authorization": f"Bearer {expired}"},
        )
        assert res.status_code == 401


@pytest.mark.asyncio
async def test_tampered_jwt_rejected():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "tamper@example.com",
                "password": "password123",
                "organisation_name": "Tamper Org",
            },
        )
        assert reg.status_code == 200
        token = reg.json()["access_token"]
        # Corrupt signature
        parts = token.split(".")
        bad = parts[0] + "." + parts[1] + "." + ("x" * len(parts[2]))
        res = await client.get(
            "/api/v1/profile",
            headers={"Authorization": f"Bearer {bad}"},
        )
        assert res.status_code == 401


@pytest.mark.asyncio
async def test_upload_rejects_disallowed_mime():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "mime@example.com",
                "password": "password123",
                "organisation_name": "Mime Org",
            },
        )
        token = reg.json()["access_token"]
        files = {
            "file": ("evil.exe", io.BytesIO(b"MZ\x90"), "application/x-msdownload")
        }
        up = await client.post(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {token}"},
            files=files,
            data={"category": "other"},
        )
        assert up.status_code == 400
        assert "not allowed" in up.text.lower() or "content type" in up.text.lower()


@pytest.mark.asyncio
async def test_upload_rejects_empty_file():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "empty@example.com",
                "password": "password123",
                "organisation_name": "Empty Org",
            },
        )
        token = reg.json()["access_token"]
        files = {"file": ("empty.txt", io.BytesIO(b""), "text/plain")}
        up = await client.post(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {token}"},
            files=files,
            data={"category": "other"},
        )
        assert up.status_code == 400
