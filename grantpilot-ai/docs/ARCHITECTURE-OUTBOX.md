# Outbox dispatch and worker access

## Architecture

```
┌─────────────┐     commit      ┌──────────────┐
│ FastAPI     │ ───────────────▶│ email_outbox │
│ follow-up   │  app DB role    │ status=pending│
└──────┬──────┘                 └──────▲───────┘
       │ after commit                  │ claim
       ▼                               │
┌─────────────┐                 ┌──────┴───────┐
│ Celery task │  worker DB role ▶│ process_row  │
│ send_comm / │  GRANTPILOT_     │ authz+send   │
│ recover     │  WORKER_DATABASE │              │
└─────────────┘  _URL            └──────────────┘
```

### Connection model

| Path | Env var | Postgres role | Notes |
|------|---------|---------------|-------|
| API / Alembic app traffic | `GRANTPILOT_DATABASE_URL` | `grantpilot_app` | FORCE RLS + `tenant_isolation` |
| Celery `send_communication`, `recover_outbox` | `GRANTPILOT_WORKER_DATABASE_URL` | `grantpilot_worker` | NOSUPERUSER, NOBYPASSRLS |
| Celery `run_discovery` | `GRANTPILOT_DATABASE_URL` | app/catalog role | Global sources table |

Production **fails closed** if `GRANTPILOT_WORKER_DATABASE_URL` is missing.

### SQL privileges (`grantpilot_worker`)

| Object | Privileges |
|--------|------------|
| `email_outbox` | `SELECT`, `UPDATE` only (no `INSERT`/`DELETE`) |
| `applications` | `SELECT` |
| `approval_tokens` | `SELECT` |
| All other tenant tables | **none** |

Policy `worker_outbox_dispatch` on `email_outbox` for `TO grantpilot_worker` allows recovery to list pending rows without a tenant GUC. Application code still enforces approval token, application status, content digest, and organisation match.

FORCE ROW LEVEL SECURITY stays enabled. Never grant `BYPASSRLS` or superuser to workers.

### Ops role bootstrap

```sql
CREATE ROLE grantpilot_app LOGIN PASSWORD '...' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE grantpilot_worker LOGIN PASSWORD '...' NOSUPERUSER NOBYPASSRLS;
GRANT CONNECT ON DATABASE grantpilot TO grantpilot_app, grantpilot_worker;
GRANT USAGE ON SCHEMA public TO grantpilot_app, grantpilot_worker;
-- then: alembic upgrade head
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO grantpilot_app;
-- worker table grants applied by migration 20261215_0013 when role exists
```

## Threat model (worker)

| Threat | Control |
|--------|---------|
| API crashes after commit | Recovery beat lists pending and processes |
| Task payload org forged | Row `organisation_id` must match; else permanent fail |
| Outbox ID without approval | `_verify_outbox_authorization` |
| Concurrent workers double-send | Atomic claim `pending/retryable → processing` |
| Worker crash mid-send | Stale processing → retryable after timeout |
| Cross-tenant read via app role | FORCE RLS + GUC |
| Superuser bypass | Forbidden; worker role NOSUPERUSER NOBYPASSRLS |
| Direct SMTP without outbox | Worker rejects missing `outbox_id` |
| Worker writes profiles/docs | No table privileges |

## Residual

Provider-accepted message + failed DB status update can yield a later retry → **possible duplicate**. Not exactly-once.
