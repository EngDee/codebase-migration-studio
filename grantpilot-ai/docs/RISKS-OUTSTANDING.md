# Outstanding risks (Phase 1 audit)

| ID | Risk | Severity | Status |
|----|------|----------|--------|
| R1 | Ordinary founders could edit global billing keys | **Critical** | Mitigated — `is_platform_admin` required |
| R2 | Settings encryption derived from JWT secret | High | Mitigated — `GRANTPILOT_SETTINGS_ENCRYPTION_KEY` |
| R3 | Weak JWT defaults usable in production | High | Mitigated — fail-closed validator when `GRANTPILOT_ENV=production` |
| R4 | Approval token race (double consume) | Medium | Mitigated — atomic `UPDATE … WHERE status=approved` |
| R5 | CI: `ModuleNotFoundError: app` | High | Mitigated — `pythonpath` / `PYTHONPATH` |
| R6 | CI frontend: missing package-lock for npm cache | High | Mitigated — cache path removed |
| R7 | Historical root `.env` may have been exposed | Critical | **Owner action** — rotate all provider credentials in dashboards |
| R8 | No PostgreSQL/RLS tests in CI | High | Open — next stabilisation slice |
| R9 | Billing has no subscription entitlements yet | High | Open — Phase 7 |
| R10 | Discovery still fixture-only (no live sources) | Medium | Open — Phase 2 |
| R11 | AI proposal path is deterministic, not LLM-backed | Medium | Open — Phase 5 |
| R12 | Document malware scanning not integrated | Medium | Open |
| R13 | In-process rate limits not multi-replica safe | Low | Open |
| R14 | Download links do not attach Bearer token | Medium | Open |

## Owner actions required

1. Rotate any credentials that may have lived in a previously tracked `.env`.
2. Set production secrets in a secret manager: JWT, settings encryption key, Stripe, Daraja, Pesapal.
3. Bootstrap platform admins via `users.is_platform_admin` or `GRANTPILOT_PLATFORM_ADMIN_EMAILS`.
4. Keep PR #4 **draft** until CI is green and security review is signed off.
