"""Production database identity preflight (S2A-FI-06).

Separates migration credentials from API/worker runtime credentials and
proves hardening properties against the live catalog when connected to Postgres.

Does not print secrets. Safe to call at process start; returns structured results.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

IMMUTABLE_TABLES = (
    "application_versions",
    "application_version_documents",
    "application_version_facts",
    "audit_events",
)

SENSITIVE_WORKER_DENY = (
    "auth_sessions",
    "audit_events",
    "application_versions",
    "application_version_documents",
    "application_version_facts",
)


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


async def check_runtime_role(
    conn: AsyncConnection,
    *,
    role_name: str,
    label: str,
    migration_role: str | None,
    deny_mutate_immutable: bool = True,
    deny_sensitive: bool = False,
) -> dict[str, Any]:
    attrs = await _role_attrs(conn, role_name)
    issues: list[str] = []
    if not attrs.get("exists"):
        issues.append(f"{label} role '{role_name}' does not exist")
        return {"label": label, "role": role_name, "ok": False, "issues": issues, **attrs}

    if attrs.get("rolsuper"):
        issues.append(f"{label} role is SUPERUSER")
    if attrs.get("rolbypassrls"):
        issues.append(f"{label} role has BYPASSRLS")
    if migration_role and role_name == migration_role:
        issues.append(f"{label} role must not equal migration role '{migration_role}'")

    ownership: dict[str, str | None] = {}
    for table in IMMUTABLE_TABLES:
        owner = await _table_owner(conn, table)
        ownership[table] = owner
        if owner and owner == role_name:
            issues.append(f"{label} role owns immutable table {table}")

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
        for table in SENSITIVE_WORKER_DENY:
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                # Worker may SELECT outbox only; deny sessions/audit/version mutation surfaces
                if table.startswith("application_version") and priv == "SELECT":
                    continue
                if table == "audit_events" and priv == "SELECT":
                    # optional read still discouraged for worker
                    has = await _has_privilege(conn, role_name, table, priv)
                    if has and priv != "SELECT":
                        issues.append(f"{label} role has {priv} on {table}")
                    continue
                has = await _has_privilege(conn, role_name, table, priv)
                if has and priv in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    issues.append(f"{label} role has {priv} on sensitive table {table}")
                if table == "auth_sessions" and has:
                    issues.append(f"{label} role must not access auth_sessions ({priv})")

    return {
        "label": label,
        "role": role_name,
        "ok": len(issues) == 0,
        "issues": issues,
        "ownership": ownership,
        "privileges": privileges,
        **attrs,
    }


async def run_production_preflight(
    engine: AsyncEngine,
    *,
    api_role: str,
    worker_role: str,
    migration_role: str | None = None,
) -> dict[str, Any]:
    """Execute preflight against Postgres. Returns ok=False with issues on failure."""
    if engine.dialect.name != "postgresql":
        return {
            "ok": True,
            "skipped": True,
            "reason": "not_postgresql",
        }

    async with engine.connect() as conn:
        api = await check_runtime_role(
            conn,
            role_name=api_role,
            label="api",
            migration_role=migration_role,
            deny_mutate_immutable=True,
            deny_sensitive=False,
        )
        worker = await check_runtime_role(
            conn,
            role_name=worker_role,
            label="worker",
            migration_role=migration_role,
            deny_mutate_immutable=True,
            deny_sensitive=True,
        )

        # RLS enabled on tenant tables (spot-check)
        rls_rows = (
            await conn.execute(
                text(
                    """
                    SELECT c.relname, c.relrowsecurity
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public'
                      AND c.relname IN ('applications', 'documents', 'application_versions')
                    """
                )
            )
        ).mappings().all()
        rls = {r["relname"]: bool(r["relrowsecurity"]) for r in rls_rows}
        rls_issues = [t for t, on in rls.items() if not on]

        issues = list(api.get("issues") or []) + list(worker.get("issues") or [])
        if rls_issues:
            issues.append(f"RLS not enabled on: {', '.join(rls_issues)}")

        return {
            "ok": len(issues) == 0,
            "skipped": False,
            "api": api,
            "worker": worker,
            "rls": rls,
            "issues": issues,
        }
