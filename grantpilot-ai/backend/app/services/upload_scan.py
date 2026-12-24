"""Upload malware quarantine foundation (S1-03 / ADR-002 Decision 4).

Lifecycle when scanning is enabled:

    pending_scan → available
    pending_scan → quarantined

Extraction and ordinary download reject documents that are not ``available``.

The feature flag GRANTPILOT_UPLOAD_SCAN_ENABLED defaults to OFF so existing
flows keep ``available`` on upload. When the flag is ON, uploads start as
``pending_scan`` and remain fail-closed until a genuine scan result is applied.

There is no configuration path that marks files clean without a scan result.
Test-only helpers may record outcomes under GRANTPILOT_ENV=test.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException

from app.config import get_settings
from app.models import Document

SCAN_PENDING = "pending_scan"
SCAN_AVAILABLE = "available"
SCAN_QUARANTINED = "quarantined"

ALLOWED_STATUSES = frozenset({SCAN_PENDING, SCAN_AVAILABLE, SCAN_QUARANTINED})


def upload_scan_enabled() -> bool:
    return bool(get_settings().GRANTPILOT_UPLOAD_SCAN_ENABLED)


def initial_scan_status() -> str:
    """Status for a newly uploaded document.

    Flag OFF → available (feature inactive; no claim of a clean scan).
    Flag ON  → pending_scan (fail-closed until a real result is recorded).
    """
    if upload_scan_enabled():
        return SCAN_PENDING
    return SCAN_AVAILABLE


def require_document_available(doc: Document, *, action: str) -> None:
    """Reject extract/download when the document is not available."""
    status = (getattr(doc, "scan_status", None) or SCAN_AVAILABLE).lower()
    if status == SCAN_AVAILABLE:
        return
    if status == SCAN_QUARANTINED:
        raise HTTPException(
            status_code=403,
            detail=f"Document is quarantined; {action} is not permitted",
        )
    if status == SCAN_PENDING:
        raise HTTPException(
            status_code=409,
            detail=f"Document scan is pending; {action} is not permitted until available",
        )
    raise HTTPException(
        status_code=409,
        detail=f"Document scan_status={status!r} blocks {action}",
    )


def apply_scan_result(
    doc: Document,
    *,
    clean: bool,
    result: str | None = None,
) -> Document:
    """Record a genuine scanner outcome. Does not invent clean results."""
    if clean:
        doc.scan_status = SCAN_AVAILABLE
        doc.scan_result = (result or "clean")[:64]
    else:
        doc.scan_status = SCAN_QUARANTINED
        doc.scan_result = (result or "malware_detected")[:64]
    doc.scanned_at = datetime.now(timezone.utc)
    return doc
