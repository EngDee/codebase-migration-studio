"""ClamAV adapter via clamd INSTREAM protocol.

Uses stdlib sockets only. Only a complete documented clean response may be CLEAN.
"""
from __future__ import annotations

import os
import re
import socket
import struct
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from app.services.scanner.protocol import ScanOutcome, ScanVerdict

# EICAR standard test string (harmless; recognised by AV engines). 68 bytes.
EICAR_TEST_SIGNATURE = (
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
)

DEFAULT_TIMEOUT_SECONDS = 30
CHUNK = 2048
DEFAULT_MAX_DB_AGE_HOURS = 168

# zINSTREAM replies are a single line: "stream: OK" or "stream: <sig> FOUND".
_CLEAN_RE = re.compile(r"^stream: OK$")
_FOUND_RE = re.compile(r"^stream: .+ FOUND$")
_ERROR_RE = re.compile(r"^stream: .+ ERROR$")
# ClamAV VERSION: "ClamAV x.y.z/<db>/<rfc2822 date>"
_VERSION_RE = re.compile(
    r"^ClamAV\s+(?P<engine>\S+)/(?P<db>\d+)/(?P<date>.+)$"
)


def parse_clamd_instream_line(raw: str) -> ScanOutcome:
    """Classify one complete clamd response line. Unknown is never CLEAN.

    Extra lines, prefixes, 'NOT OK', empty, and truncated text are invalid.
    """
    if raw is None:
        return ScanOutcome.INVALID_RESPONSE
    text = raw.replace("\x00", "")
    if "\n" in text.strip("\n") and text.strip().count("\n") >= 1:
        # More than one logical line (trailing data).
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) != 1:
            return ScanOutcome.INVALID_RESPONSE
        text = lines[0]
    line = text.strip()
    if not line:
        return ScanOutcome.INVALID_RESPONSE
    if not line.startswith("stream:"):
        return ScanOutcome.INVALID_RESPONSE
    if _CLEAN_RE.match(line):
        return ScanOutcome.CLEAN
    if _FOUND_RE.match(line):
        return ScanOutcome.INFECTED
    if _ERROR_RE.match(line) or "ERROR" in line:
        return ScanOutcome.ERROR
    return ScanOutcome.INVALID_RESPONSE


def parse_clamd_version(raw: str | None) -> tuple[str | None, str | None, datetime | None]:
    """Return (engine_version, signature_db_version, signature_datetime)."""
    if not raw:
        return None, None, None
    line = raw.strip().splitlines()[0].strip()
    m = _VERSION_RE.match(line)
    if not m:
        return (line[:128] or None), None, None
    sig_at = None
    try:
        sig_at = parsedate_to_datetime(m.group("date").strip())
        if sig_at.tzinfo is None:
            sig_at = sig_at.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, IndexError):
        sig_at = None
    return m.group("engine"), m.group("db"), sig_at


def signature_is_fresh(
    sig_at: datetime | None,
    *,
    now: datetime | None = None,
    max_age_hours: float | None = None,
) -> bool:
    """False when the database timestamp is missing or older than the policy window.

    VERSION succeeding is not freshness.
    """
    if sig_at is None:
        return False
    hours = max_age_hours
    if hours is None:
        hours = float(os.getenv("GRANTPILOT_CLAMAV_MAX_DB_AGE_HOURS", str(DEFAULT_MAX_DB_AGE_HOURS)))
    now = now or datetime.now(timezone.utc)
    if sig_at.tzinfo is None:
        sig_at = sig_at.replace(tzinfo=timezone.utc)
    age = now - sig_at
    return age.total_seconds() <= hours * 3600 and age.total_seconds() >= -3600


class ClamAVScanner:
    def __init__(
        self,
        *,
        host: str | None = None,
        port: int | None = None,
        unix_socket: str | None = None,
        timeout: float | None = None,
        max_db_age_hours: float | None = None,
    ):
        self.host = host if host is not None else os.getenv("GRANTPILOT_CLAMAV_HOST", "127.0.0.1")
        self.port = port if port is not None else int(os.getenv("GRANTPILOT_CLAMAV_PORT", "3310"))
        self.unix_socket = (
            unix_socket
            if unix_socket is not None
            else (os.getenv("GRANTPILOT_CLAMAV_SOCKET") or "").strip() or None
        )
        self.timeout = (
            timeout
            if timeout is not None
            else float(os.getenv("GRANTPILOT_CLAMAV_TIMEOUT", str(DEFAULT_TIMEOUT_SECONDS)))
        )
        self.max_db_age_hours = max_db_age_hours
        self._version_raw: str | None = None

    def identity(self) -> str:
        return "clamav"

    def _connect(self) -> socket.socket:
        if self.unix_socket:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(self.timeout)
            sock.connect(self.unix_socket)
            return sock
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect((self.host, self.port))
        return sock

    def _recv_line(self, sock: socket.socket) -> str:
        buf = b""
        while b"\n" not in buf and len(buf) < 8192:
            chunk = sock.recv(256)
            if not chunk:
                break
            buf += chunk
        # Keep any trailing bytes so the parser can reject extra data.
        return buf.decode("utf-8", errors="replace")

    def read_version(self) -> str | None:
        try:
            sock = self._connect()
            try:
                sock.sendall(b"zVERSION\0")
                line = self._recv_line(sock).strip()
                self._version_raw = line[:256] if line else None
                return self._version_raw
            finally:
                sock.close()
        except OSError:
            return None

    def scan_bytes(self, data: bytes, *, content_hash: str) -> ScanVerdict:
        version_raw = self._version_raw or self.read_version()
        engine, db, sig_at = parse_clamd_version(version_raw)
        fresh = signature_is_fresh(sig_at, max_age_hours=self.max_db_age_hours)
        base = dict(
            content_hash=content_hash,
            scanner_id="clamav",
            scanner_version=engine or version_raw,
            signature_version=db,
        )
        try:
            sock = self._connect()
        except OSError as exc:
            return ScanVerdict(
                outcome=ScanOutcome.UNAVAILABLE,
                detail=f"clamd connect failed: {exc}",
                **base,
            )
        try:
            sock.sendall(b"zINSTREAM\0")
            offset = 0
            view = data
            while offset < len(view):
                piece = view[offset : offset + CHUNK]
                offset += len(piece)
                sock.sendall(struct.pack(">I", len(piece)) + piece)
            sock.sendall(struct.pack(">I", 0))
            response = self._recv_line(sock)
        except socket.timeout:
            return ScanVerdict(outcome=ScanOutcome.TIMEOUT, detail="clamd INSTREAM timed out", **base)
        except OSError as exc:
            return ScanVerdict(outcome=ScanOutcome.ERROR, detail=f"clamd IO error: {exc}", **base)
        finally:
            try:
                sock.close()
            except OSError:
                pass

        outcome = parse_clamd_instream_line(response)
        if outcome == ScanOutcome.CLEAN and not fresh:
            return ScanVerdict(
                outcome=ScanOutcome.ERROR,
                detail="signature database missing or older than policy; refusing CLEAN",
                **base,
            )
        return ScanVerdict(outcome=outcome, detail=(response or "")[:200], **base)
