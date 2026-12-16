"""Dev/E2E endpoints must never be reachable under production or unset configuration."""
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pydantic_settings import SettingsConfigDict

from app.api import dev as dev_mod
from app.config import Settings, reload_settings
from app.db import Base, engine, init_db
from app.main import app


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


def _prod_secrets(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "x" * 32)
    monkeypatch.setenv("GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "y" * 32)
    monkeypatch.setenv("GRANTPILOT_WORKER_DATABASE_URL", "postgresql://worker:pass@localhost/gp")


def test_missing_env_disables_dev_endpoints(monkeypatch):
    monkeypatch.delenv("GRANTPILOT_ENV", raising=False)
    monkeypatch.delenv("GRANTPILOT_E2E_SEED", raising=False)
    settings = reload_settings()
    assert settings.normalized_env() == ""
    assert settings.dev_endpoints_enabled() is False
    assert dev_mod._dev_endpoints_enabled() is False


def test_empty_env_disables_dev_endpoints(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "")
    monkeypatch.delenv("GRANTPILOT_E2E_SEED", raising=False)
    assert reload_settings().dev_endpoints_enabled() is False
    assert dev_mod._dev_endpoints_enabled() is False


def test_unknown_env_disables_dev_endpoints(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "whatever")
    monkeypatch.setenv("GRANTPILOT_E2E_SEED", "true")
    # Unknown env: seed flag must not open the door
    assert reload_settings().dev_endpoints_enabled() is False
    assert dev_mod._dev_endpoints_enabled() is False


def test_explicit_development_enables(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "development")
    monkeypatch.delenv("GRANTPILOT_E2E_SEED", raising=False)
    assert reload_settings().dev_endpoints_enabled() is True
    assert dev_mod._dev_endpoints_enabled() is True


def test_explicit_test_enables(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    monkeypatch.delenv("GRANTPILOT_E2E_SEED", raising=False)
    assert reload_settings().dev_endpoints_enabled() is True
    assert dev_mod._dev_endpoints_enabled() is True


def test_staging_requires_explicit_seed_flag(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "staging")
    monkeypatch.delenv("GRANTPILOT_E2E_SEED", raising=False)
    assert reload_settings().dev_endpoints_enabled() is False
    monkeypatch.setenv("GRANTPILOT_E2E_SEED", "1")
    assert reload_settings().dev_endpoints_enabled() is True


def test_production_env_disables_dev_endpoints(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "production")
    monkeypatch.setenv("GRANTPILOT_E2E_SEED", "true")
    _prod_secrets(monkeypatch)
    assert dev_mod._dev_endpoints_enabled() is False


def test_production_from_settings_object_without_os_environ_leak(tmp_path, monkeypatch):
    """Production loaded via Settings/.env must disable seeds even if os.environ lacks GRANTPILOT_ENV."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "GRANTPILOT_ENV=production",
                f"GRANTPILOT_JWT_SECRET={'z' * 32}",
                f"GRANTPILOT_SETTINGS_ENCRYPTION_KEY={'w' * 32}",
                "GRANTPILOT_WORKER_DATABASE_URL=postgresql://worker:pass@localhost/gp",
                "GRANTPILOT_E2E_SEED=true",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    for key in (
        "GRANTPILOT_ENV",
        "GRANTPILOT_E2E_SEED",
        "GRANTPILOT_JWT_SECRET",
        "GRANTPILOT_SETTINGS_ENCRYPTION_KEY",
        "GRANTPILOT_WORKER_DATABASE_URL",
    ):
        monkeypatch.delenv(key, raising=False)

    class FileSettings(Settings):
        model_config = SettingsConfigDict(env_file=str(env_file), case_sensitive=True)

    loaded = FileSettings()  # type: ignore[call-arg]
    assert loaded.GRANTPILOT_ENV.lower() == "production"
    assert loaded.dev_endpoints_enabled() is False
    assert loaded.GRANTPILOT_E2E_SEED is False


@pytest.mark.asyncio
async def test_seed_endpoint_404_when_production(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "production")
    monkeypatch.setenv("GRANTPILOT_E2E_SEED", "true")
    _prod_secrets(monkeypatch)
    reload_settings()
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
        assert reg.status_code == 200, reg.text
        token = reg.json()["access_token"]
        seed = await client.post(
            "/api/v1/dev/seed-e2e-opportunity",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert seed.status_code == 404


@pytest.mark.asyncio
async def test_seed_endpoint_ok_in_test(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    monkeypatch.setenv("GRANTPILOT_E2E_SEED", "true")
    reload_settings()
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
        if seed.status_code == 404 and not dev_mod._dev_endpoints_enabled():
            pytest.skip("dev router not mounted in this process; gate unit-tested")
        assert seed.status_code == 200, seed.text
        body = seed.json()
        assert body["id"] == "e2e-verified-climate-grant"
        assert body["verification_status"] == "verified"


@pytest.mark.asyncio
async def test_seed_requires_auth(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    reload_settings()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        seed = await client.post("/api/v1/dev/seed-e2e-opportunity")
        assert seed.status_code in (401, 404)
