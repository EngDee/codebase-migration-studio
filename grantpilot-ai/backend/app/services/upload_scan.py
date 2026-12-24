"""Upload malware quarantine foundation (S1-03 / ADR-002 Decision 4).

Lifecycle:

    pending_scan → available   (only after a genuine clean result)
    pending_scan → quarantined (after a genuine dirty result)

Invariant
---------
No production document may become extractable merely because malware
scanning is disabled. "Scanner disabled" is not "scanner clean".

When scanning is unavailable
----------------------------
* Production: new uploads are stored as ``pending_scan``. Extraction and
  ordinary download stay blocked until a genuine clean result is recorded
  against the document's current ``content_hash``. Without a real scanner
  integration those documents remain non-extractable.
* Test / development with GRANTPILOT_UPLOAD_SCAN_ENABLED=false: uploads
  may start as ``available`` so local E2E can run. That status is an
  explicit non-production convenience and does **not** assert malware
  cleanliness.

A clean result is bound to ``scan_content_hash``. If the stored bytes
change (content_hash diverges), the prior result no longer authorises
extract/download.

There is no production API that fabricates a clean result. Test-only
injection is gated on GRANTPILOT_ENV=test.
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


def is_production_env() -> bool:
    return get_settings().normalized_env() == "production"


def initial_scan_status() -> str:
    """Status for a newly uploaded document.

    Production always starts pending_scan — disabled scanning must not
    mark documents extractable.

    Non-production:
      flag ON  → pending_scan (fail-closed until a recorded result)
      flag OFF → available (test/dev convenience only; not a clean claim)
    """
    if is_production_env():
        return SCAN_PENDING
    if upload_scan_enabled():
        return SCAN_PENDING
    return SCAN_AVAILABLE


def require_document_available(doc: Document, *, action: str) -> None:
    """Reject extract/download unless the document is authorised for use.

    Production requires:
      - scan_status == available
      - a recorded scan_result
      - scan_content_hash matching the current content_hash
    """
    status = (getattr(doc, "scan_status", None) or "").lower()
    if not status:
        status = SCAN_PENDING if is_production_env() else SCAN_AVAILABLE

    if status == SCAN_QUARANTINED:
        raise HTTPException(
            status_code=403,
            detail=f"Document is quarantined; {action} is not permitted",
        )
    if status == SCAN_PENDING:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Document scan is pending; {action} is not permitted until a "
                "genuine clean scanner result is recorded"
            ),
        )
    if status != SCAN_AVAILABLE:
        raise HTTPException(
            status_code=409,
            detail=f"Document scan_status={status!r} blocks {action}",
        )

    if is_production_env():
        result = (getattr(doc, "scan_result", None) or "").strip()
        if not result:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Production {action} requires a genuine clean scanner result; "
                    "scanner-disabled does not authorise extraction"
                ),
            )
        scanned_hash = getattr(doc, "scan_content_hash", None)
        current_hash = getattr(doc, "content_hash", None)
        if not scanned_hash or not current_hash or scanned_hash != current_hash:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Scan result is not bound to the current document content; "
                    f"{action} is not permitted"
                ),
            )


def apply_scan_result(
    doc: Document,
    *,
    clean: bool,
    result: str | None = None,
) -> Document:
    """Record a scanner outcome bound to the document's current content_hash.

    Does not invent clean results. Callers must only invoke this with a real
    scanner decision (or the test-only endpoint under GRANTPILOT_ENV=test).
    """
    content_hash = getattr(doc, "content_hash", None)
    if clean:
        if not content_hash:
            raise HTTPException(
                status_code=400,
                detail="Cannot mark clean without a content_hash to bind the result",
            )
        doc.scan_status = SCAN_AVAILABLE
        doc.scan_result = (result or "clean")[:64]
        doc.scan_content_hash = content_hash
    else:
        doc.scan_status = SCAN_QUARANTINED
        doc.scan_result = (result or "malware_detected")[:64]
        # Bind hash when present so a later byte change cannot reuse this decision
        doc.scan_content_hash = content_hash
    doc.scanned_at = datetime.now(timezone.utc)
    return doc
