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
# migrations (includes email_outbox + RLS)
docker compose exec api alembic upgrade head
docker compose exec api python -m app.seed
```

## Funder email outbox

1. Build immutable final message + content digest at approval request.
2. On send: consume approval token + insert `email_outbox` in one transaction; **commit**.
3. Worker claims `pending` / `retryable_failed` only; verifies org, application, token, action, digest.
4. Send stored body only after claim; mark `delivered` only after provider acceptance (dry-run in CI).
5. Residual SMTP duplicate risk is documented; do not claim exactly-once delivery.

## RLS

Application DB role must not own tables and must not bypass RLS. Set `app.current_org_id` per request. Tenant tables include `email_outbox`. Workers: set org GUC per row or use an explicit least-privilege service role.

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
- SMTP credentials unset / dry-run for funder path

## Backups

- Nightly Postgres dump of the **grantpilot** database only.
- MinIO/S3 versioning for `grantpilot-docs`.
- Retain audit_events ≥ 1 year if policy requires.

## Rate limits

In-process limits (see `app/middleware/rate_limit.py`). For multi-replica, replace with Redis token bucket.

Disable in tests: `GRANTPILOT_RATE_LIMIT=0`.
