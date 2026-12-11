# GrantPilot AI — Security remediation report (Issue #3)

**Branch:** `feature/grantpilot-ai-portal`  
**Scope:** GrantPilot only. Does not modify the live CCAK website or reuse CCAK credentials.

## Actions completed (no secret values disclosed)

1. **Tracked `.env` removed** from the working tree on this branch.
2. **`.gitignore` updated** so `.env` and `.env.*` are ignored (with `!.env.example` exceptions only).
3. **CI workflow added** under `.github/workflows/grantpilot-ci.yml` for lint/typecheck/build/tests on GrantPilot paths.
4. **Isolated backend** uses its own `.env.example` and requires fresh credentials (separate Postgres, JWT secret, no CCAK Supabase).

## Required owner actions (credential rotation)

Any value that may have been present in the previously tracked `.env` must be treated as **compromised**:

1. Identify credential owners (Supabase, API keys, DB passwords, OAuth secrets).
2. **Rotate/revoke** those credentials in the provider dashboards.
3. Place new values only in local/server secret stores — never in Git.
4. Consider history cleanup (`git filter-repo` / BFG) **after** rotation; coordinate force-push with collaborators.
5. Enable GitHub **secret scanning** and **push protection** on the repository if available.

## GrantPilot security baselines

- Fresh isolated credentials and a **separate** database project.
- Server-side secrets only; no service-role or privileged keys in frontend code.
- Tenant isolation enforced in the API and database layer.
- Audit logging for sensitive actions.
- Founder approval required before any external grant submission (not implemented in this phase).
- External grant pages and uploads treated as untrusted input.

## Not done in this change

- Full git history rewrite (requires owner coordination).
- Production deployment.
- Connection to any live CCAK infrastructure.
