"""Durable document malware scan jobs (S1-02 / A1 lease fencing).

pending/failed → processing (atomic claim + attempt + lease) → completed/failed.
Stale workers without the current lease_token cannot bind document trust.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import storage as storage_service
from app.models import Document
from app.models_document_scan import DocumentScanAttempt, DocumentScanJob
from app.services.scanner import ScanOutcome, get_scanner
from app.services.scanner.resource_limits import guarded_scan_bytes
from app.services.upload_scan import (
    DOCUMENT_TRUST_POLICY_VERSION,
    SCAN_PENDING,
    apply_scan_result,
    is_production_env,
    upload_scan_enabled,
)

JOB_PENDING = "pending"
JOB_PROCESSING = "processing"
JOB_COMPLETED = "completed"
JOB_FAILED = "failed"
JOB_DEAD = "dead"

ATTEMPT_CLAIMED = "claimed"
ATTEMPT_COMPLETED = "completed"
ATTEMPT_FAILED = "failed"
ATTEMPT_SUPERSEDED = "superseded"

def _positive_int_env(name: str, default: int, *, minimum: int = 1, maximum: int = 100) -> int:
    """Parse positive integer env; clamp to [minimum, maximum]. Invalid → default."""
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if value < minimum:
        return default
    return min(value, maximum)


MAX_ATTEMPTS = _positive_int_env("GRANTPILOT_SCAN_MAX_ATTEMPTS", 5, minimum=1, maximum=100)
STALE_PROCESSING_SECONDS = _positive_int_env(
    "GRANTPILOT_SCAN_STALE_SECONDS", 300, minimum=30, maximum=86400
)
RECOVERY_BATCH = _positive_int_env("GRANTPILOT_SCAN_RECOVERY_BATCH", 50, minimum=1, maximum=500)


def _new_lease() -> str:
    return secrets.token_hex(16)


def _dialect_name(db: AsyncSession) -> str:
    try:
        return db.get_bind().dialect.name
    except Exception:
        if db.bind is not None:
            return db.bind.dialect.name
        return "sqlite"
