"""Document trust / malware quarantine (S1-02 / A1 trust resolution)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable

from fastapi import HTTPException

from app.config import get_settings
from app.models import Document

SCAN_PENDING = "pending_scan"
SCAN_AVAILABLE = "available"
SCAN_QUARANTINED = "quarantined"

ALLOWED_STATUSES = frozenset({SCAN_PENDING, SCAN_AVAILABLE, SCAN_QUARANTINED})

DOCUMENT_TRUST_POLICY_VERSION = "s1-02-v1"


def upload_scan_enabled() -> bool:
    return bool(get_settings().GRANTPILOT_UPLOAD_SCAN_ENABLED)


def is_production_env() -> bool:
    return get_settings().normalized_env() == "production"


def initial_scan_status() -> str:
    if is_production_env():
        return SCAN_PENDING
    if upload_scan_enabled():
        return SCAN_PENDING
    return SCAN_AVAILABLE


def _normalized_status(doc: Document) -> str:
    status = (getattr(doc, "scan_status", None) or "").lower()
    if not status:
        return SCAN_PENDING if is_production_env() else SCAN_AVAILABLE
    return status


def _trust_restored(doc: Document) -> bool:
    """True when an authorized resolution is bound to current hash + policy."""
    if getattr(doc, "trust_resolution_status", None) != "restored":
        return False
    res_hash = getattr(doc, "trust_resolution_content_hash", None)
    cur_hash = getattr(doc, "content_hash", None)
    if not res_hash or not cur_hash or res_hash != cur_hash:
        return False
    policy = getattr(doc, "trust_resolution_policy_version", None)
    if policy and policy != DOCUMENT_TRUST_POLICY_VERSION:
        return False
    return True


def is_document_trusted(doc: Document) -> bool:
    status = _normalized_status(doc)
    if status == SCAN_QUARANTINED:
        return False
    if getattr(doc, "trust_revoked_at", None) is not None and not _trust_restored(doc):
        return False
    if status == SCAN_PENDING:
        return False
    if status != SCAN_AVAILABLE:
        return False

    if is_production_env() or upload_scan_enabled():
        result = (getattr(doc, "scan_result", None) or "").strip()
        if not result:
            return False
        scanned_hash = getattr(doc, "scan_content_hash", None)
        current_hash = getattr(doc, "content_hash", None)
        if not scanned_hash or not current_hash or scanned_hash != current_hash:
            return False
        return True

    return True


def require_document_available(doc: Document, *, action: str) -> None:
    status = _normalized_status(doc)

    if status == SCAN_QUARANTINED:
        raise HTTPException(
            status_code=403,
            detail=f"Document is quarantined; {action} is not permitted",
        )
    if getattr(doc, "trust_revoked_at", None) is not None and not _trust_restored(doc):
        raise HTTPException(
            status_code=403,
            detail=(
                f"Document trust has been revoked"
                f" ({getattr(doc, 'trust_revoke_reason', None) or 'policy'}); "
                f"{action} is not permitted until authorized revalidation"
            ),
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

    enforce_binding = is_production_env() or upload_scan_enabled()
    if enforce_binding:
        result = (getattr(doc, "scan_result", None) or "").strip()
        if not result:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"{action} requires a genuine clean scanner result; "
                    "scanner-disabled does not authorise document use"
                    if is_production_env()
                    else f"{action} requires a bound clean scanner result"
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


def require_documents_trusted(
    docs: Iterable[Document],
    *,
    action: str,
) -> None:
    for doc in docs:
        require_document_available(doc, action=action)


def apply_scan_result(
    doc: Document,
    *,
    clean: bool,
    result: str | None = None,
) -> Document:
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
        doc.scan_content_hash = content_hash
    doc.scanned_at = datetime.now(timezone.utc)
    return doc
