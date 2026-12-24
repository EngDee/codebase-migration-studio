"""S1-03 upload quarantine foundation — fail-closed, flag OFF by default."""
from __future__ import annotations

import io
import os

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import reload_settings
from app.main import create_app
from app.services.upload_scan import (
    SCAN_AVAILABLE,
    SCAN_PENDING,
    SCAN_QUARANTINED,
    initial_scan_status,
    upload_scan_enabled,
)


@pytest.fixture
def _env_scan_off(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    monkeypatch.setenv("GRANTPILOT_UPLOAD_SCAN_ENABLED", "false")
    monkeypatch.setenv("GRANTPILOT_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "test-jwt-secret-not-for-production-use-xx")
    monkeypatch.setenv(
        "GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "test-settings-encryption-key-32b!!"
    )
    reload_settings()
    yield
    reload_settings()


@pytest.fixture
def _env_scan_on(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_ENV", "test")
    monkeypatch.setenv("GRANTPILOT_UPLOAD_SCAN_ENABLED", "true")
    monkeypatch.setenv("GRANTPILOT_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "test-jwt-secret-not-for-production-use-xx")
    monkeypatch.setenv(
        "GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "test-settings-encryption-key-32b!!"
    )
    reload_settings()
    yield
    reload_settings()


def test_flag_off_by_default(_env_scan_off):
    assert upload_scan_enabled() is False
    assert initial_scan_status() == SCAN_AVAILABLE


def test_flag_on_starts_pending(_env_scan_on):
    assert upload_scan_enabled() is True
    assert initial_scan_status() == SCAN_PENDING


async def _register(client: AsyncClient, email: str) -> dict:
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "password12345",
            "organisation_name": "Quarantine Org",
        },
    )
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.asyncio
async def test_upload_available_when_flag_off(_env_scan_off):
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        session = await _register(client, "scan-off@example.com")
        csrf = session["csrf_token"]
        files = {"file": ("note.txt", io.BytesIO(b"hello evidence"), "text/plain")}
        data = {"category": "other"}
        res = await client.post(
            "/api/v1/documents",
            files=files,
            data=data,
            headers={"X-CSRF-Token": csrf},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["scan_status"] == SCAN_AVAILABLE


@pytest.mark.asyncio
async def test_upload_pending_when_flag_on(_env_scan_on):
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        session = await _register(client, "scan-on@example.com")
        csrf = session["csrf_token"]
        files = {"file": ("note.txt", io.BytesIO(b"pending scan bytes"), "text/plain")}
        res = await client.post(
            "/api/v1/documents",
            files=files,
            data={"category": "other"},
            headers={"X-CSRF-Token": csrf},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["scan_status"] == SCAN_PENDING
        doc_id = body["id"]

        # Fail-closed: extract blocked while pending
        extract = await client.post(
            f"/api/v1/documents/{doc_id}/extract",
            headers={"X-CSRF-Token": csrf},
        )
        assert extract.status_code == 409, extract.text

        # Test-only apply clean result
        apply = await client.post(
            f"/api/v1/documents/{doc_id}/test-apply-scan",
            json={"clean": True, "result": "test_clean"},
            headers={"X-CSRF-Token": csrf},
        )
        assert apply.status_code == 200, apply.text
        assert apply.json()["scan_status"] == SCAN_AVAILABLE

        extract2 = await client.post(
            f"/api/v1/documents/{doc_id}/extract",
            headers={"X-CSRF-Token": csrf},
        )
        assert extract2.status_code == 200, extract2.text


@pytest.mark.asyncio
async def test_quarantined_blocks_download(_env_scan_on):
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        session = await _register(client, "scan-q@example.com")
        csrf = session["csrf_token"]
        files = {"file": ("bad.txt", io.BytesIO(b"x"), "text/plain")}
        res = await client.post(
            "/api/v1/documents",
            files=files,
            data={"category": "other"},
            headers={"X-CSRF-Token": csrf},
        )
        doc_id = res.json()["id"]
        apply = await client.post(
            f"/api/v1/documents/{doc_id}/test-apply-scan",
            json={"clean": False, "result": "eicar"},
            headers={"X-CSRF-Token": csrf},
        )
        assert apply.status_code == 200
        assert apply.json()["scan_status"] == SCAN_QUARANTINED

        dl = await client.get(f"/api/v1/documents/{doc_id}/download")
        assert dl.status_code == 403, dl.text
