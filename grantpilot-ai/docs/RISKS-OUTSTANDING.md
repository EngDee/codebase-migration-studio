# Outstanding risks (GrantPilot)

Evidence levels used below: **implemented** · **unit-tested** · **integration-tested** · **PostgreSQL-tested** · **live-network-tested** · **staging-tested** · **production-proven**.

Updated: Stage 1 **S1-02** (live ClamAV) + **S1-03** (quarantine) acceptance on SHA `b0241c6f` (CI #742/#743). Status reflects actual code and test evidence, not intended design alone.

| ID | Risk | Severity | Status | Evidence |
|----|------|----------|--------|----------|
| R1 | Ordinary founders could edit global billing keys | Critical | Mitigated — `is_platform_admin` required | unit/integration |
| R2 | Settings encryption derived from session signing material | High | Mitigated — separate `GRANTPILOT_SETTINGS_ENCRYPTION_KEY` | implemented |
| R3 | Weak session/settings secrets usable in production | High | Mitigated — fail-closed when `GRANTPILOT_ENV=production` | unit |
| R4 | Approval token race (double consume) | Medium | Mitigated — atomic `UPDATE … WHERE status=approved` | unit/integration |
| R5 | CI: `ModuleNotFoundError: app` | High | Mitigated — `pythonpath` / `PYTHONPATH` | CI |
| R6 | CI frontend: missing package-lock for npm cache | High | Mitigated | CI |
| R7 | Historical root `.env` may have been exposed | Critical | **OPEN — Owner action** — rotate credentials; deleting `.env` is not rotation | checklist only |
| R8 | PostgreSQL/RLS coverage incomplete | High | Partial — CI postgres-rls; email_outbox RLS + worker policy; fact/freeze races; document_scan_jobs RLS | PostgreSQL-tested in CI |
| R9 | Billing has no subscription entitlements yet | High | Open — dry-run only | unit |
| R10 | Live discovery not production-proven | Medium | Partial — allowlisted adapters + fixtures | fixture; live **NOT VERIFIED** |
| R11 | AI proposal path is deterministic, not LLM-backed | Medium | Accepted residual / intentional default | unit |
| R12 | Document malware scanning not integrated | Medium | **Mitigated (S1-02/S1-03)** — live ClamAV adapter + quarantine lifecycle + content-hash binding; CI `clamav-eicar` proves EICAR INFECTED + clean CLEAN on same SHA as full matrix. Production ops (daemon HA, signature update monitoring) still required before production-proven. | unit + integration + live CI |
| R13 | In-process rate limits not multi-replica safe | Low | **OPEN** | implemented in-process only |
| R14 | Document download authentication | Medium | **PARTIAL** — browser path uses session cookie + server auth, not localStorage Bearer; cross-org denial covered by tenant tests; quarantine blocks download | unit/tenant |
| R15 | Agent endpoints could bypass opportunity gate | High | Mitigated — gate on agents eligibility/proposal | unit/integration |
| R16 | Funder email stranded after commit | High | Mitigated — Celery dispatch after commit + recover_outbox beat | unit/integration |
| R17 | Outbox ID alone could send email | High | Mitigated — worker verifies token/org/app/digest | unit |
| R18 | SMTP residual duplicate delivery | Medium | **Accepted residual** — provider may accept retries; not exactly-once | documented |
| R19 | SSRF: DNS rebind between validate and connect | Medium | **Partial** — allowlist + DNS re-check + **TCP connect to validated public IP with original Host/SNI** (`http_fetch._IPPinnedAsyncTransport`); unit tests in `test_ssrf_ip_pin.py`. Live DNS-rebinding drill **NOT VERIFIED**. Allowlist remains mandatory. | unit |
| R20 | Wrong org context on worker | High | Mitigated — payload org must match row or permanent fail | unit |
| R21 | Fact/freeze lock negative-control (delete internal freeze lock) | Medium | **NOT RUN** until PostgreSQL experiment logs exist on an isolated worktree | instrumentation on branch; experiment pending |
| R22 | Backup restoration | High (ops) | **NOT VERIFIED** — runbook mentions backups; no restore drill evidence in repo | n/a |

## Residual limitations (explicit)

1. **SMTP exactly-once**: Not claimed. Atomic claim + recovery reduce duplicates; if SMTP accepts and DB commit fails, stale reclaim may resend.
2. **SSRF**: IP-pinned connect is implemented in code and unit-tested. It is **not** a live-network or production proof. Allowlist remains mandatory.
3. **Live funding intelligence**: Fixtures ≠ production-proven live system.
4. **Worker RLS**: App role is tenant-scoped. Optional `grantpilot_worker` role gets a narrow outbox policy (still no superuser / no BYPASSRLS). Application authorization remains mandatory.
5. **Browser auth**: Opaque HttpOnly sessions + CSRF. Historical JWT localStorage design is **not** current.
6. **Malware scanning**: CI live-daemon proof is not a production HA / signature-freshness ops proof. Production must run clamd with monitored CVD updates; `GRANTPILOT_UPLOAD_SCAN_ENABLED` and scanner backend must be configured deliberately.

## Owner actions required

1. Rotate any credentials that may have lived in a previously tracked `.env` (see `CREDENTIAL_ROTATION_CHECKLIST.md`).
2. Set production secrets in a secret manager: session material, settings encryption key, Stripe, Daraja, Pesapal, DB role passwords.
3. Bootstrap platform admins via `users.is_platform_admin` or `GRANTPILOT_PLATFORM_ADMIN_EMAILS`.
4. Keep PR #4 **draft** until Stage 1 acceptance and security review are signed off.
5. Keep live SMTP and automated portal submission **disabled**.
6. Create `grantpilot_worker` role in Postgres before relying on worker policy grants.
7. Perform and record a backup restore drill before production.
8. For production document scanning: deploy clamd LocalSocket, set `GRANTPILOT_SCANNER_BACKEND=clamav`, `GRANTPILOT_CLAMAV_SOCKET`, enable upload scan enforcement, and alert on signature age / daemon health.
