# GrantPilot implementation status (feature/grantpilot-ai-portal)

| Slice | Status | Notes |
|-------|--------|-------|
| 1 Inspect / security | done | Isolated branch; no CCAK integration |
| 2 Compose + Alembic + RLS + seed | done | Docker stack + sample data |
| 3 API routers + GUC | done | Modular routers |
| 4 MinIO/S3 storage | done | Local FS for tests |
| 5 Frontend wiring | done | Auth, profile, opps, docs |
| 6 Grant Hunter | done | Fixtures only in CI |
| 7 Agents | done | Deterministic structured I/O |
| 8 Approvals | done | External actions gated |
| 9 Email follow-up | done | Token-gated SMTP/dry-run |
| 10 Billing | done | Stripe/Daraja/Pesapal + health |
| 11 Admin CMS | done | Encrypted settings + UI |
| 12 Hardening | done | Rate limits, runbooks, CI |

**PR policy:** draft PR for review only — never auto-merge to `main`.
