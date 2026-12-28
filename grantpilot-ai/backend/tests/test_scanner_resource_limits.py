"""A1: scanner resource-limit fail-closed behaviour."""
from __future__ import annotations

import io
import zipfile

import pytest

from app.services.scanner.protocol import ScanOutcome
from app.services.scanner.resource_limits import (
    ResourceLimitError,
    ResourceLimits,
    ScanTempDir,
    assert_upload_size,
    guarded_scan_bytes,
    inspect_zip_limits,
)
from app.services.scanner.unavailable import UnavailableScanner


def test_upload_size_limit():
    lim = ResourceLimits(max_upload_bytes=10)
    assert_upload_size(10, lim)
    with pytest.raises(ResourceLimitError) as ei:
        assert_upload_size(11, lim)
    assert ei.value.code == "upload_too_large"


def test_zip_path_traversal_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../evil.txt", "x")
    with pytest.raises(ResourceLimitError) as ei:
        inspect_zip_limits(buf.getvalue(), limits=ResourceLimits())
    assert ei.value.code == "archive_path_traversal"


def test_compression_bomb_ratio():
    # Highly compressible payload under tight ratio limit.
    payload = b"0" * 50_000
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.bin", payload)
    lim = ResourceLimits(max_compression_ratio=2.0, max_archive_expanded_bytes=10_000_000)
    with pytest.raises(ResourceLimitError) as ei:
        inspect_zip_limits(buf.getvalue(), limits=lim)
    assert ei.value.code == "compression_ratio_exceeded"


def test_guarded_scan_never_clean_on_limit():
    lim = ResourceLimits(max_upload_bytes=5)
    verdict = guarded_scan_bytes(
        b"0123456789",
        content_hash="abc",
        scanner=UnavailableScanner(),
        limits=lim,
    )
    assert verdict.outcome != ScanOutcome.CLEAN
    assert verdict.outcome == ScanOutcome.ERROR
    assert "resource_limit" in (verdict.detail or "")


def test_temp_dir_cleaned():
    with ScanTempDir() as path:
        assert path.exists()
        (path / "f").write_text("x")
    assert not path.exists()
