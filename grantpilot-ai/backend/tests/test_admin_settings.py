"""Admin CMS: platform admin required; founders blocked; secrets masked."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import User
from tests.auth_helpers import csrf_headers, register_session


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_founder_cannot_access_platform_settings():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="founder@example.com")
        headers = csrf_headers(data["csrf_token"])
        listed = await client.get("/api/v1/admin/settings")
        assert listed.status_code == 403


@pytest.mark.asyncio
async def test_platform_admin_settings_mask_and_update():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = await register_session(client, email="admincms@example.com")
        async with SessionLocal() as db:
            result = await db.execute(select(User).where(User.email == "admincms@example.com"))
            user = result.scalar_one()
            user.is_platform_admin = True
            await db.commit()

        headers = csrf_headers(data["csrf_token"])

        listed = await client.get("/api/v1/admin/settings")
        assert listed.status_code == 200, listed.text
        assert listed.json()["catalog_size"] > 0

        put = await client.put(
            "/api/v1/admin/settings",
            headers=headers,
            json={
                "settings": [
                    {"key": "stripe.secret_key", "value": "sk_test_ABCDEFGH12345678"},
                    {"key": "flags.billing_enabled", "value": "true"},
                ]
            },
        )
        assert put.status_code == 200, put.text
        items = {s["key"]: s for s in put.json()["settings"]}
        assert items["stripe.secret_key"]["configured"] is True
        assert items["stripe.secret_key"]["value"] != "sk_test_ABCDEFGH12345678"
        assert "…" in (items["stripe.secret_key"]["value"] or "")
        assert items["flags.billing_enabled"]["value"] == "true"

        put2 = await client.put(
            "/api/v1/admin/settings",
            headers=headers,
            json={"settings": [{"key": "stripe.secret_key", "value": ""}]},
        )
        assert put2.status_code == 200
        items2 = {s["key"]: s for s in put2.json()["settings"]}
        assert items2["stripe.secret_key"]["configured"] is True
