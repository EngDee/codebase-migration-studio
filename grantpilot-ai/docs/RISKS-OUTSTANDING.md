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
| R8 | PostgreSQL/RLS coverage incomplete | High | Partial — CI postgres-rls; `email_outbox` RLS + worker policy migration | PostgreSQL-tested |
| R9 | Billing has no subscription entitlements yet | High | Open — Phase 7 | — |
| R10 | Live discovery not production-proven | Medium | Partial — allowlisted adapters + fixtures | fixture + limited live attempts |
| R11 | AI proposal path is deterministic, not LLM-backed | Medium | Open | unit |
| R12 | Document malware scanning not integrated | Medium | Open | — |
| R13 | In-process rate limits not multi-replica safe | Low | Open | — |
| R14 | Download links do not attach Bearer token | Medium | Open | — |
| R15 | Agent endpoints could bypass opportunity gate | High | Mitigated — gate on agents eligibility/proposal | unit/integration |
| R16 | Funder email stranded after commit | High | Mitigated — Celery dispatch after commit + recover_outbox beat | unit/integration |
| R17 | Outbox ID alone could send email | High | Mitigated — worker verifies token/org/app/digest | unit |
| R18 | SMTP residual duplicate delivery | Medium | **Accepted residual** — provider may accept retries; not exactly-once | documented |
| R19 | SSRF: DNS rebind between validate and connect | Medium | Partial — request-time re-check + allowlist; no TCP pin | unit + residual documented |
| R20 | Wrong org context on worker | High | Mitigated — payload org must match row or permanent fail | unit |

## Residual limitations (explicit)

1. **SMTP exactly-once**: Not claimed. Atomic claim + recovery reduce duplicates; if SMTP accepts and DB commit fails, stale reclaim may resend.
2. **SSRF DNS pinning**: No TCP pin to validated IP; allowlist remains mandatory.
3. **Live funding intelligence**: Fixtures ≠ production-proven live system.
4. **Worker RLS**: App role is tenant-scoped. Optional `grantpilot_worker` role gets a narrow outbox policy (still no superuser / no BYPASSRLS). Application authorization remains mandatory.

## Owner actions required

1. Rotate any credentials that may have lived in a previously tracked `.env`.
2. Set production secrets in a secret manager: JWT, settings encryption key, Stripe, Daraja, Pesapal.
3. Bootstrap platform admins via `users.is_platform_admin` or `GRANTPILOT_PLATFORM_ADMIN_EMAILS`.
4. Keep PR #4 **draft** until CI is green and security review is signed off.
5. Keep live SMTP and automated portal submission **disabled**.
6. Create `grantpilot_worker` role in Postgres before relying on worker policy grants.
