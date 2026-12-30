"""R2: application_version_facts composite FK + provenance CHECK (migration 0023+).

Requires PostgreSQL with migrations through current head (20261230_0032).
Uses GRANTPILOT_RLS_DATABASE_URL (app role) for integrity assertions and
GRANTPILOT_DATABASE_URL (superuser) for catalog/revision checks when available.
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

EXPECTED_ALEMBIC_HEAD = "20261230_0032"

pytestmark = pytest.mark.skipif(
    not READY,
    reason="Requires GRANTPILOT_RLS_DATABASE_URL (PostgreSQL with migrations through 0032)",
)
