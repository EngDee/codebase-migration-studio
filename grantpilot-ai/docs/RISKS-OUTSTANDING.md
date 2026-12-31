# Outstanding risks (GrantPilot)

Evidence levels used below: **implemented** · **unit-tested** · **integration-tested** · **PostgreSQL-tested** · **live-network-tested** · **staging-tested** · **production-proven**.

Updated: Stage 1 **S1-02…S1-05** locked on SHA `f5de9de` (CI #766 full matrix). Status reflects actual code and test evidence, not intended design alone.

| ID | Risk | Severity | Status | Evidence |
|----|------|----------|--------|----------|
| R1 | Ordinary founders could edit global billing keys | Critical | Mitigated — `is_platform_admin` required | unit/integration |
| R2 | Settings encryption derived from session signing material | High | Mitigated — separate `GRANTPILOT_SETTINGS_ENCRYPTION_KEY` | implemented |
| R3 | Weak session/settings secrets usable in production | High | Mitigated — fail-closed when `GRANTPILOT_ENV=production` | unit |
| R4 | Approval token race (double consume) | Medium | Mitigated — atomic `UPDATE … WHERE status=approved` | unit/integration |
| R5 | CI: `ModuleNotFoundError: app` | High | Mitigated — `pythonpath` / `PYTHONPATH` | CI |
| R6 | CI frontend: missing package-lock for npm cache | High | Mitigated | CI |
| R7 | Historical root `.env` may have been exposed | Critical | **OPEN — Owner action** — rotate credentials; deleting `.env` is not rotation | checklist only |
| R8 | PostgreSQL/RLS coverage incomplete | High | Partial — CI postgres-rls; email_outbox RLS + worker policy; fact/freeze races; document_scan_jobs RLS; **source_evidence append-only**; P0 inventory + definer path pending exact-SHA green | PostgreSQL-tested in CI |
| R9 | Billing has no subscription entitlements yet | High | Open — dry-run only | unit |
| R10 | Live discovery not production-proven | Medium | Partial — allowlisted adapters + fixtures; **fixture path records pending SourceEvidence (S1-05)** | fixture; live **NOT VERIFIED** |
| R11 | AI proposal path is deterministic, not LLM-backed | Medium | Accepted residual / intentional default | unit |
| R12 | Document malware scanning not integrated | Medium | **Mitigated (S1-02/S1-03)** — live ClamAV + quarantine + content-hash binding; CI `clamav-eicar` on same SHA as full matrix. Production ops still required before production-proven. | unit + integration + live CI |
| R13 | In-process rate limits not multi-replica safe | Low | **OPEN** | implemented in-process only |
| R14 | Document download authentication | Medium | **PARTIAL** — session cookie + server auth; quarantine blocks download | unit/tenant |
| R15 | Agent endpoints could bypass opportunity gate | High | Mitigated — gate on agents eligibility/proposal | unit/integration |
| R16 | Funder email stranded after commit | High | Mitigated — Celery dispatch after commit + recover_outbox beat | unit/integration |
| R17 | Outbox ID alone could send email | High | Mitigated — worker verifies token/org/app/digest | unit |
| R18 | SMTP residual duplicate delivery | Medium | **Accepted residual** — provider may accept retries; not exactly-once | documented |
| R19 | SSRF: DNS rebind between validate and connect | Medium | **Partial** — allowlist + DNS re-check + IP-pinned connect; live rebind drill **NOT VERIFIED** | unit |
| R20 | Wrong org context on worker | High | Mitigated — payload org must match row or permanent fail | unit |
| R21 | Fact/freeze lock negative-control | Medium | **NOT RUN** until isolated worktree experiment logs exist | instrumentation pending |
| R22 | Backup restoration | High (ops) | **NOT VERIFIED** | n/a |
| R23 | Source evidence silently rewritten | High | **Mitigated (S1-04/S1-05)** — append-only service; DB BEFORE UPDATE/DELETE trigger; app/worker SELECT+INSERT only; retrieval is `pending`; verification is a new version | unit + PostgreSQL CI |

## Residual limitations (explicit)

1. **SMTP exactly-once**: Not claimed. Atomic claim + recovery reduce duplicates; if SMTP accepts and DB commit fails, stale reclaim may resend.
2. **SSRF**: IP-pinned connect is implemented in code and unit-tested. It is **not** a live-network or production proof. Allowlist remains mandatory.
3. **Live funding intelligence**: Fixtures ≠ production-proven live system. Pending SourceEvidence from fixtures is not human verification.
4. **Worker RLS**: App role is tenant-scoped. Optional `grantpilot_worker` role gets a narrow outbox policy (still no superuser / no BYPASSRLS). Application authorization remains mandatory. Scan job discovery uses SECURITY DEFINER functions (`grantpilot_list_*`) rather than `USING (true)` scan policies.
5. **Browser auth**: Opaque HttpOnly sessions + CSRF. Historical JWT localStorage design is **not** current.
6. **Malware scanning**: CI live-daemon proof is not a production HA / signature-freshness ops proof.
7. **Source evidence**: `effective_until` on prior rows is not rewritten (DB forbids UPDATE); supersession is expressed by newer rows with `supersedes_id`.

## Owner actions required

1. Rotate any credentials that may have lived in a previously tracked `.env` (see `CREDENTIAL_ROTATION_CHECKLIST.md`).
2. Set production secrets in a secret manager: session material, settings encryption key, Stripe, Daraja, Pesapal, DB role passwords.
3. Bootstrap platform admins via `users.is_platform_admin` or `GRANTPILOT_PLATFORM_ADMIN_EMAILS`.
4. Keep PR #4 **draft** until Stage 1 acceptance and security review are signed off.
5. Keep live SMTP and automated portal submission **disabled**.
6. Create `grantpilot_worker` role in Postgres before relying on worker policy grants.
7. Perform and record a backup restore drill before production.
8. For production document scanning: deploy clamd LocalSocket, set `GRANTPILOT_SCANNER_BACKEND=clamav`, `GRANTPILOT_CLAMAV_SOCKET`, enable upload scan enforcement, and alert on signature age / daemon health.

## P0-2026-12-31 — Tenant isolation & worker boundary (closure criteria)

**Status:** remediation in flight on `feature/grantpilot-ai-portal`; acceptance requires exact-SHA Postgres RLS CI green.

| Item | Intent | Code path |
|------|--------|-----------|
| Worker scan discovery | Least privilege: no `worker_scan_* USING (true)` | `20261231_0033` SECURITY DEFINER `grantpilot_list_claimable_scan_jobs` / `grantpilot_list_stale_scan_jobs`; service uses functions on PostgreSQL |
| F-03 hardening | Scoped unique check + version composite index | Corrective `20261231_0034` (does not rewrite applied 0032) |
| Policy inventory | 15 tenant tables + audit; reject unrestricted scan policies | `rls_policy_inventory.py` + CI tests |
| Migration proof | Head asserts `20261231_0034`; populated 0022→head rehearsal | workflow + `test_postgres_f03_migration_proof` |
| Outbox exception | Documented only | `worker_outbox_dispatch` on `email_outbox` |

**Still open until CI green + independent review:** exact-SHA run ID, unedited pytest `-rs` output, catalog evidence that definer functions exist and no `worker_scan_*` policies remain.
