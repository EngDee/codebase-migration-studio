"""Admin CMS: masked secrets, upsert, founder gate."""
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
async def test_settings_mask_and_update():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "admincms@example.com",
                "password": "password123",
                "organisation_name": "CMS Org",
            },
        )
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        listed = await client.get("/api/v1/admin/settings", headers=headers)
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

        # Empty secret does not wipe
        put2 = await client.put(
            "/api/v1/admin/settings",
            headers=headers,
            json={"settings": [{"key": "stripe.secret_key", "value": ""}]},
        )
        assert put2.status_code == 200
        items2 = {s["key"]: s for s in put2.json()["settings"]}
        assert items2["stripe.secret_key"]["configured"] is True

        allow = await client.put(
            "/api/v1/admin/discovery/allowlist",
            headers=headers,
            json={
                "sources": [
                    {
                        "id": "test",
                        "host": "example.org",
                        "path_prefix": "/sample/",
                        "enabled": True,
                    }
                ]
            },
        )
        assert allow.status_code == 200
        got = await client.get("/api/v1/admin/discovery/allowlist", headers=headers)
        assert got.status_code == 200
        assert len(got.json()["sources"]) == 1
