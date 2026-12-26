"""ClamAV adapter via clamd INSTREAM protocol.

Uses stdlib sockets only. Only a complete documented clean response may be CLEAN.
Fail-closed: no CLEAN without a valid, sufficiently fresh signature database.
"""
from __future__ import annotations

import os
import re
import socket
import struct
import subprocess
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

_CLEAN_RE = re.compile(r"^stream: OK$")
_FOUND_RE = re.compile(r"^stream: .+ FOUND$")
_ERROR_RE = re.compile(r"^stream: .+ ERROR$")
_VERSION_RE = re.compile(
    r"^ClamAV\s+(?P<engine>\S+)/(?P<db>\d+)/(?P<date>.+)$"
)
_SIG_DATE_FORMATS = (
    "%a %b %d %H:%M:%S %Y",
    "%a %b %d %H:%M:%S %Y %Z",
    "%d %b %Y %H:%M %Z",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%SZ",
)
# Some clamd builds reject VERSION outside IDSESSION or return COMMAND UNAVAILABLE.
_VERSION_COMMANDS = (
    b"nVERSION\n",
    b"zVERSION\0",
    b"VERSION\n",
)


def normalize_clamd_response(raw: str | bytes | None) -> str:
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", errors="replace")
    else:
        text = raw
    text = text.replace("\x00", "")
    text = text.replace("\r", "")
    return text.strip()


def parse_signature_datetime(date_raw: str | None) -> datetime | None:
    if not date_raw:
        return None
    s = date_raw.strip()
    if not s:
        return None
    s_norm = re.sub(r"\s+", " ", s)
    for candidate in (s_norm, s):
        for fmt in _SIG_DATE_FORMATS:
            try:
                dt = datetime.strptime(candidate, fmt)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
            except ValueError:
                continue
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (TypeError, ValueError, IndexError):
        return None


def parse_clamd_instream_line(raw: str | bytes | None) -> ScanOutcome:
    text = normalize_clamd_response(raw)
    if not text:
        return ScanOutcome.INVALID_RESPONSE
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) != 1:
        return ScanOutcome.INVALID_RESPONSE
    line = lines[0].strip()
    if not line.startswith("stream:"):
        return ScanOutcome.INVALID_RESPONSE
    if _CLEAN_RE.match(line):
        return ScanOutcome.CLEAN
    if _FOUND_RE.match(line):
        return ScanOutcome.INFECTED
    if _ERROR_RE.match(line) or " ERROR" in line or line.endswith(" ERROR"):
        return ScanOutcome.ERROR
    return ScanOutcome.INVALID_RESPONSE


def parse_clamd_version(
    raw: str | bytes | None,
) -> tuple[str | None, str | None, datetime | None, str | None]:
    text = normalize_clamd_response(raw)
    if not text:
        return None, None, None, None
    line = text.splitlines()[0].strip()
    m = _VERSION_RE.match(line)
    if not m:
        return (line[:128] or None), None, None, None
    date_raw = m.group("date").strip()
    sig_at = parse_signature_datetime(date_raw)
    return m.group("engine"), m.group("db"), sig_at, date_raw


def signature_is_fresh(
    sig_at: datetime | None,
    *,
    now: datetime | None = None,
    max_age_hours: float | None = None,
) -> bool:
    if sig_at is None:
        return False
    hours = max_age_hours
    if hours is None:
        hours = float(os.getenv("GRANTPILOT_CLAMAV_MAX_DB_AGE_HOURS", str(DEFAULT_MAX_DB_AGE_HOURS)))
    now = now or datetime.now(timezone.utc)
    if sig_at.tzinfo is None:
        sig_at = sig_at.replace(tzinfo=timezone.utc)
    age_seconds = (now - sig_at).total_seconds()
    if age_seconds < -3600:
        return False
    return age_seconds <= hours * 3600


def _clamscan_version_banner() -> str | None:
    """Local engine banner: 'ClamAV eng/db/date' (same DB clamd loads)."""
    try:
        proc = subprocess.run(
            ["clamscan", "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("ClamAV "):
            return line[:256]
    return None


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
        while len(buf) < 8192:
            if b"\x00" in buf or b"\n" in buf:
                break
            chunk = sock.recv(256)
            if not chunk:
                break
            buf += chunk
            if b"\x00" in chunk or b"\n" in chunk:
                break
        return buf.decode("utf-8", errors="replace")

    def read_version(self) -> str | None:
        """Daemon VERSION first; fall back to clamscan --version banner.

        Scan bytes still go through clamd INSTREAM. Banner is only used for
        engine/db/freshness metadata (fail-closed if neither source parses).
        """
        last_raw: str | None = None
        for cmd in _VERSION_COMMANDS:
            try:
                sock = self._connect()
            except OSError:
                continue
            try:
                sock.sendall(cmd)
                raw = normalize_clamd_response(self._recv_line(sock))
            except OSError:
                raw = ""
            finally:
                try:
                    sock.close()
                except OSError:
                    pass
            if not raw:
                continue
            last_raw = raw[:256]
            engine, db, sig_at, _ = parse_clamd_version(raw)
            if engine and db and sig_at is not None:
                self._version_raw = last_raw
                return self._version_raw
            if engine and db:
                self._version_raw = last_raw
                return self._version_raw

        banner = _clamscan_version_banner()
        if banner:
            engine, db, sig_at, _ = parse_clamd_version(banner)
            if engine and db:
                self._version_raw = banner[:256]
                return self._version_raw

        self._version_raw = last_raw
        return self._version_raw

    def scan_bytes(self, data: bytes, *, content_hash: str) -> ScanVerdict:
        version_raw = self._version_raw or self.read_version()
        engine, db, sig_at, date_raw = parse_clamd_version(version_raw)
        fresh = signature_is_fresh(sig_at, max_age_hours=self.max_db_age_hours)
        base = dict(
            content_hash=content_hash,
            scanner_id="clamav",
            scanner_version=engine or (version_raw[:64] if version_raw else None),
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
            reason = "missing"
            if date_raw and sig_at is None:
                reason = f"unparseable date field ({date_raw[:64]!r})"
            elif sig_at is not None:
                reason = f"stale or implausible (sig_at={sig_at.isoformat()})"
            elif version_raw and "UNAVAILABLE" in version_raw.upper():
                reason = f"VERSION command unavailable ({version_raw[:64]!r})"
            elif not version_raw:
                reason = "VERSION unavailable"
            return ScanVerdict(
                outcome=ScanOutcome.ERROR,
                detail=f"signature database {reason}; refusing CLEAN",
                **base,
            )
        detail = normalize_clamd_response(response)[:200]
        return ScanVerdict(outcome=outcome, detail=detail, **base)
