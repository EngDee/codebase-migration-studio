"""Live ClamAV EICAR + clean detection (requires clamd; skipped when unavailable).

Enable with GRANTPILOT_CLAMAV_SOCKET and/or GRANTPILOT_CLAMAV_HOST.
CI clamav-eicar job starts clamd and runs these without skip.
Does not log document contents.
"""
from __future__ import annotations

import hashlib
import os
import socket
from pathlib import Path

import pytest

from app.services.scanner.clamav import (
    EICAR_TEST_SIGNATURE,
    ClamAVScanner,
    parse_clamd_version,
    signature_is_fresh,
)
from app.services.scanner.protocol import ScanOutcome


def _clamd_reachable() -> bool:
    sock_path = (os.getenv("GRANTPILOT_CLAMAV_SOCKET") or "").strip()
    if sock_path and Path(sock_path).exists():
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(2)
            s.connect(sock_path)
            s.close()
            return True
        except OSError:
            pass
    host = (os.getenv("GRANTPILOT_CLAMAV_HOST") or "").strip()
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
    reason="Live clamd not reachable (set GRANTPILOT_CLAMAV_SOCKET or HOST)",
)


def test_live_version_parse_and_freshness(capsys):
    scanner = ClamAVScanner(max_db_age_hours=24 * 30)
    version_raw = scanner.read_version()
    assert version_raw, "clamd VERSION returned empty"
    engine, db, sig_at, date_raw = parse_clamd_version(version_raw)
    assert engine, f"engine not parsed from VERSION={version_raw!r}"
    assert db, f"signature db not parsed from VERSION={version_raw!r}"
    assert sig_at is not None, (
        f"signature date not parsed: raw_date={date_raw!r} VERSION={version_raw!r}"
    )
    assert signature_is_fresh(sig_at, max_age_hours=24 * 30), (
        f"signature not fresh: sig_at={sig_at.isoformat()} date_raw={date_raw!r}"
    )
    # Safe diagnostic output for CI evidence (no document bytes).
    print(
        f"clamd VERSION evidence: engine={engine} db={db} "
        f"sig_at={sig_at.isoformat()} date_raw={date_raw!r} raw={version_raw!r}"
    )


def test_live_eicar_detected_as_infected():
    h = hashlib.sha256(EICAR_TEST_SIGNATURE).hexdigest()
    scanner = ClamAVScanner(max_db_age_hours=24 * 30)
    verdict = scanner.scan_bytes(EICAR_TEST_SIGNATURE, content_hash=h)
    assert verdict.outcome == ScanOutcome.INFECTED, verdict
    assert verdict.is_clean is False
    assert verdict.fail_closed is True
    assert verdict.content_hash == h
    detail = (verdict.detail or "").upper()
    assert "FOUND" in detail or "EICAR" in detail, verdict.detail
    print(
        f"EICAR verdict=INFECTED engine={verdict.scanner_version} "
        f"db={verdict.signature_version} hash={h[:16]}…"
    )


def test_live_clean_bytes_are_clean():
    data = b"grantpilot-clean-document-bytes-for-clamav-ci"
    h = hashlib.sha256(data).hexdigest()
    scanner = ClamAVScanner(max_db_age_hours=24 * 30)
    verdict = scanner.scan_bytes(data, content_hash=h)
    assert verdict.outcome == ScanOutcome.CLEAN, (
        f"expected CLEAN, got {verdict.outcome}: detail={verdict.detail!r} "
        f"engine={verdict.scanner_version} db={verdict.signature_version}"
    )
    assert verdict.is_clean is True
    assert verdict.content_hash == h
    print(
        f"CLEAN verdict=CLEAN engine={verdict.scanner_version} "
        f"db={verdict.signature_version} hash={h[:16]}…"
    )
