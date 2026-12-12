# GrantPilot AI — Backend

Isolated FastAPI service. **Not** connected to the CCAK website or CCAK Supabase.

## Layout

```
app/
  api/           # routers (auth, profile, opportunities, saved, documents, health)
  deps.py        # DbSession, CurrentContext (+ RLS GUC), audit helper
  main.py        # app factory + CORS
  models.py
  security.py
  storage.py
  workers.py     # Celery skeleton
  seed.py
alembic/
```

## Setup

```bash
cd grantpilot-ai/backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8001
```

Or from `grantpilot-ai/`: `docker compose up --build` (Alembic + seed on boot).

## Tenant isolation

1. **App layer:** every tenant query filters by `organisation_id` from JWT.
2. **Postgres RLS:** `CurrentContext` runs `set_config('app.current_org_id', org, true)` on the request session (no-op on SQLite).

## Tests

```bash
pytest -q
```

## API paths (unchanged)

| Method | Path |
|--------|------|
| GET | `/health` |
| POST | `/api/v1/auth/register`, `/login` |
| GET/PUT | `/api/v1/profile` |
| GET | `/api/v1/opportunities`, `/api/v1/opportunities/{id}` |
| GET/POST/DELETE | `/api/v1/saved-opportunities` |
| GET/POST | `/api/v1/documents` |
| GET | `/api/v1/documents/{id}/download` |
