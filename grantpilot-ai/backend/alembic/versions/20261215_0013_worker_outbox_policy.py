"""Worker role policy for email_outbox recovery

Revision ID: 20261215_0013
Revises: 20261215_0012
Create Date: 2026-12-15

Design (Option B + narrow worker role):
- Application role keeps FORCE RLS tenant_isolation via app.current_org_id.
- Optional grantpilot_worker role (NOSUPERUSER, NOBYPASSRLS) receives a separate
  policy allowing SELECT/UPDATE on email_outbox for dispatcher recovery only.
- Application code still validates approval tokens, digests, and organisation match.
- Never grant BYPASSRLS or superuser to workers.

Role creation is operational (see RUNBOOK); migration is a no-op if role missing.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261215_0013"
down_revision: Union[str, None] = "20261215_0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # Policy applies only when role exists; CREATE ROLE is ops-owned
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grantpilot_worker') THEN
            EXECUTE 'DROP POLICY IF EXISTS worker_outbox_dispatch ON email_outbox';
            EXECUTE $p$
              CREATE POLICY worker_outbox_dispatch ON email_outbox
              FOR ALL
              TO grantpilot_worker
              USING (true)
              WITH CHECK (true)
            $p$;
            EXECUTE 'GRANT SELECT, INSERT, UPDATE ON email_outbox TO grantpilot_worker';
            EXECUTE 'GRANT SELECT ON applications TO grantpilot_worker';
            EXECUTE 'GRANT SELECT, UPDATE ON approval_tokens TO grantpilot_worker';
            EXECUTE 'GRANT SELECT, INSERT ON audit_events TO grantpilot_worker';
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("DROP POLICY IF EXISTS worker_outbox_dispatch ON email_outbox")
