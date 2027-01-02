"""Worker role policy for email_outbox recovery

Revision ID: 20261215_0013
Revises: 20261215_0012
Create Date: 2026-12-15

Privileges (grantpilot_worker — NOSUPERUSER, NOBYPASSRLS):
- email_outbox: SELECT, UPDATE  (list/claim/status only; no INSERT — API enqueues)
- applications: SELECT          (authorization checks)
- approval_tokens: SELECT       (authorization checks; worker does not mutate tokens)
- No grants on startup_profiles, documents, memberships, billing, etc.

FORCE RLS remains on email_outbox. Application role keeps tenant_isolation.

Trust boundary (intentional):
  Policy worker_outbox_dispatch grants grantpilot_worker USING (true) on
  email_outbox so recovery can list/claim pending rows across tenants without
  a tenant GUC. This is a deliberate exception to tenant_isolation. The worker
  role is a trusted process identity (Celery outbox worker), not an end-user
  credential. Cross-tenant *delivery* is still blocked in application code by
  process_outbox_row (approval token, application status, content digest, and
  organisation_id match). Do not expand grants beyond outbox + read-only auth
  tables without a new security review.

Role creation is operational; migration is a no-op if role is missing.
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
            -- Minimal privileges only (no INSERT on outbox; no token mutation)
            EXECUTE 'GRANT SELECT, UPDATE ON email_outbox TO grantpilot_worker';
            EXECUTE 'GRANT SELECT ON applications TO grantpilot_worker';
            EXECUTE 'GRANT SELECT ON approval_tokens TO grantpilot_worker';
            -- Explicitly ensure no broad defaults linger if re-run after older grants
            EXECUTE 'REVOKE INSERT, DELETE ON email_outbox FROM grantpilot_worker';
            EXECUTE 'REVOKE ALL ON audit_events FROM grantpilot_worker';
            EXECUTE 'REVOKE UPDATE, INSERT, DELETE ON approval_tokens FROM grantpilot_worker';
            EXECUTE 'REVOKE INSERT, UPDATE, DELETE ON applications FROM grantpilot_worker';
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
