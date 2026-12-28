"""S1-03 upload quarantine — production fail-closed; scan bound to content_hash."""
from __future__ import annotations

import io
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.config import get_settings, reload_settings
from app.db import Base, engine, init_db
from app.main import app
from app.services.upload_scan import (
    SCAN_AVAILABLE,
    SCAN_PENDING,
    SCAN_QUARANTINED,
    apply_scan_result,
    initial_scan_status,
    require_document_available,
    upload_scan_enabled,
)
from tests.auth_helpers import csrf_headers, register_session


def _base_env(monkeypatch, **extra):
    monkeypatch.setenv("GRANTPILOT_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "test-jwt-secret-not-for-production-use-xx")
    monkeypatch.setenv(
        "GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "test-settings-encryption-key-32b!!"
    )
    monkeypatch.setenv(
        "GRANTPILOT_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    # Default: no live scanner. Quarantine tests assert pending/blocked behaviour;
    # a live ClamAV backend (clamav-eicar job) would eager-dispatch and mark clean.
    monkeypatch.setenv("GRANTPILOT_SCANNER_BACKEND", "unavailable")
    for k, v in extra.items():
        monkeypatch.setenv(k, v)
    reload_settings()


@pytest.fixture
def _env_scan_off(monkeypatch):
    _base_env(monkeypatch, GRANTPILOT_ENV="test", GRANTPILOT_UPLOAD_SCAN_ENABLED="false")
    yield
    get_settings.cache_clear()


@pytest.fixture
def _env_scan_on(monkeypatch):
    _base_env(monkeypatch, GRANTPILOT_ENV="test", GRANTPILOT_UPLOAD_SCAN_ENABLED="true")
    yield
    get_settings.cache_clear()


@pytest.fixture
def _env_production_scan_off(monkeypatch):
    """Production settings without a live scanner — must fail closed."""
    _base_env(
        monkeypatch,
        GRANTPILOT_ENV="production",
        GRANTPILOT_UPLOAD_SCAN_ENABLED="false",
        GRANTPILOT_WORKER_DATABASE_URL="postgresql+asyncpg://grantpilot_worker:x@localhost/grantpilot",
        GRANTPILOT_JWT_SECRET="production-grade-jwt-secret-material-32chars",
        GRANTPILOT_SETTINGS_ENCRYPTION_KEY="production-grade-settings-key-32chars!!",
    )
    yield
    get_settings.cache_clear()


@pytest.fixture
def _env_production_scan_on(monkeypatch):
    _base_env(
        monkeypatch,
        GRANTPILOT_ENV="production",
        GRANTPILOT_UPLOAD_SCAN_ENABLED="true",
        GRANTPILOT_WORKER_DATABASE_URL="postgresql+asyncpg://grantpilot_worker:x@localhost/grantpilot",
        GRANTPILOT_JWT_SECRET="production-grade-jwt-secret-material-32chars",
        GRANTPILOT_SETTINGS_ENCRYPTION_KEY="production-grade-settings-key-32chars!!",
    )
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    """Same schema lifecycle as other authenticated API tests.

    ASGITransport does not run FastAPI lifespan by default, so create_all via
    lifespan never runs here. Explicit init_db on the shared module engine is
    required before register_session / document routes touch users.
    """
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


def _doc(**kwargs):
    d = MagicMock()
    d.scan_status = kwargs.get("scan_status", SCAN_PENDING)
    d.scan_result = kwargs.get("scan_result", None)
    d.scan_content_hash = kwargs.get("scan_content_hash", None)
    d.content_hash = kwargs.get("content_hash", "abc" * 10 + "abcd")
    d.scanned_at = kwargs.get("scanned_at", None)
    # Explicit None — MagicMock auto-attributes are truthy and trip revocation.
    d.trust_revoked_at = kwargs.get("trust_revoked_at", None)
    d.trust_revoke_reason = kwargs.get("trust_revoke_reason", None)
    return d


def test_flag_off_by_default_non_production(_env_scan_off):
    assert upload_scan_enabled() is False
    assert initial_scan_status() == SCAN_AVAILABLE


def test_flag_on_starts_pending(_env_scan_on):
    assert upload_scan_enabled() is True
    assert initial_scan_status() == SCAN_PENDING


def test_production_initial_status_pending_even_when_flag_off(_env_production_scan_off):
    assert upload_scan_enabled() is False
    assert initial_scan_status() == SCAN_PENDING


def test_production_extract_blocked_when_scan_disabled_and_available_without_result(
    _env_production_scan_off,
):
    """available without a genuine bound result must not authorise production extract."""
    doc = _doc(scan_status=SCAN_AVAILABLE, scan_result=None, scan_content_hash=None)
    with pytest.raises(HTTPException) as ei:
        require_document_available(doc, action="extract")
    assert ei.value.status_code == 409
    assert "genuine" in ei.value.detail.lower() or "scanner" in ei.value.detail.lower()


def test_production_extract_blocked_while_pending(_env_production_scan_off):
    doc = _doc(scan_status=SCAN_PENDING)
    with pytest.raises(HTTPException) as ei:
        require_document_available(doc, action="extract")
    assert ei.value.status_code == 409


def test_production_extract_blocked_when_quarantined(_env_production_scan_off):
    doc = _doc(scan_status=SCAN_QUARANTINED, scan_result="eicar")
    with pytest.raises(HTTPException) as ei:
        require_document_available(doc, action="extract")
    assert ei.value.status_code == 403


def test_production_extract_allowed_only_with_bound_clean_result(_env_production_scan_on):
    h = "a" * 64
    doc = _doc(
        scan_status=SCAN_AVAILABLE,
        scan_result="clean",
        scan_content_hash=h,
        content_hash=h,
        scanned_at=datetime.now(timezone.utc),
    )
    require_document_available(doc, action="extract")  # must not raise


def test_scan_result_cannot_authorise_different_bytes(_env_production_scan_on):
    doc = _doc(
        scan_status=SCAN_AVAILABLE,
        scan_result="clean",
        scan_content_hash="a" * 64,
        content_hash="b" * 64,
    )
    with pytest.raises(HTTPException) as ei:
        require_document_available(doc, action="extract")
    assert ei.value.status_code == 409
    assert "content" in ei.value.detail.lower()


def test_apply_scan_result_binds_content_hash(_env_scan_on):
    h = "c" * 64
    doc = MagicMock()
    doc.content_hash = h
    doc.scan_status = SCAN_PENDING
    doc.scan_result = None
    doc.scan_content_hash = None
    doc.scanned_at = None
    doc.trust_revoked_at = None
    doc.trust_revoke_reason = None
    apply_scan_result(doc, clean=True, result="engine_ok")
    assert doc.scan_status == SCAN_AVAILABLE
    assert doc.scan_content_hash == h
    assert doc.scan_result == "engine_ok"
    assert doc.scanned_at is not None


@pytest.mark.asyncio
async def test_upload_available_when_flag_off_in_test(_env_scan_off):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        session = await register_session(
            client, email="scan-off@example.com", organisation_name="Quarantine Org"
        )
        headers = csrf_headers(session["csrf_token"])
        files = {"file": ("note.txt", io.BytesIO(b"hello evidence"), "text/plain")}
        res = await client.post(
            "/api/v1/documents",
            files=files,
            data={"category": "other"},
            headers=headers,
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["scan_status"] == SCAN_AVAILABLE


@pytest.mark.asyncio
async def test_upload_pending_extract_blocked_until_clean(_env_scan_on):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        session = await register_session(
            client, email="scan-on@example.com", organisation_name="Quarantine Org"
        )
        headers = csrf_headers(session["csrf_token"])
        files = {"file": ("note.txt", io.BytesIO(b"pending scan bytes"), "text/plain")}
        res = await client.post(
            "/api/v1/documents",
            files=files,
            data={"category": "other"},
            headers=headers,
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["scan_status"] == SCAN_PENDING
        doc_id = body["id"]

        extract = await client.post(
            f"/api/v1/documents/{doc_id}/extract",
            headers=headers,
        )
        assert extract.status_code == 409, extract.text

        apply = await client.post(
            f"/api/v1/documents/{doc_id}/test-apply-scan",
            json={"clean": True, "result": "test_clean"},
            headers=headers,
        )
        assert apply.status_code == 200, apply.text
        assert apply.json()["scan_status"] == SCAN_AVAILABLE

        extract2 = await client.post(
            f"/api/v1/documents/{doc_id}/extract",
            headers=headers,
        )
        assert extract2.status_code == 200, extract2.text


@pytest.mark.asyncio
async def test_quarantined_blocks_download(_env_scan_on):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        session = await register_session(
            client, email="scan-q@example.com", organisation_name="Quarantine Org"
        )
        headers = csrf_headers(session["csrf_token"])
        files = {"file": ("bad.txt", io.BytesIO(b"x"), "text/plain")}
        res = await client.post(
            "/api/v1/documents",
            files=files,
            data={"category": "other"},
            headers=headers,
        )
        doc_id = res.json()["id"]
        apply = await client.post(
            f"/api/v1/documents/{doc_id}/test-apply-scan",
            json={"clean": False, "result": "eicar"},
            headers=headers,
        )
        assert apply.status_code == 200
        assert apply.json()["scan_status"] == SCAN_QUARANTINED

        dl = await client.get(f"/api/v1/documents/{doc_id}/download")
        assert dl.status_code == 403, dl.text


@pytest.mark.asyncio
async def test_test_apply_scan_impossible_outside_test(monkeypatch):
    """test-apply-scan must 404 when env is not test (e.g. development)."""
    _base_env(
        monkeypatch,
        GRANTPILOT_ENV="development",
        GRANTPILOT_UPLOAD_SCAN_ENABLED="true",
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        session = await register_session(
            client, email="scan-dev@example.com", organisation_name="Quarantine Org"
        )
        headers = csrf_headers(session["csrf_token"])
        files = {"file": ("a.txt", io.BytesIO(b"z"), "text/plain")}
        up = await client.post(
            "/api/v1/documents",
            files=files,
            data={"category": "other"},
            headers=headers,
        )
        assert up.status_code == 200, up.text
        doc_id = up.json()["id"]
        apply = await client.post(
            f"/api/v1/documents/{doc_id}/test-apply-scan",
            json={"clean": True},
            headers=headers,
        )
        assert apply.status_code == 404, apply.text


@pytest.mark.asyncio
async def test_cross_org_document_access_denied(_env_scan_off):
    """Separate clients per org so session cookies do not leak across tenants."""
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client_a:
        a = await register_session(
            client_a, email="org-a@example.com", organisation_name="Org A"
        )
        headers_a = csrf_headers(a["csrf_token"])
        files = {"file": ("secret.txt", io.BytesIO(b"tenant-a"), "text/plain")}
        up = await client_a.post(
            "/api/v1/documents",
            files=files,
            data={"category": "other"},
            headers=headers_a,
        )
        assert up.status_code == 200, up.text
        doc_id = up.json()["id"]

    async with AsyncClient(transport=transport, base_url="http://test") as client_b:
        b = await register_session(
            client_b, email="org-b@example.com", organisation_name="Org B"
        )
        headers_b = csrf_headers(b["csrf_token"])
        extract = await client_b.post(
            f"/api/v1/documents/{doc_id}/extract",
            headers=headers_b,
        )
        assert extract.status_code == 404, extract.text
        dl = await client_b.get(f"/api/v1/documents/{doc_id}/download")
        assert dl.status_code == 404, dl.text
