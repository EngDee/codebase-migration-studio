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

## P0-2026-12-31 — Worker & RLS assurance (in progress)

- Migration `20261231_0033` defines SECURITY DEFINER discovery functions for scan jobs; PUBLIC execute revoked; worker EXECUTE conditional.
- Corrective migration `20261231_0034` adds `ix_post_submission_incidents_version_app_org` and verifies unique constraint definition without rewriting applied 0032.
- Worker service uses definer functions on PostgreSQL for claimable/stale discovery; lease-token fencing and atomic claim preserved.
- CI must not install `worker_scan_* USING (true)` policies; outbox exception remains documented only.
- P0 acceptance requires exact-SHA PostgreSQL/RLS CI green and independent review — not syntax alone.
