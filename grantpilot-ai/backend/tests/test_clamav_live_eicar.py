"""Live ClamAV EICAR detection (requires clamd; skipped when unavailable).

Set GRANTPILOT_CLAMAV_HOST (and optional PORT) to enable. CI clamav-eicar job
installs clamd and runs these tests without skip.
"""
from __future__ import annotations

import hashlib
import os
import socket

import pytest

from app.services.scanner.clamav import EICAR_TEST_SIGNATURE, ClamAVScanner
from app.services.scanner.protocol import ScanOutcome


def _clamd_reachable() -> bool:
    host = os.getenv("GRANTPILOT_CLAMAV_HOST", "").strip()
    if not host:
        return False
    port = int(os.getenv("GRANTPILOT_CLAMAV_PORT", "3310"))
    try:
        sock = socket.create_connection((host, port), timeout=2)
        sock.close()
        return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(
    not _clamd_reachable(),
    reason="Live clamd not reachable (set GRANTPILOT_CLAMAV_HOST)",
)


def test_live_eicar_detected_as_infected():
    h = hashlib.sha256(EICAR_TEST_SIGNATURE).hexdigest()
    scanner = ClamAVScanner(max_db_age_hours=24 * 30)
    verdict = scanner.scan_bytes(EICAR_TEST_SIGNATURE, content_hash=h)
    assert verdict.outcome == ScanOutcome.INFECTED, verdict
    assert verdict.is_clean is False
    assert verdict.fail_closed is True
    assert "FOUND" in (verdict.detail or "").upper() or "EICAR" in (verdict.detail or "").upper()


def test_live_clean_bytes_are_clean():
    data = b"grantpilot-clean-document-bytes-for-clamav-ci"
    h = hashlib.sha256(data).hexdigest()
    scanner = ClamAVScanner(max_db_age_hours=24 * 30)
    verdict = scanner.scan_bytes(data, content_hash=h)
    assert verdict.outcome == ScanOutcome.CLEAN, verdict
    assert verdict.is_clean is True
    assert verdict.content_hash == h
