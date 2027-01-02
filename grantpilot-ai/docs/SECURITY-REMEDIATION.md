# GrantPilot AI — Security remediation report (Issue #3)

**Branch:** `feature/grantpilot-ai-portal`  
**Scope:** GrantPilot only. Does not modify the live CCAK website or reuse CCAK credentials.

## Actions completed (no secret values disclosed)

1. **Tracked `.env` removed** from the working tree on this branch.
2. **`.gitignore` updated** so `.env` and `.env.*` are ignored (with `!.env.example` exceptions only).
3. **CI workflow** under `.github/workflows/grantpilot-ci.yml` for GrantPilot paths.
4. **Isolated backend** uses its own `.env.example` and requires fresh credentials (separate Postgres, session/settings secrets, no CCAK Supabase).
5. **Browser authentication** uses opaque HttpOnly sessions + CSRF (not JWT localStorage).

## Required owner actions (credential rotation)

Any value that may have been present in the previously tracked `.env` must be treated as **compromised**:

1. Identify credential owners (API keys, DB passwords, OAuth secrets, provider keys).
2. **Rotate/revoke** those credentials in the provider dashboards.
3. Place new values only in local/server secret stores — never in Git.
4. Consider history cleanup (`git filter-repo` / BFG) **after** rotation; coordinate force-push with collaborators.
5. Enable GitHub **secret scanning** and **push protection** on the repository if available.

Deleting `.env` from disk is **not** evidence of rotation. See `CREDENTIAL_ROTATION_CHECKLIST.md`.

## GrantPilot security baselines

- Fresh isolated credentials and a **separate** database project.
- Server-side secrets only; no service-role or privileged keys in frontend code.
- Tenant isolation enforced in the API and database layer (RLS + membership).
- Audit logging for sensitive actions.
- Founder approval required before any external grant submission recording.
- External grant pages and uploads treated as untrusted input.
- Billing and SMTP dry-run until explicitly authorised.

## Not done in this change

- Full git history rewrite (requires owner coordination).
- Production deployment.
- Connection to any live CCAK infrastructure.
- Operational proof of credential rotation or backup restore.

## P0-2027-01-01 — Worker & RLS assurance (CI-accepted on branch)

**Acceptance SHA:** `1671d49f960647b4f52fd5b64793cb6e4ca341df`  
**Canonical service module:** `grantpilot-ai/backend/app/services/document_scan_jobs.py`  
**Content SHA-256:** `0b8bbc9b7489de1cb1ee059d0043bfb3263eba5931b815b3a173f59a939ee0f4` (plain Python source; loader/payload transport removed)

### Migrations

- `20261231_0033` — SECURITY DEFINER discovery functions for scan jobs; `search_path` fixed; PUBLIC execute revoked.
- `20261231_0034` — F-03 index/constraint verify (does not rewrite applied 0032).
- `20261231_0035` — claimable discovery parameterized as `grantpilot_list_claimable_scan_jobs(p_limit, p_max_attempts)`; explicit REVOKE from PUBLIC/`grantpilot_app`; GRANT EXECUTE only to `grantpilot_worker` when the role exists. Alembic head is **`20261231_0035`**.

### Worker boundary

- Service uses two-argument claimable discovery and passes `MAX_ATTEMPTS` so discovery and claim paths share the same limit.
- No `worker_scan_* USING (true)` policies in CI; outbox exception remains documented only.
- Worker row SELECT/UPDATE remain GUC-scoped (fail-closed without / with wrong `app.current_org_id`).

### Exact-SHA evidence

| Check | Result |
|-------|--------|
| GrantPilot Postgres RLS | **success** — [run 53142882513](https://github.com/EngDee/codebase-migration-studio/actions/runs/53142882513) on `1671d49` |
| Suite includes | RLS, worker role/lifecycle, inventory, adversarial matcher, F-03 proof, P0 final assurance (R1/R2/R4), AVF, tenant-bound FK, immutability |
| Populated rehearsal | 0022 seed → upgrade through head **0035** (workflow step success) |

This is **CI/Postgres evidence on the feature branch**, not production deployment proof and not a merge to `main`.
