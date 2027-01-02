# GrantPilot architecture & dependency map (Sprint 1 session model)

## Boundaries

- Code lives under `grantpilot-ai/` on `feature/grantpilot-ai-portal`.
- Isolated from CCAK website, DB, and credentials.
- Multi-tenant: **opaque HttpOnly session cookie** carries server-side session; org from session + membership; optional Postgres RLS GUC.

## Runtime modules

```
React (Vite) ──credentials + CSRF──▶ FastAPI
                                      ├─ auth (cookie session / CSRF / logout)
                                      ├─ profile / docs / opportunities
                                      ├─ agents (eligibility, proposal, quality)
                                      ├─ applications + approval tokens
                                      ├─ communications (approval-gated email)
                                      ├─ billing webhooks (Stripe/Daraja/Pesapal)
                                      ├─ admin CMS (platform_admin only)
                                      ├─ Celery (discovery / communications queues)
                                      └─ storage (local | S3/MinIO)
```

Browser credentials: **not** stored in localStorage. Session secret is HttpOnly; CSRF token is memory-only on the client.

## Trust boundaries

| Actor | Can do |
|-------|--------|
| Anonymous | Register/login, health |
| Org founder/member | Tenant data only (active membership) |
| Platform admin | Global settings, payment health, allowlist |
| Payment providers | Webhooks with signature/callback verification |

## Data stores

- Postgres (prod) / SQLite (tests)
- Redis (Celery)
- Object storage for documents
- `system_settings` encrypted secrets (platform)
- `auth_sessions` (hashed session + CSRF secrets only)

## Not yet operational (do not claim)

- Live funding-source network (Phase 2)
- LLM proposal generation (Phase 5)
- Subscription catalogue & entitlements (Phase 7)
