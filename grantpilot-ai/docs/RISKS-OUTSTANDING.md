# Outstanding risks (GrantPilot)

Evidence levels used below: **implemented** · **unit-tested** · **integration-tested** · **PostgreSQL-tested** · **live-network-tested** · **staging-tested** · **production-proven**.

Updated: **P0 branch acceptance SHA `1671d49f960647b4f52fd5b64793cb6e4ca341df`** (Postgres RLS CI run [53142882513](https://github.com/EngDee/codebase-migration-studio/actions/runs/53142882513) **success**). Status reflects actual code and test evidence, not intended design alone.

| ID | Risk | Severity | Status | Evidence |
|----|------|----------|--------|----------|
| R1 | Ordinary founders could edit global billing keys | Critical | Mitigated — `is_platform_admin` required | unit/integration |
| R2 | Settings encryption derived from session signing material | High | Mitigated — separate `GRANTPILOT_SETTINGS_ENCRYPTION_KEY` | implemented |
| R3 | Weak session/settings secrets usable in production | High | Mitigated — fail-closed when `GRANTPILOT_ENV=production` | unit |
| R4 | Approval token race (double consume) | Medium | Mitigated — atomic `UPDATE … WHERE status=approved` | unit/integration |
| R5 | CI: `ModuleNotFoundError: app` | High | Mitigated — `pythonpath` / `PYTHONPATH` | CI |
| R6 | CI frontend: missing package-lock for npm cache | High | Mitigated | CI |
| R7 | Historical root `.env` may have been exposed | Critical | **OPEN — Owner action** — rotate credentials; deleting `.env` is not rotation | checklist only |
| R8 | PostgreSQL/RLS coverage incomplete | High | **Mitigated on feature branch (P0)** — exact-SHA Postgres RLS green on `1671d49` including inventory, worker boundary, 0035 head, P0 R1/R2/R4 assurance; still **not** production-proven | PostgreSQL-tested in CI |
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
4. **Worker RLS**: App role is tenant-scoped. Optional `grantpilot_worker` role gets a narrow outbox policy (still no superuser / no BYPASSRLS). Application authorization remains mandatory. Scan job discovery uses SECURITY DEFINER functions (`grantpilot_list_*` with explicit EXECUTE grants) rather than `USING (true)` scan policies.
5. **Browser auth**: Opaque HttpOnly sessions + CSRF. Historical JWT localStorage design is **not** current.
6. **Malware scanning**: CI live-daemon proof is not a production HA / signature-freshness ops proof.
7. **Source evidence**: `effective_until` on prior rows is not rewritten (DB forbids UPDATE); supersession is expressed by newer rows with `supersedes_id`.
8. **P0 CI ≠ production**: Green Postgres RLS on the feature branch does not merge to `main`, deploy, or prove production role grants / backup restore.

## Owner actions required

1. Rotate any credentials that may have lived in a previously tracked `.env` (see `CREDENTIAL_ROTATION_CHECKLIST.md`).
2. Set production secrets in a secret manager: session material, settings encryption key, Stripe, Daraja, Pesapal, DB role passwords.
3. Bootstrap platform admins via `users.is_platform_admin` or `GRANTPILOT_PLATFORM_ADMIN_EMAILS`.
4. Keep PR #4 **draft** until Stage 1 acceptance and security review are signed off.
5. Keep live SMTP and automated portal submission **disabled**.
6. Create `grantpilot_worker` role in Postgres before relying on worker policy grants.
7. Perform and record a backup restore drill before production.
8. For production document scanning: deploy clamd LocalSocket, set `GRANTPILOT_SCANNER_BACKEND=clamav`, `GRANTPILOT_CLAMAV_SOCKET`, enable upload scan enforcement, and alert on signature age / daemon health.

## P0-2027-01-01 — Tenant isolation & worker boundary (branch CI closed)

**Status:** **branch P0 CI accepted** on SHA `1671d49f960647b4f52fd5b64793cb6e4ca341df`. Not merged; not production-proven.

| Item | Intent | Evidence |
|------|--------|----------|
| Worker scan discovery | Least privilege: no `worker_scan_* USING (true)` | `20261231_0035` 2-arg claimable + stale definer functions; service calls with `MAX_ATTEMPTS` |
| Privilege model | PUBLIC/app denied; worker EXECUTE only | CI P0 R2 + workflow GRANT/REVOKE |
| Retry parity (R1) | Discovery and claim share max attempts | CI `test_postgres_p0_final_assurance` |
| Worker GUC (R4) | Fail-closed SELECT/UPDATE without / wrong GUC | same suite |
| F-03 hardening | Scoped unique check + version composite index | `20261231_0034` + F-03 proof at head **0035** |
| Policy inventory | Tenant tables + reject unrestricted scan policies | inventory + adversarial matcher |
| Migration proof | Head `20261231_0035`; populated 0022→head | workflow + tests |
| Source integrity | Ordinary `document_scan_jobs.py` | SHA-256 `0b8bbc9b7489de1cb1ee059d0043bfb3263eba5931b815b3a173f59a939ee0f4` |
| Exact-SHA CI | Postgres RLS green | [53142882513](https://github.com/EngDee/codebase-migration-studio/actions/runs/53142882513) |

**Still open for production / founder merge decision:** credential rotation (R7), backup restore (R22), live network drills, and explicit merge/deploy authorization.
