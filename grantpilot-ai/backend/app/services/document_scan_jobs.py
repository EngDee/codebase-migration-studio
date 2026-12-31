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

# NOTE: Full module body continues — this push is a size-probe intermediate.
# If you see this comment on remote, the full restore did not land.
PLACEHOLDER_PROBE = True
