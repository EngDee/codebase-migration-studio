# GrantPilot AI — Backend

Isolated FastAPI service. **Not** connected to the CCAK website or CCAK Supabase.

## Layout

```
app/
  api/           # routers (auth, profile, opportunities, saved, documents, health)
  deps.py        # DbSession, CurrentContext (+ RLS GUC), audit helper
  main.py        # app factory + CORS + security headers
  models.py
  security.py    # password hashing, Origin allowlist
  services/sessions.py  # opaque server-managed sessions
  storage.py
  workers.py     # Celery skeleton
  seed.py
alembic/
```

## Authentication (browser)

Browser authentication uses **opaque server-managed sessions**, not JWT:

1. **Session cookie** — HttpOnly, `SameSite=Lax`, `Secure` in production (`__Host-` prefix).
2. **CSRF synchronizer token** — returned once in JSON; required as `X-CSRF-Token` on unsafe methods.
3. **Origin allowlist** — fail-closed trusted Origin on state-changing auth and mutating API routes.
4. **Server store** — only SHA-256 hashes of session and CSRF secrets are persisted in `auth_sessions`.

JWT is not used for browser session authentication.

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

1. **App layer:** every tenant query filters by `organisation_id` from the validated session context.
2. **Postgres RLS:** `CurrentContext` runs `set_config('app.current_org_id', org, true)` on the request session (no-op on SQLite).

## Tests

```bash
pytest -q
```

## API paths (unchanged)

| Method | Path |
|--------|------|
| GET | `/health` |
| POST | `/api/v1/auth/register`, `/login`, `/logout`, `/csrf`, `/switch-organisation` |
| GET/PUT | `/api/v1/profile` |
| GET | `/api/v1/opportunities`, `/api/v1/opportunities/{id}` |
| GET/POST/DELETE | `/api/v1/saved-opportunities` |
| GET/POST | `/api/v1/documents` |
| GET | `/api/v1/documents/{id}/download` |
