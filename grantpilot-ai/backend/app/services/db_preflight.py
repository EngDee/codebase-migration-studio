"""Production database identity preflight (S2A-FI-06).

Uses independent connections for API and worker DSNs so worker privileges are
verified as the worker identity, not inspected through the API connection.

Does not print secrets. Safe to call at process start; returns structured results.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

IMMUTABLE_TABLES = (
    "application_versions",
    "application_version_documents",
    "application_version_facts",
    "audit_events",
)

TENANT_RLS_TABLES = (
    # Core application graph
    "applications",
    "documents",
    "application_documents",
    "application_versions",
    "application_version_documents",
    "application_version_facts",
    "document_facts",
    "approval_tokens",
    # Post-submission / scan pipeline
    "post_submission_incidents",
    "document_scan_jobs",
    "document_scan_attempts",
    # Profile / membership / outbox
    "startup_profiles",
    "saved_opportunities",
    "memberships",
    "email_outbox",
)

# Global FORCE RLS is not required when runtime roles never own tenant tables.
# Ownership of a tenant RLS table by API/worker *does* require FORCE RLS.
REQUIRE_FORCE_RLS = False

SENSITIVE_WORKER_DENY_SELECT = ("auth_sessions", "audit_events")
SENSITIVE_WORKER_DENY_MUTATE = (
    "auth_sessions",
    "audit_events",
    "application_versions",
    "application_version_documents",
    "application_version_facts",
)


def role_from_dsn(url: str) -> str | None:
    try:
        parsed = urlparse(url.replace("postgresql+asyncpg://", "postgresql://", 1))
        return parsed.username
    except Exception:  # noqa: BLE001
        return None


def evaluate_tenant_ownership(
    *,
    label: str,
    role_name: str,
    ownership: dict[str, str | None],
    rls: dict[str, dict[str, bool]],
) -> list[str]:
    """Reject runtime ownership of tenant RLS tables unless FORCE RLS is on.

    Pure function for unit tests and production preflight.
    """
    issues: list[str] = []
    for table in TENANT_RLS_TABLES:
        owner = ownership.get(table)
        if not owner or owner != role_name:
            continue
        flags = rls.get(table) or {}
        force = bool(flags.get("force_row_security"))
        row_sec = bool(flags.get("row_security"))
        if not row_sec:
            issues.append(
                f"{label} role owns tenant table {table} but RLS is not enabled"
            )
        elif not force:
            issues.append(
                f"{label} role owns tenant table {table} without FORCE ROW LEVEL SECURITY"
            )
    return issues
