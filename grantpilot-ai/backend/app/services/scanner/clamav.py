"""ClamAV adapter via clamd INSTREAM protocol.

Uses stdlib sockets only — no mandatory extra dependency.
Designed for isolated CI / local clamd. Production activation is a deploy
boundary outside S1-02 acceptance (daemon must not be assumed live).
"""
from __future__ import annotations

import os
import socket
import struct
from typing import BinaryIO

from app.services.scanner.protocol import ScanOutcome, ScanVerdict

# EICAR standard test string (harmless; recognised by AV engines)
EICAR_TEST_SIGNATURE = (
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
)

DEFAULT_TIMEOUT_SECONDS = 30
CHUNK = 2048


class ClamAVScanner:
    def __init__(
        self,
        *,
        host: str | None = None,
        port: int | None = None,
        unix_socket: str | None = None,
        timeout: float | None = None,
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
        self._version_cache: str | None = None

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
        while not buf.endswith(b"\n") and len(buf) < 4096:
            chunk = sock.recv(256)
            if not chunk:
                break
            buf += chunk
        return buf.decode("utf-8", errors="replace").strip()

    def engine_version(self) -> str | None:
        if self._version_cache is not None:
            return self._version_cache
        try:
            sock = self._connect()
            try:
                sock.sendall(b"zVERSION\0")
                line = self._recv_line(sock)
                self._version_cache = line[:128] if line else None
                return self._version_cache
            finally:
                sock.close()
        except OSError:
            return None

    def scan_bytes(self, data: bytes, *, content_hash: str) -> ScanVerdict:
        version = self.engine_version()
        try:
            sock = self._connect()
        except OSError as exc:
            return ScanVerdict(
                outcome=ScanOutcome.UNAVAILABLE,
                content_hash=content_hash,
                scanner_id="clamav",
                scanner_version=version,
                detail=f"clamd connect failed: {exc}",
            )

        try:
            # zINSTREAM protocol
            sock.sendall(b"zINSTREAM\0")
            offset = 0
            while offset < len(data):
                piece = data[offset : offset + CHUNK]
                offset += len(piece)
                sock.sendall(struct.pack(">I", len(piece)) + piece)
            sock.sendall(struct.pack(">I", 0))  # end stream
            response = self._recv_line(sock)
        except socket.timeout:
            return ScanVerdict(
                outcome=ScanOutcome.TIMEOUT,
                content_hash=content_hash,
                scanner_id="clamav",
                scanner_version=version,
                detail="clamd INSTREAM timed out",
            )
        except OSError as exc:
            return ScanVerdict(
                outcome=ScanOutcome.ERROR,
                content_hash=content_hash,
                scanner_id="clamav",
                scanner_version=version,
                detail=f"clamd IO error: {exc}",
            )
        finally:
            try:
                sock.close()
            except OSError:
                pass

        if not response:
            return ScanVerdict(
                outcome=ScanOutcome.INVALID_RESPONSE,
                content_hash=content_hash,
                scanner_id="clamav",
                scanner_version=version,
                detail="empty clamd response",
            )

        # Typical: "stream: OK" or "stream: Eicar-Signature FOUND"
        upper = response.upper()
        if upper.endswith("OK") or " OK" in upper or upper == "OK":
            return ScanVerdict(
                outcome=ScanOutcome.CLEAN,
                content_hash=content_hash,
                scanner_id="clamav",
                scanner_version=version,
                detail=response[:200],
            )
        if "FOUND" in upper:
            return ScanVerdict(
                outcome=ScanOutcome.INFECTED,
                content_hash=content_hash,
                scanner_id="clamav",
                scanner_version=version,
                detail=response[:200],
            )
        if "ERROR" in upper:
            return ScanVerdict(
                outcome=ScanOutcome.ERROR,
                content_hash=content_hash,
                scanner_id="clamav",
                scanner_version=version,
                detail=response[:200],
            )
        return ScanVerdict(
            outcome=ScanOutcome.INVALID_RESPONSE,
            content_hash=content_hash,
            scanner_id="clamav",
            scanner_version=version,
            detail=f"unrecognised clamd response: {response[:200]}",
        )
