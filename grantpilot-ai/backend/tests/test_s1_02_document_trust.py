"""S1-02 document trust + scanner unit coverage (no live clamd required)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.config import get_settings, reload_settings
from app.services.scanner.clamav import EICAR_TEST_SIGNATURE
from app.services.scanner.protocol import ScanOutcome, get_scanner
from app.services.scanner.unavailable import UnavailableScanner
from app.services.upload_scan import (
    SCAN_AVAILABLE,
    SCAN_PENDING,
    SCAN_QUARANTINED,
    is_document_trusted,
    require_document_available,
    require_documents_trusted,
)


def _base_env(monkeypatch, **extra):
    monkeypatch.setenv("GRANTPILOT_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setenv("GRANTPILOT_JWT_SECRET", "test-jwt-secret-not-for-production-use-xx")
    monkeypatch.setenv(
        "GRANTPILOT_SETTINGS_ENCRYPTION_KEY", "test-settings-encryption-key-32b!!"
    )
    for k, v in extra.items():
        monkeypatch.setenv(k, v)
    reload_settings()


@pytest.fixture(autouse=True)
def _restore_settings():
    yield
    # Cache clear only — do not reload while monkeypatch still holds env.
    get_settings.cache_clear()


def _doc(**kwargs):
    d = MagicMock()
    d.scan_status = kwargs.get("scan_status", SCAN_PENDING)
    d.scan_result = kwargs.get("scan_result", None)
    d.scan_content_hash = kwargs.get("scan_content_hash", None)
    d.content_hash = kwargs.get("content_hash", "a" * 64)
    # Spec must be explicit: MagicMock otherwise invents truthy attributes.
    d.trust_revoked_at = kwargs.get("trust_revoked_at", None)
    d.trust_revoke_reason = kwargs.get("trust_revoke_reason", None)
    return d


def test_eicar_constant_is_standard_signature():
    assert b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in EICAR_TEST_SIGNATURE
    assert len(EICAR_TEST_SIGNATURE) == 68


def test_unavailable_scanner_never_clean():
    sc = UnavailableScanner()
    v = sc.scan_bytes(b"hello", content_hash="a" * 64)
    assert v.outcome == ScanOutcome.UNAVAILABLE
    assert v.is_clean is False
    assert v.fail_closed is True


def test_get_scanner_unavailable_by_default(monkeypatch):
    monkeypatch.delenv("GRANTPILOT_CLAMAV_HOST", raising=False)
    monkeypatch.delenv("GRANTPILOT_CLAMAV_SOCKET", raising=False)
    monkeypatch.setenv("GRANTPILOT_SCANNER_BACKEND", "unavailable")
    sc = get_scanner()
    assert sc.identity() == "unavailable"


def test_pending_not_trusted_production(monkeypatch):
    _base_env(
        monkeypatch,
        GRANTPILOT_ENV="production",
        GRANTPILOT_UPLOAD_SCAN_ENABLED="false",
        GRANTPILOT_WORKER_DATABASE_URL="postgresql+asyncpg://grantpilot_worker:x@localhost/grantpilot",
        GRANTPILOT_JWT_SECRET="production-grade-jwt-secret-material-32chars",
        GRANTPILOT_SETTINGS_ENCRYPTION_KEY="production-grade-settings-key-32chars!!",
    )
    doc = _doc(scan_status=SCAN_PENDING)
    assert is_document_trusted(doc) is False
    with pytest.raises(HTTPException) as ei:
        require_document_available(doc, action="evidence_association")
    assert ei.value.status_code == 409


def test_quarantined_blocks_association(monkeypatch):
    _base_env(
        monkeypatch,
        GRANTPILOT_ENV="production",
        GRANTPILOT_WORKER_DATABASE_URL="postgresql+asyncpg://grantpilot_worker:x@localhost/grantpilot",
        GRANTPILOT_JWT_SECRET="production-grade-jwt-secret-material-32chars",
        GRANTPILOT_SETTINGS_ENCRYPTION_KEY="production-grade-settings-key-32chars!!",
    )
    doc = _doc(scan_status=SCAN_QUARANTINED, scan_result="eicar")
    with pytest.raises(HTTPException) as ei:
        require_documents_trusted([doc], action="application_freeze")
    assert ei.value.status_code == 403


def test_stale_hash_blocks_freeze(monkeypatch):
    _base_env(
        monkeypatch,
        GRANTPILOT_ENV="production",
        GRANTPILOT_WORKER_DATABASE_URL="postgresql+asyncpg://grantpilot_worker:x@localhost/grantpilot",
        GRANTPILOT_JWT_SECRET="production-grade-jwt-secret-material-32chars",
        GRANTPILOT_SETTINGS_ENCRYPTION_KEY="production-grade-settings-key-32chars!!",
    )
    doc = _doc(
        scan_status=SCAN_AVAILABLE,
        scan_result="clean",
        scan_content_hash="a" * 64,
        content_hash="b" * 64,
    )
    with pytest.raises(HTTPException) as ei:
        require_document_available(doc, action="application_freeze")
    assert ei.value.status_code == 409


def test_bound_clean_trusted_production(monkeypatch):
    _base_env(
        monkeypatch,
        GRANTPILOT_ENV="production",
        GRANTPILOT_WORKER_DATABASE_URL="postgresql+asyncpg://grantpilot_worker:x@localhost/grantpilot",
        GRANTPILOT_JWT_SECRET="production-grade-jwt-secret-material-32chars",
        GRANTPILOT_SETTINGS_ENCRYPTION_KEY="production-grade-settings-key-32chars!!",
    )
    h = "c" * 64
    doc = _doc(
        scan_status=SCAN_AVAILABLE,
        scan_result="clamav:clean",
        scan_content_hash=h,
        content_hash=h,
    )
    assert is_document_trusted(doc) is True
    require_document_available(doc, action="application_freeze")


def test_revoked_trust_blocks_even_if_available(monkeypatch):
    from datetime import datetime, timezone

    _base_env(
        monkeypatch,
        GRANTPILOT_ENV="production",
        GRANTPILOT_WORKER_DATABASE_URL="postgresql+asyncpg://grantpilot_worker:x@localhost/grantpilot",
        GRANTPILOT_JWT_SECRET="production-grade-jwt-secret-material-32chars",
        GRANTPILOT_SETTINGS_ENCRYPTION_KEY="production-grade-settings-key-32chars!!",
    )
    h = "d" * 64
    doc = _doc(
        scan_status=SCAN_AVAILABLE,
        scan_result="clean",
        scan_content_hash=h,
        content_hash=h,
        trust_revoked_at=datetime.now(timezone.utc),
        trust_revoke_reason="content_mutated",
    )
    assert is_document_trusted(doc) is False
    with pytest.raises(HTTPException) as ei:
        require_document_available(doc, action="extract")
    assert ei.value.status_code == 403
    assert "revoked" in ei.value.detail.lower()
