"""membership RLS: auth bootstrap without weakening tenant writes

Revision ID: 20270102_0036
Revises: 20261231_0035
Create Date: 2026-01-02

memberships had a single FOR ALL policy requiring app.current_org_id.
Login lists memberships before any org context exists; registration inserts
before GUC is set; session validation reads membership before deps sets GUC.

Replace with:
- SELECT: organisation_id matches org GUC OR user_id matches user GUC
- INSERT/UPDATE/DELETE: organisation_id must match org GUC only

Does not disable FORCE RLS. Does not grant BYPASSRLS.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "20270102_0036"
down_revision: Union[str, None] = "20261231_0035"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ORG = "nullif(current_setting('app.current_org_id', true), '')"
_USER = "nullif(current_setting('app.current_user_id', true), '')"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(text("DROP POLICY IF EXISTS tenant_isolation ON memberships"))
    op.execute(text("DROP POLICY IF EXISTS memberships_select ON memberships"))
    op.execute(text("DROP POLICY IF EXISTS memberships_insert ON memberships"))
    op.execute(text("DROP POLICY IF EXISTS memberships_update ON memberships"))
    op.execute(text("DROP POLICY IF EXISTS memberships_delete ON memberships"))

    op.execute(text("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY"))
    op.execute(text("ALTER TABLE memberships FORCE ROW LEVEL SECURITY"))

    op.execute(
        text(
            f"""
            CREATE POLICY memberships_select ON memberships
            FOR SELECT
            USING (
                organisation_id = {_ORG}
                OR user_id = {_USER}
            )
            """
        )
    )
    op.execute(
        text(
            f"""
            CREATE POLICY memberships_insert ON memberships
            FOR INSERT
            WITH CHECK (organisation_id = {_ORG})
            """
        )
    )
    op.execute(
        text(
            f"""
            CREATE POLICY memberships_update ON memberships
            FOR UPDATE
            USING (organisation_id = {_ORG})
            WITH CHECK (organisation_id = {_ORG})
            """
        )
    )
    op.execute(
        text(
            f"""
            CREATE POLICY memberships_delete ON memberships
            FOR DELETE
            USING (organisation_id = {_ORG})
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(text("DROP POLICY IF EXISTS memberships_select ON memberships"))
    op.execute(text("DROP POLICY IF EXISTS memberships_insert ON memberships"))
    op.execute(text("DROP POLICY IF EXISTS memberships_update ON memberships"))
    op.execute(text("DROP POLICY IF EXISTS memberships_delete ON memberships"))

    org_expr = "current_setting('app.current_org_id', true)"
    op.execute(
        text(
            f"""
            CREATE POLICY tenant_isolation ON memberships
            FOR ALL
            USING (organisation_id = {org_expr})
            WITH CHECK (organisation_id = {org_expr})
            """
        )
    )
