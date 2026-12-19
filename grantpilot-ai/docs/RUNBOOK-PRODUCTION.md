# Runbook: production-shaped deploy (isolated from CCAK)

## Non-negotiables

- Separate Postgres, Redis, MinIO, secrets — **never** CCAK credentials or DB.
- Feature branch / dedicated deploy only until owner merges.
- `GRANTPILOT_JWT_SECRET` long random; rotate if ever exposed.
- **Live SMTP for funder email remains disabled** until explicit owner enablement.
- **No automated portal POST/PUT** from workers.
- Schema changes via **Alembic only** in production (`GRANTPILOT_ENV=production` disables `create_all`).

## Evidence discipline

Do not call the system production-proven because unit tests pass. Track evidence as:
implemented → unit-tested → integration-tested → PostgreSQL-tested → live-network-tested → staging-tested → production-proven.

Fixture discovery is **not** live funding intelligence.

## Stack (Docker Compose reference)

See `grantpilot-ai/docker-compose.yml`:

- API `:8001`
- Postgres `:5433`
- Redis `:6380`
- MinIO `:9000` / console `:9001`
- Mailpit `:8025`
- Celery worker + beat

```bash
cd grantpilot-ai
docker compose up --build
docker compose exec api alembic upgrade head
docker compose exec api python -m app.seed
```

## Funder email outbox (dispatch architecture)

```
API request
  → build final message + digest
  → consume approval token + INSERT email_outbox (same txn)
  → COMMIT
  → Celery send_communication({outbox_id, organisation_id})
       OR deferred if broker down
Celery beat recover_outbox (every ~60s)
  → reclaim stale processing → retryable_failed
  → list pending/retryable → claim → authorise → send
```

1. Build immutable final message + content digest at approval request.
2. On send: consume approval token + insert `email_outbox` in one transaction; **commit**.
3. **After commit**, dispatch Celery with `outbox_id` + `organisation_id` (from DB at enqueue).
4. Worker sets `app.current_org_id` from payload, re-validates against row, claims, verifies token/app/digest, then sends.
5. Mark `delivered` only after provider acceptance (dry-run in CI).
6. Periodic recovery prevents stranded pending rows after API crash / lost dispatch.
7. Residual SMTP duplicate risk remains if provider accepted and DB update failed; do **not** claim exactly-once.

### Worker database access (selected design)

**Option B + narrow worker role:**

- API role (`grantpilot_app`): FORCE RLS + `tenant_isolation` on `organisation_id = app.current_org_id`.
- Optional worker role (`grantpilot_worker`): NOSUPERUSER, NOBYPASSRLS; policy `worker_outbox_dispatch` allows outbox recovery SELECT/UPDATE without arbitrary tenant GUC (migration `20261215_0013`). Application still enforces approval + org match.
- Payload `organisation_id` is treated as a hint; mismatch → permanently_failed.
- Never use superuser for workers. Never disable FORCE RLS.

Ops: create role before/after migration as needed:

```sql
CREATE ROLE grantpilot_worker LOGIN PASSWORD '...' NOSUPERUSER NOBYPASSRLS;
-- then alembic upgrade head (applies worker policy if role exists)
```

## Operational visibility

`GET /api/v1/admin/ops/status` (platform admin only):

- Outbox counts by status, oldest pending, last delivered
- Last in-process worker activity stamps
- Last discovery scan summary
- Never returns email bodies, credentials, or approval secrets

## Reverse proxy notes

- Terminate TLS at proxy; forward `X-Forwarded-For` for rate limits.
- Expose only: API, frontend; keep Postgres/Redis/MinIO private.
- Webhook routes must be public HTTPS:
  - `/api/v1/billing/webhooks/stripe`
  - `/api/v1/billing/webhooks/daraja`
  - `/api/v1/billing/webhooks/pesapal`

## Env

Copy `backend/.env.example`. Prefer Admin CMS for rotatable provider keys after boot with a bootstrap JWT secret.

Relevant flags:

- `GRANTPILOT_DEMO_MODE` — default false; samples never for external/funder actions
- `GRANTPILOT_DISCOVERY_LIVE` — default false; scheduled discovery uses fixtures
- `GRANTPILOT_OUTBOX_STALE_SECONDS` — default 300
- `GRANTPILOT_OUTBOX_RECOVERY_INTERVAL_SECONDS` — default 60
- SMTP credentials unset / dry-run for funder path

## Backups

- Nightly Postgres dump of the **grantpilot** database only.
- MinIO/S3 versioning for `grantpilot-docs`.
- Retain audit_events ≥ 1 year if policy requires.

## Rate limits

In-process limits (see `app/middleware/rate_limit.py`). For multi-replica, replace with Redis token bucket.

Disable in tests: `GRANTPILOT_RATE_LIMIT=0`.
