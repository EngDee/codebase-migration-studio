# GrantPilot — local runbook (slice 2)

Isolated stack. Does **not** touch CCAK infrastructure.

## Quick start (Docker)

```bash
cd grantpilot-ai
docker compose up --build
```

| Service | URL |
|---------|-----|
| API | http://localhost:8001/docs |
| Mailpit UI | http://localhost:8025 |
| MinIO console | http://localhost:9001 (grantpilot / grantpilotsecret) |
| Postgres | localhost:5433 (grantpilot / grantpilot / db grantpilot) |
| Redis | localhost:6380 |

On API boot: `alembic upgrade head` → seed sample data → uvicorn.

### Demo login (sample only)

- Email: `demo@grantpilot.local`
- Password: `demo-password-change-me`

Sample opportunities are prefixed `[SAMPLE]` and use `verification_status=sample`. **Not real open calls.**

## Migrations only

```bash
cd backend
export GRANTPILOT_DATABASE_URL=postgresql+asyncpg://grantpilot:grantpilot@localhost:5433/grantpilot
alembic upgrade head
python -m app.seed
```

## RLS note

Postgres RLS policies require `SET LOCAL app.current_org_id = '<org uuid>'` per transaction.
App-layer `organisation_id` filters remain mandatory. Middleware to set the GUC arrives with router refactor.

## Tests (no Docker required)

```bash
cd backend
pip install -r requirements.txt
pytest -q
```

Uses in-memory SQLite; RLS migration is a no-op on non-Postgres.

## Security

- Change `GRANTPILOT_JWT_SECRET` before any shared environment.
- Never point this compose file at the CCAK database.
- Rotate any credentials that may have existed in a previously tracked `.env`.
