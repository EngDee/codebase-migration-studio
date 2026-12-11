# ADR-001: GrantPilot isolated backend architecture

## Status
Accepted for the foundation phase (Issue #2).

## Context
GrantPilot must become a multi-tenant product without integrating into the CCAK website or reusing CCAK credentials.

## Decision

| Concern | Choice |
|---------|--------|
| API | FastAPI (Python 3.12) under `grantpilot-ai/backend/` |
| Database | PostgreSQL (production); SQLite in-memory for unit tests only |
| Auth | JWT bearer tokens issued by GrantPilot; org membership enforced server-side |
| Tenant model | `organisations` + `memberships`; all tenant data keyed by `organisation_id` |
| Storage | Private object storage design (local path for dev; S3-compatible later) |
| Background jobs | Deferred (Celery/Redis) — not required for this phase |
| AI provider | Deferred; prompts must never invent facts when added |

## Tenant isolation

1. Every authenticated request resolves `user_id` and active `organisation_id`.
2. Profile and document queries always filter by `organisation_id`.
3. Automated tests prove cross-tenant reads return 404/403, not other tenants' data.

## Non-goals (this phase)

- Live external grant submission
- Connection to CCAK Supabase
- Payment rails
- Merging into `main` or CCAK routes

## Consequences

- Clear folder boundary: all backend code lives under `grantpilot-ai/`.
- Fresh `.env` for GrantPilot only (see `backend/.env.example`).
