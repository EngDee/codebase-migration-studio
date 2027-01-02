"""Scanner / archive resource safety (A1).

Limits are fail-closed: exhaustion, timeout, path traversal, symlink abuse,
and decompression bombs never produce a clean verdict.
"""
from __future__ import annotations

import io
import os
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator


def _env_int(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        return default


@dataclass(frozen=True)
class ResourceLimits:
    max_upload_bytes: int = 25 * 1024 * 1024
    max_archive_expanded_bytes: int = 100 * 1024 * 1024
    max_archive_entries: int = 5000
    max_archive_depth: int = 3
    max_compression_ratio: float = 100.0
    scan_timeout_seconds: int = 60
    max_temp_bytes: int = 200 * 1024 * 1024
    max_concurrent_scanners: int = 4

    @classmethod
    def from_env(cls) -> "ResourceLimits":
        return cls(
            max_upload_bytes=_env_int("GRANTPILOT_SCAN_MAX_UPLOAD_BYTES", 25 * 1024 * 1024),
            max_archive_expanded_bytes=_env_int(
                "GRANTPILOT_SCAN_MAX_ARCHIVE_EXPANDED_BYTES", 100 * 1024 * 1024
            ),
            max_archive_entries=_env_int("GRANTPILOT_SCAN_MAX_ARCHIVE_ENTRIES", 5000),
            max_archive_depth=_env_int("GRANTPILOT_SCAN_MAX_ARCHIVE_DEPTH", 3),
            max_compression_ratio=float(
                os.getenv("GRANTPILOT_SCAN_MAX_COMPRESSION_RATIO") or "100"
            ),
            scan_timeout_seconds=_env_int("GRANTPILOT_SCAN_TIMEOUT_SECONDS", 60),
            max_temp_bytes=_env_int("GRANTPILOT_SCAN_MAX_TEMP_BYTES", 200 * 1024 * 1024),
            max_concurrent_scanners=_env_int("GRANTPILOT_SCAN_MAX_CONCURRENT", 4),
        )


class ResourceLimitError(Exception):
    """Raised when a limit is exceeded; must map to non-clean scan outcome."""

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        super().__init__(detail or code)


def assert_upload_size(size: int, limits: ResourceLimits | None = None) -> None:
    lim = limits or ResourceLimits.from_env()
    if size < 0 or size > lim.max_upload_bytes:
        raise ResourceLimitError(
            "upload_too_large",
            f"size={size} max={lim.max_upload_bytes}",
        )


def _safe_zip_member_name(name: str) -> str:
    # Reject absolute paths, drive letters, and path traversal.
    cleaned = name.replace("\\", "/")
    if cleaned.startswith("/") or cleaned.startswith("../") or "/../" in cleaned:
        raise ResourceLimitError("archive_path_traversal", name)
    if ".." in Path(cleaned).parts:
        raise ResourceLimitError("archive_path_traversal", name)
    if cleaned.startswith("~") or ":" in cleaned.split("/")[0]:
        raise ResourceLimitError("archive_path_traversal", name)
    return cleaned


def inspect_zip_limits(
    data: bytes,
    *,
    limits: ResourceLimits | None = None,
    depth: int = 0,
) -> None:
    """Validate zip metadata without fully extracting nested payloads to disk."""
    lim = limits or ResourceLimits.from_env()
    if depth > lim.max_archive_depth:
        raise ResourceLimitError("archive_nesting_exceeded", f"depth={depth}")

    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ResourceLimitError("malformed_archive", str(exc)) from exc

    entries = 0
    expanded = 0
    with zf:
        for info in zf.infolist():
            entries += 1
            if entries > lim.max_archive_entries:
                raise ResourceLimitError("archive_entries_exceeded", str(entries))
            _safe_zip_member_name(info.filename)
            # Symlink / special flags (Unix external_attr high bits)
            is_symlink = (info.external_attr >> 16) & 0o170000 == 0o120000
            if is_symlink:
                raise ResourceLimitError("archive_symlink_rejected", info.filename)
            if info.file_size < 0:
                raise ResourceLimitError("malformed_archive", "negative size")
            expanded += int(info.file_size)
            if expanded > lim.max_archive_expanded_bytes:
                raise ResourceLimitError(
                    "archive_expanded_exceeded", f"expanded={expanded}"
                )
            if info.compress_size > 0 and info.file_size > 0:
                ratio = info.file_size / max(info.compress_size, 1)
                if ratio > lim.max_compression_ratio:
                    raise ResourceLimitError(
                        "compression_ratio_exceeded",
                        f"ratio={ratio:.1f} file={info.filename}",
                    )
            # Nested zip probe (one level of bytes read, size-capped)
            if info.filename.lower().endswith(".zip") and not info.is_dir():
                if info.file_size > lim.max_upload_bytes:
                    raise ResourceLimitError("nested_archive_too_large", info.filename)
                nested = zf.read(info)
                inspect_zip_limits(nested, limits=lim, depth=depth + 1)


class ScanTempDir:
    """Temporary workspace that is always removed, including after errors."""

    def __init__(self, limits: ResourceLimits | None = None):
        self.limits = limits or ResourceLimits.from_env()
        self._path: Path | None = None

    def __enter__(self) -> Path:
        self._path = Path(tempfile.mkdtemp(prefix="gp-scan-"))
        return self._path

    def __exit__(self, *exc: object) -> None:
        if self._path and self._path.exists():
            shutil.rmtree(self._path, ignore_errors=True)
        self._path = None


def guarded_scan_bytes(
    data: bytes,
    *,
    content_hash: str,
    scanner,
    limits: ResourceLimits | None = None,
):
    """Apply upload/archive limits then invoke scanner; never return clean on limit errors."""
    from app.services.scanner.protocol import ScanOutcome, ScanVerdict

    lim = limits or ResourceLimits.from_env()
    try:
        assert_upload_size(len(data), lim)
        # Zip magic
        if len(data) >= 4 and data[:2] == b"PK":
            inspect_zip_limits(data, limits=lim)
    except ResourceLimitError as exc:
        return ScanVerdict(
            outcome=ScanOutcome.ERROR,
            content_hash=content_hash,
            scanner_id=getattr(scanner, "identity", lambda: "limits")(),
            detail=f"resource_limit:{exc.code}:{exc}",
        )

    # Wall-clock timeout is enforced inside ClamAV client; here we pass through.
    return scanner.scan_bytes(data, content_hash=content_hash)
