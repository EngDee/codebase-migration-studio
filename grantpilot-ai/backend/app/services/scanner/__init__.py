"""Provider-independent malware scanner contract (S1-02)."""
from app.services.scanner.protocol import (
    ScanOutcome,
    ScanVerdict,
    Scanner,
    get_scanner,
)

__all__ = ["ScanOutcome", "ScanVerdict", "Scanner", "get_scanner"]
