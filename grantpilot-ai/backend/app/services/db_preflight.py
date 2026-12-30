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


async def _role_attrs(conn: AsyncConnection, role_name: str) -> dict[str, Any]:
    row = (
        await conn.execute(
            text(
                """
                SELECT r.rolname, r.rolsuper, r.rolbypassrls, r.rolcanlogin
                FROM pg_roles r
                WHERE r.rolname = :role
                """
            ),
            {"role": role_name},
        )
    ).mappings().first()
    if not row:
        return {"role": role_name, "exists": False}
    return {
        "role": row["rolname"],
        "exists": True,
        "rolsuper": bool(row["rolsuper"]),
        "rolbypassrls": bool(row["rolbypassrls"]),
        "rolcanlogin": bool(row["rolcanlogin"]),
        "nosuperuser": not bool(row["rolsuper"]),
        "nobypassrls": not bool(row["rolbypassrls"]),
    }


async def _current_user(conn: AsyncConnection) -> str | None:
    row = (await conn.execute(text("SELECT current_user AS u"))).mappings().first()
    return row["u"] if row else None


async def _table_owner(conn: AsyncConnection, table: str) -> str | None:
    row = (
        await conn.execute(
            text(
                """
                SELECT pg_catalog.pg_get_userbyid(c.relowner) AS owner
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relname = :table AND c.relkind = 'r'
                """
            ),
            {"table": table},
        )
    ).mappings().first()
    return row["owner"] if row else None


async def _has_privilege(
    conn: AsyncConnection, role: str, table: str, priv: str
) -> bool:
    row = (
        await conn.execute(
            text("SELECT has_table_privilege(:role, :table, :priv) AS ok"),
            {"role": role, "table": f"public.{table}", "priv": priv},
        )
    ).mappings().first()
    return bool(row and row["ok"])


async def _collect_ownership(
    conn: AsyncConnection, tables: tuple[str, ...]
) -> dict[str, str | None]:
    ownership: dict[str, str | None] = {}
    for table in tables:
        ownership[table] = await _table_owner(conn, table)
    return ownership


async def check_runtime_role(
    conn: AsyncConnection,
    *,
    role_name: str,
    label: str,
    migration_role: str | None,
    deny_mutate_immutable: bool = True,
    deny_sensitive: bool = False,
    expect_connected_as: str | None = None,
    rls: dict[str, dict[str, bool]] | None = None,
) -> dict[str, Any]:
    issues: list[str] = []
    connected_as = await _current_user(conn)
    if expect_connected_as and connected_as != expect_connected_as:
        issues.append(
            f"{label} connected as '{connected_as}' but expected '{expect_connected_as}'"
        )

    attrs = await _role_attrs(conn, role_name)
    if not attrs.get("exists"):
        issues.append(f"{label} role '{role_name}' does not exist")
        return {
            "label": label,
            "role": role_name,
            "ok": False,
            "issues": issues,
            "connected_as": connected_as,
            **attrs,
        }

    if attrs.get("rolsuper"):
        issues.append(f"{label} role is SUPERUSER")
    if attrs.get("rolbypassrls"):
        issues.append(f"{label} role has BYPASSRLS")
    if migration_role and role_name == migration_role:
        issues.append(f"{label} role must not equal migration role '{migration_role}'")
    if migration_role and connected_as == migration_role:
        issues.append(f"{label} connected identity is migration role '{migration_role}'")

    ownership_immutable = await _collect_ownership(conn, IMMUTABLE_TABLES)
    for table, owner in ownership_immutable.items():
        if owner and owner == role_name:
            issues.append(f"{label} role owns immutable table {table}")

    ownership_tenant = await _collect_ownership(conn, TENANT_RLS_TABLES)
    ownership = {**ownership_immutable, **ownership_tenant}
    if rls is not None:
        issues.extend(
            evaluate_tenant_ownership(
                label=label,
                role_name=role_name,
                ownership=ownership_tenant,
                rls=rls,
            )
        )

    privileges: dict[str, dict[str, bool]] = {}
    if deny_mutate_immutable:
        for table in IMMUTABLE_TABLES:
            privileges[table] = {}
            for priv in ("UPDATE", "DELETE", "TRUNCATE"):
                has = await _has_privilege(conn, role_name, table, priv)
                privileges[table][priv] = has
                if has:
                    issues.append(f"{label} role has {priv} on {table}")

    if deny_sensitive:
        for table in SENSITIVE_WORKER_DENY_SELECT:
            has = await _has_privilege(conn, role_name, table, "SELECT")
            privileges.setdefault(table, {})["SELECT"] = has
            if has:
                issues.append(f"{label} role has SELECT on {table}")
        for table in SENSITIVE_WORKER_DENY_MUTATE:
            for priv in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                has = await _has_privilege(conn, role_name, table, priv)
                privileges.setdefault(table, {})[priv] = has
                if has:
                    issues.append(f"{label} role has {priv} on {table}")

    return {
        "label": label,
        "role": role_name,
        "ok": len(issues) == 0,
        "issues": issues,
        "ownership": ownership,
        "privileges": privileges,
        "connected_as": connected_as,
        **attrs,
    }


async def _check_rls(conn: AsyncConnection) -> tuple[dict[str, Any], list[str]]:
    rls_rows = (
        await conn.execute(
            text(
                """
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                  AND c.relname = ANY(:tables)
                """
            ),
            {"tables": list(TENANT_RLS_TABLES)},
        )
    ).mappings().all()
    rls = {
        r["relname"]: {
            "row_security": bool(r["relrowsecurity"]),
            "force_row_security": bool(r["relforcerowsecurity"]),
        }
        for r in rls_rows
    }
    issues: list[str] = []
    for table in TENANT_RLS_TABLES:
        flags = rls.get(table)
        if not flags:
            issues.append(f"RLS table missing from catalog: {table}")
            continue
        if not flags.get("row_security"):
            issues.append(f"RLS not enabled on: {table}")
        if REQUIRE_FORCE_RLS and not flags.get("force_row_security"):
            issues.append(f"FORCE ROW LEVEL SECURITY not set on: {table}")
    return rls, issues


async def run_production_preflight(
    engine: AsyncEngine,
    *,
    api_role: str,
    worker_role: str,
    migration_role: str | None = None,
    worker_database_url: str | None = None,
) -> dict[str, Any]:
    """Execute preflight with independent API and worker connections when possible."""
    if engine.dialect.name != "postgresql":
        return {
            "ok": True,
            "skipped": True,
            "reason": "not_postgresql",
        }

    issues: list[str] = []

    async with engine.connect() as api_conn:
        rls, rls_issues = await _check_rls(api_conn)
        issues.extend(rls_issues)
        api = await check_runtime_role(
            api_conn,
            role_name=api_role,
            label="api",
            migration_role=migration_role,
            deny_mutate_immutable=True,
            deny_sensitive=False,
            expect_connected_as=api_role,
            rls=rls,
        )
        issues.extend(api.get("issues") or [])

    worker: dict[str, Any]
    if worker_database_url:
        worker_engine = create_async_engine(worker_database_url, echo=False, pool_size=1)
        try:
            async with worker_engine.connect() as worker_conn:
                worker_rls, worker_rls_issues = await _check_rls(worker_conn)
                issues.extend(worker_rls_issues)
                worker = await check_runtime_role(
                    worker_conn,
                    role_name=worker_role,
                    label="worker",
                    migration_role=migration_role,
                    deny_mutate_immutable=True,
                    deny_sensitive=True,
                    expect_connected_as=worker_role,
                    rls=worker_rls,
                )
                issues.extend(worker.get("issues") or [])
        except Exception as exc:  # noqa: BLE001
            worker = {
                "label": "worker",
                "role": worker_role,
                "ok": False,
                "issues": [f"worker DSN connection failed: {type(exc).__name__}"],
            }
            issues.append(f"worker DSN connection failed: {type(exc).__name__}")
        finally:
            await worker_engine.dispose()
    else:
        async with engine.connect() as api_conn:
            worker = await check_runtime_role(
                api_conn,
                role_name=worker_role,
                label="worker",
                migration_role=migration_role,
                deny_mutate_immutable=True,
                deny_sensitive=True,
                rls=rls,
            )
            issues.extend(worker.get("issues") or [])
            issues.append("worker DSN not provided; worker identity not independently connected")

    return {
        "ok": len(issues) == 0,
        "skipped": False,
        "api": api,
        "worker": worker,
        "rls": rls,
        "issues": issues,
        "require_force_rls": REQUIRE_FORCE_RLS,
    }
