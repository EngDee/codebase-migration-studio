# GrantPilot architecture & dependency map (post Phase-1 stabilisation)

## Boundaries

- Code lives under `grantpilot-ai/` on `feature/grantpilot-ai-portal`.
- Isolated from CCAK website, DB, and credentials.
- Multi-tenant: JWT carries `org`; app filters + optional Postgres RLS GUC.

## Runtime modules

```
React (Vite) ──HTTP/JWT──▶ FastAPI
                              ├─ auth / profile / docs / opportunities
                              ├─ agents (eligibility, proposal, quality)
                              ├─ applications + approval tokens
                              ├─ communications (approval-gated email)
                              ├─ billing webhooks (Stripe/Daraja/Pesapal)
                              ├─ admin CMS (platform_admin only)
                              ├─ Celery (discovery / communications queues)
                              └─ storage (local | S3/MinIO)
```

## Trust boundaries

| Actor | Can do |
|-------|--------|
| Anonymous | Register/login, health |
| Org founder/member | Tenant data only |
| Platform admin | Global settings, payment health, allowlist |
| Payment providers | Webhooks with signature/callback verification |

## Data stores

- Postgres (prod) / SQLite (tests)
- Redis (Celery)
- Object storage for documents
- `system_settings` encrypted secrets (platform)

## Not yet operational (do not claim)

- Live funding-source network (Phase 2)
- LLM proposal generation (Phase 5)
- Subscription catalogue & entitlements (Phase 7)
- Postgres RLS CI job (next)
