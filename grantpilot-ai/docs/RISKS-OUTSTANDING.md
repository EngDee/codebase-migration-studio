# Outstanding risks (GrantPilot)

Evidence levels used below: **implemented** · **unit-tested** · **integration-tested** · **PostgreSQL-tested** · **live-network-tested** · **staging-tested** · **production-proven**.

| ID | Risk | Severity | Status | Evidence |
|----|------|----------|--------|----------|
| R1 | Ordinary founders could edit global billing keys | Critical | Mitigated — `is_platform_admin` required | unit/integration |
| R2 | Settings encryption derived from JWT secret | High | Mitigated — `GRANTPILOT_SETTINGS_ENCRYPTION_KEY` | implemented |
| R3 | Weak JWT defaults usable in production | High | Mitigated — fail-closed when `GRANTPILOT_ENV=production` | unit |
| R4 | Approval token race (double consume) | Medium | Mitigated — atomic `UPDATE … WHERE status=approved` | unit/integration |
| R5 | CI: `ModuleNotFoundError: app` | High | Mitigated — `pythonpath` / `PYTHONPATH` | CI |
| R6 | CI frontend: missing package-lock for npm cache | High | Mitigated | CI |
| R7 | Historical root `.env` may have been exposed | Critical | **Owner action** — rotate credentials | n/a |
| R8 | PostgreSQL/RLS coverage incomplete | High | Partial — CI postgres-rls job; `email_outbox` RLS added | PostgreSQL-tested |
| R9 | Billing has no subscription entitlements yet | High | Open — Phase 7 | — |
| R10 | Live discovery not production-proven | Medium | Partial — allowlisted adapters + fixtures; not a live-tested funding intelligence system | fixture + limited live attempts |
| R11 | AI proposal path is deterministic, not LLM-backed | Medium | Open | unit |
| R12 | Document malware scanning not integrated | Medium | Open | — |
| R13 | In-process rate limits not multi-replica safe | Low | Open | — |
| R14 | Download links do not attach Bearer token | Medium | Open | — |
| R15 | Agent endpoints could bypass opportunity gate | High | Mitigated — gate on `/agents/eligibility` and `/agents/proposal` | unit/integration |
| R16 | Funder email crash window (send before commit) | High | Mitigated — consume+enqueue commit before process | unit/integration |
| R17 | Outbox ID alone could send email | High | Mitigated — worker verifies token/org/app/digest | unit |
| R18 | SMTP residual duplicate delivery | Medium | **Accepted residual** — no provider-side idempotency for plain SMTP; dry-run only in CI; do not claim exactly-once | documented |
| R19 | SSRF: DNS rebind between validate and connect | Medium | Partial — request-time re-check + allowlist; **no TCP pin to validated IP** | unit + residual documented |

## Residual limitations (explicit)

1. **SMTP exactly-once**: Not claimed. Outbox + atomic claim reduce duplicates; provider may still accept retries.
2. **SSRF DNS pinning**: Transport re-validates DNS at request time but does not bind the TCP connection to the pre-validated IP while preserving TLS hostname verification. Discovery stays on the allowlist; fail closed on private answers.
3. **Live funding intelligence**: Fixture-based discovery and parser tests are **not** production-proven live funding intelligence.
4. **Worker RLS**: Application role is tenant-scoped. Workers must set `app.current_org_id` per row or use a dedicated least-privilege service role — not weaken FORCE RLS.

## Owner actions required

1. Rotate any credentials that may have lived in a previously tracked `.env`.
2. Set production secrets in a secret manager: JWT, settings encryption key, Stripe, Daraja, Pesapal.
3. Bootstrap platform admins via `users.is_platform_admin` or `GRANTPILOT_PLATFORM_ADMIN_EMAILS`.
4. Keep PR #4 **draft** until CI is green and security review is signed off.
5. Keep live SMTP and automated portal submission **disabled**.
