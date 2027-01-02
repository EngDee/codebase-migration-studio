"""postgres RLS policies for tenant tables

Revision ID: 20261212_0002
Revises: 20261212_0001
Create Date: 2026-12-12

Application must SET LOCAL app.current_org_id = '<uuid>' on each request
(enforced in a later middleware slice). Policies use nullif-safe current_setting.
SQLite / non-Postgres: upgrade is a no-op.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261212_0002"
down_revision: Union[str, None] = "20261212_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_TABLES = (
    "startup_profiles",
    "saved_opportunities",
    "documents",
    "memberships",
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # Session GUC helper: empty string if unset
    org_expr = "current_setting('app.current_org_id', true)"

    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
            FOR ALL
            USING (organisation_id = {org_expr})
            WITH CHECK (organisation_id = {org_expr})
            """
        )

    # Audit: read only own org rows; inserts allowed when org matches or null
    op.execute("ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_events FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS audit_tenant ON audit_events")
    op.execute(
        f"""
        CREATE POLICY audit_tenant ON audit_events
        FOR ALL
        USING (
            organisation_id IS NULL
            OR organisation_id = {org_expr}
        )
        WITH CHECK (
            organisation_id IS NULL
            OR organisation_id = {org_expr}
        )
        """
    )

    # Table owner / migration role bypass note: app DB user should not be table owner in prod.
    # Catalog funding_opportunities is intentionally NOT RLS-scoped (global read catalog).


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS audit_tenant ON audit_events")
    op.execute("ALTER TABLE audit_events DISABLE ROW LEVEL SECURITY")
