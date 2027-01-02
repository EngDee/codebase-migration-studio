"""Scanner protocol — never map unknown outcomes to clean."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Protocol, runtime_checkable


class ScanOutcome(str, Enum):
    CLEAN = "clean"
    INFECTED = "infected"
    ERROR = "error"
    TIMEOUT = "timeout"
    UNAVAILABLE = "unavailable"
    INVALID_RESPONSE = "invalid_response"


@dataclass(frozen=True)
class ScanVerdict:
    outcome: ScanOutcome
    content_hash: str
    scanner_id: str
    scanner_version: str | None = None
    signature_version: str | None = None
    detail: str | None = None
    scanned_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    policy_version: str = "s1-02-v1"

    @property
    def is_clean(self) -> bool:
        return self.outcome == ScanOutcome.CLEAN

    @property
    def is_infected(self) -> bool:
        return self.outcome == ScanOutcome.INFECTED

    @property
    def fail_closed(self) -> bool:
        """True when the document must not become available."""
        return self.outcome != ScanOutcome.CLEAN


@runtime_checkable
class Scanner(Protocol):
    def identity(self) -> str:
        """Stable scanner provider id (e.g. clamav, unavailable)."""
        ...

    def scan_bytes(self, data: bytes, *, content_hash: str) -> ScanVerdict:
        """Scan exact bytes. Must never invent clean on error/timeout/unavailable."""
        ...


def get_scanner() -> Scanner:
    """Factory: ClamAV when configured; otherwise fail-closed unavailable scanner.

    Production activation of a live scanner daemon is out of scope for S1-02
    deployment boundaries — CI/test may point at a local clamd.
    """
    backend = (os.getenv("GRANTPILOT_SCANNER_BACKEND") or "auto").strip().lower()
    if backend in ("unavailable", "none", "off"):
        from app.services.scanner.unavailable import UnavailableScanner

        return UnavailableScanner()
    if backend == "clamav":
        from app.services.scanner.clamav import ClamAVScanner

        return ClamAVScanner()
    if backend == "auto":
        # Prefer ClamAV when a socket/host is configured; else unavailable.
        if os.getenv("GRANTPILOT_CLAMAV_HOST") or os.getenv("GRANTPILOT_CLAMAV_SOCKET"):
            from app.services.scanner.clamav import ClamAVScanner

            return ClamAVScanner()
        from app.services.scanner.unavailable import UnavailableScanner

        return UnavailableScanner()
    from app.services.scanner.unavailable import UnavailableScanner

    return UnavailableScanner()
