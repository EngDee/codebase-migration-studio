"""RLS for email_outbox tenant isolation

Revision ID: 20261215_0012
Revises: 20261215_0011
Create Date: 2026-12-15

Application role must SET app.current_org_id. Workers that need cross-tenant
outbox processing must use an explicit service role with BYPASSRLS or set the
correct org GUC per row — not the application tenant role without a GUC.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261215_0012"
down_revision: Union[str, None] = "20261215_0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    org_expr = "current_setting('app.current_org_id', true)"
    table = "email_outbox"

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


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON email_outbox")
    op.execute("ALTER TABLE email_outbox DISABLE ROW LEVEL SECURITY")
