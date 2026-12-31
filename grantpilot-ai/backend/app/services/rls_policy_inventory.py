"""Expected RLS policy inventory and comparison helpers (P0 SEC-01 / SEC-02).

Queries PostgreSQL pg_policy metadata and compares against the known
tenant-isolation contract for the 15 TENANT_RLS_TABLES plus audit_events
and the deliberate worker_outbox_dispatch exception.

Does not require FORCE RLS for non-owning runtime roles.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.services.db_preflight import TENANT_RLS_TABLES

# Match tenant GUC in pg_policies.qual / with_check after Postgres normalizes
# casts (e.g. ::text on the setting name, ::character varying on the RHS).
_ORG_GUC = re.compile(
    r"current_setting\(\s*'app\.current_org_id'(?:::text)?\s*,\s*true\s*\)",
    re.IGNORECASE,
)
_ORG_COL = re.compile(r"organisation_id", re.IGNORECASE)


def _norm_expr(expr: str | None) -> str:
    if expr is None:
        return ""
    return " ".join(expr.split()).strip().lower()


def _is_tenant_isolation_expr(expr: str | None) -> bool:
    """True when expression binds organisation_id to app.current_org_id GUC.

    Accepts PostgreSQL-rewritten forms with casts and AND null/empty guards:
      organisation_id = current_setting('app.current_org_id', true)
      (organisation_id)::text = current_setting('app.current_org_id'::text, true)
      organisation_id = (current_setting(...))::character varying
        AND current_setting(...) IS NOT NULL AND current_setting(...) <> ''
    """
    if not expr:
        return False
    n = _norm_expr(expr)
    if n in ("true", "(true)", "true::boolean"):
        return False
    if not _ORG_COL.search(n):
        return False
    if not _ORG_GUC.search(n):
        return False
    # Must equate organisation_id with the GUC (not merely mention both).
    if "=" not in n and "is not distinct from" not in n:
        return False
    return True


def _is_true_expr(expr: str | None) -> bool:
    n = _norm_expr(expr)
    return n in ("true", "(true)", "true::boolean")


EXPECTED_TENANT_TABLES: tuple[str, ...] = tuple(TENANT_RLS_TABLES)

ALLOWED_USING_TRUE: frozenset[tuple[str, str]] = frozenset(
    {
        ("email_outbox", "worker_outbox_dispatch"),
    }
)


async def fetch_policies(conn: AsyncConnection) -> list[dict[str, Any]]:
    rows = (
        await conn.execute(
            text(
                """
                SELECT
                    schemaname,
                    tablename,
                    policyname,
                    permissive,
                    roles::text AS roles,
                    cmd,
                    qual AS using_expr,
                    with_check AS with_check_expr
                FROM pg_policies
                WHERE schemaname = 'public'
                ORDER BY tablename, policyname
                """
            )
        )
    ).mappings().all()
    return [dict(r) for r in rows]


def evaluate_policies(policies: list[dict[str, Any]]) -> dict[str, Any]:
    by_table: dict[str, list[dict[str, Any]]] = {}
    for p in policies:
        by_table.setdefault(p["tablename"], []).append(p)

    missing: list[str] = []
    unexpected_permissive: list[str] = []
    notes: list[str] = []

    for table in EXPECTED_TENANT_TABLES:
        rows = by_table.get(table, [])
        if not rows:
            missing.append(f"{table}: no policies")
            continue
        tenant_ok = False
        for p in rows:
            name = p.get("policyname") or ""
            using = p.get("using_expr")
            wcheck = p.get("with_check_expr")
            if _is_tenant_isolation_expr(using) and (
                wcheck is None
                or _is_tenant_isolation_expr(wcheck)
                or _norm_expr(wcheck) == ""
            ):
                tenant_ok = True
            if _is_true_expr(using) or _is_true_expr(wcheck):
                key = (table, name)
                if key not in ALLOWED_USING_TRUE:
                    unexpected_permissive.append(
                        f"{table}.{name}: USING/WITH CHECK is unrestricted (true)"
                    )
        if not tenant_ok:
            missing.append(f"{table}: no tenant_isolation-style policy")

    audit_rows = by_table.get("audit_events", [])
    if not audit_rows:
        notes.append("audit_events: no policies present (review required)")
    else:
        notes.append(f"audit_events: {len(audit_rows)} policy(ies) present")

    for table in ("document_scan_jobs", "document_scan_attempts"):
        for p in by_table.get(table, []):
            name = p.get("policyname") or ""
            if name.startswith("worker_scan") and (
                _is_true_expr(p.get("using_expr")) or _is_true_expr(p.get("with_check_expr"))
            ):
                unexpected_permissive.append(
                    f"{table}.{name}: worker USING(true) policy present "
                    "(should use SECURITY DEFINER discovery instead)"
                )

    return {
        "ok": not missing and not unexpected_permissive,
        "missing": missing,
        "unexpected_permissive": unexpected_permissive,
        "notes": notes,
        "policy_count": len(policies),
        "tables_covered": sorted(by_table.keys()),
    }


async def verify_policy_inventory(conn: AsyncConnection) -> dict[str, Any]:
    policies = await fetch_policies(conn)
    result = evaluate_policies(policies)
    result["policies"] = policies
    return result
