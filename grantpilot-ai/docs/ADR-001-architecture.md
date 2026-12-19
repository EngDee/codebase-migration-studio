# ADR-001: GrantPilot isolated backend architecture

## Status
Accepted for the foundation phase (Issue #2).  
**Auth subsection amended 2026-12-17** — Sprint 1 Gate 1 (Option B) approved by project owner.

## Context
GrantPilot must become a multi-tenant product without integrating into the CCAK website or reusing CCAK credentials. The platform is intended to handle private organisational data, documents, applications, evidence and founder approvals.

## Decision

| Concern | Choice |
|---------|--------|
| API | FastAPI (Python 3.12) under `grantpilot-ai/backend/` |
| Database | PostgreSQL (production); SQLite in-memory for unit tests only |
| **Browser auth** | **Opaque server-managed sessions via HttpOnly cookie (not JWT in localStorage)** |
| Tenant model | `organisations` + `memberships`; all tenant data keyed by `organisation_id` |
| Storage | Private object storage design (local path for dev; S3-compatible later) |
| Background jobs | Celery/Redis with restricted `grantpilot_worker` role for outbox |
| AI provider | Disabled by default; prompts must never invent facts when added |

### Browser session model (Sprint 1)

1. **Credential:** cryptographically secure high-entropy opaque secret; only a secure hash is stored server-side (`auth_sessions.token_hash`).
2. **Cookie (production):** name `__Host-grantpilot_session`; `HttpOnly`; `Secure`; `SameSite=Lax`; `Path=/`; **no** `Domain` attribute.
3. **Development:** non-`__Host-` cookie name and `Secure=False` only when `GRANTPILOT_ENV` is development/test; production must never inherit insecure defaults.
4. **Lifecycle:** configurable idle timeout (default 30 minutes) and absolute lifetime (default 12 hours); server-side logout, revocation, and rotation; session fixation prevented by issuing a new secret at authentication and privilege-relevant changes.
5. **No localStorage JWT fallback** for the browser. Dual competing browser auth systems are forbidden.
6. **CSRF:** synchronizer token bound to the session plus exact `Origin` allowlist validation on unsafe methods. CSRF is **not** an XSS control.
7. **XSS:** HttpOnly reduces theft of the session secret from script but does **not** neutralise XSS. CSP, careful output handling, and frontend hardening remain required.
8. **Multi-organisation:** no arbitrary first-membership selection. Login/org-switch requires explicit organisation selection when multiple active memberships exist. Active membership and account status are verified server-side on every context establishment. Revoked membership and suspended accounts lose access immediately. Org switch must not expose another organisation's records.
9. **Deployment:** prefer same-origin frontend/API via reverse proxy. Cross-origin requires demonstrated cookie, SameSite, CORS, and Origin behaviour under real-browser tests. Session revocation and authorisation remain authoritative on the server. Idle activity stamps may be throttled to limit writes without weakening idle-expiry checks.

Machine/API tokens for non-browser clients are out of scope for Sprint 1 (future ADR if needed).

## Tenant isolation

1. Every authenticated request resolves `user_id` and active `organisation_id` from the **server session**, not from a client-supplied organisation id alone.
2. Profile and document queries always filter by `organisation_id`.
3. Automated tests prove cross-tenant reads return 404/403, not other tenants' data.
4. PostgreSQL RLS under restricted app/worker roles complements API checks.

## Non-goals (this phase)

- Live external grant submission automation
- Connection to CCAK Supabase or live CCAK website
- Live payment rails / production deploy
- Merging into `main` without explicit owner approval

## Consequences

- Clear folder boundary: all backend code lives under `grantpilot-ai/`.
- Fresh `.env` for GrantPilot only (see `backend/.env.example`).
- Frontend must use `credentials: "include"`, CSRF headers, and must not store session secrets in web storage.
- All Bearer/localStorage browser tests and clients must be migrated with the cutover.
