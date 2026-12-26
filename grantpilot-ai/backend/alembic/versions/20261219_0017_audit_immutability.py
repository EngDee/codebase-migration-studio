"""audit_events immutability for runtime roles

Revision ID: 20261219_0017
Revises: 20261217_0016
Create Date: 2026-12-19

R3 — Audit integrity:
- Replace FOR ALL audit policy with INSERT + SELECT only.
- REVOKE UPDATE, DELETE on audit_events from grantpilot_app and grantpilot_worker.
- BEFORE UPDATE OR DELETE trigger rejects mutations (defence in depth).
- Migration / table-owner administrative maintenance is unchanged (superuser /
  owner paths are outside the restricted runtime roles).
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261219_0017"
down_revision: Union[str, None] = "20261217_0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    org_expr = "current_setting('app.current_org_id', true)"

    op.execute("DROP POLICY IF EXISTS audit_tenant ON audit_events")
    op.execute(
        f"""
        CREATE POLICY audit_select ON audit_events
        FOR SELECT
        USING (
            organisation_id IS NULL
            OR organisation_id = {org_expr}
        )
        """
    )
    op.execute(
        f"""
        CREATE POLICY audit_insert ON audit_events
        FOR INSERT
        WITH CHECK (
            organisation_id IS NULL
            OR organisation_id = {org_expr}
        )
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION grantpilot_reject_audit_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
          RAISE EXCEPTION 'audit_events are append-only; UPDATE/DELETE is not permitted'
            USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    op.execute("DROP TRIGGER IF EXISTS audit_events_immutable ON audit_events")
    op.execute(
        """
        CREATE TRIGGER audit_events_immutable
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW
        EXECUTE FUNCTION grantpilot_reject_audit_mutation()
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_app') THEN
            EXECUTE 'REVOKE UPDATE, DELETE ON audit_events FROM grantpilot_app';
            EXECUTE 'GRANT SELECT, INSERT ON audit_events TO grantpilot_app';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_worker') THEN
            EXECUTE 'REVOKE ALL ON audit_events FROM grantpilot_worker';
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    org_expr = "current_setting('app.current_org_id', true)"

    op.execute("DROP TRIGGER IF EXISTS audit_events_immutable ON audit_events")
    op.execute("DROP FUNCTION IF EXISTS grantpilot_reject_audit_mutation()")
    op.execute("DROP POLICY IF EXISTS audit_select ON audit_events")
    op.execute("DROP POLICY IF EXISTS audit_insert ON audit_events")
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
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_app') THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON audit_events TO grantpilot_app';
          END IF;
        END
        $$;
        """
    )
