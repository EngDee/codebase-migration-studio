"""Scanner that always reports unavailable — fail closed."""
from __future__ import annotations

from app.services.scanner.protocol import ScanOutcome, ScanVerdict


class UnavailableScanner:
    def identity(self) -> str:
        return "unavailable"

    def scan_bytes(self, data: bytes, *, content_hash: str) -> ScanVerdict:
        return ScanVerdict(
            outcome=ScanOutcome.UNAVAILABLE,
            content_hash=content_hash,
            scanner_id="unavailable",
            scanner_version=None,
            signature_version=None,
            detail="No malware scanner configured; document remains untrusted",
        )
