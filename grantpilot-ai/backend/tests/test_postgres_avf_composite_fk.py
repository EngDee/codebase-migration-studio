"""R2: application_version_facts composite FK + provenance CHECK (migration 0023+).

Requires PostgreSQL with migrations through current head (20261227_0028).
Uses GRANTPILOT_RLS_DATABASE_URL (app role) for integrity assertions and
GRANTPILOT_DATABASE_URL (superuser) for catalog/revision checks when available.

The composite FK / CHECK constraints were introduced in 20261220_0023 and must
still hold after later additive migrations (0024–0028 scan status, jobs, source evidence).
"""
from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

APP_URL = os.getenv("GRANTPILOT_RLS_DATABASE_URL", "")
SUPER_URL = os.getenv("GRANTPILOT_DATABASE_URL", "")
READY = APP_URL.startswith("postgresql")

# Current alembic head after S1-04 source_evidence migration.
EXPECTED_ALEMBIC_HEAD = "20261227_0028"

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL (PostgreSQL with migrations through 0028)",
)
