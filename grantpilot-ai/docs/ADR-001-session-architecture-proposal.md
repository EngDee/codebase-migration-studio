# ADR-001 revision proposal — Browser session architecture

**Status:** Proposed — awaiting project-owner approval (Sprint 1 Gate 1)  
**Supersedes (in part):** Auth row of accepted ADR-001 (JWT bearer for browser)  
**Baseline code:** `ac126a324233b941cbce61836595934b611eeb75`  
**Related audit:** `docs/SPRINT-1-PHASE-0-AUDIT.md`

---

## 1. Current design (verified in code)

GrantPilot issues **stateless HS256 JWT access tokens** from `POST /api/v1/auth/register` and `POST /api/v1/auth/login`.

- Claims: `sub` (user id), `org` (organisation id), `exp`.
- Default lifetime: **24 hours** (`ACCESS_TOKEN_EXPIRE_MINUTES = 1440`).
- Browser stores the raw JWT in **`localStorage["grantpilot_token"]`** and sends `Authorization: Bearer …`.
- Validation loads the user and requires a matching `memberships` row; then sets the Postgres tenant GUC.
- **No** refresh token, **no** server-side session store, **no** logout endpoint, **no** token revocation list.

This matches the accepted ADR-001 choice: *“JWT bearer tokens issued by GrantPilot; org membership enforced server-side.”*

---

## 2. Why change is under consideration

Sprint 1 targets a production-oriented identity model for private founder data, documents, and approvals.

**Primary defect of the current browser path:** the access credential is readable by any JavaScript on the application origin (XSS → full account takeover until expiry). Clearing localStorage is not revocation.

Secondary defects: no idle timeout independent of JWT `exp`, no immediate logout, no privilege-change invalidation, no CSRF story (currently unnecessary for pure Bearer headers; required if cookies are introduced).

---

## 3. Options compared

### Option A — Retain JWT bearer + harden only

| Aspect | Assessment |
|--------|------------|
| XSS resistance | **Weak** — token remains JS-visible unless moved out of localStorage |
| Revocation | Requires denylist or short-lived access + refresh store (complexity approaches sessions) |
| CSRF | Not required for Authorization header from non-simple requests if no cookie credential |
| SPA simplicity | High |
| Non-browser clients | Natural fit |
| Migration cost | Low |

Hardening-only (shorter TTL, refresh tokens in HttpOnly cookies, access token still in memory) is possible but often ends as a hybrid that is easy to implement incorrectly (e.g. refresh in localStorage, or dual browser schemes).

### Option B — Opaque server-managed sessions (HttpOnly cookie) [recommended]

| Aspect | Assessment |
|--------|------------|
| XSS resistance | **Stronger** — session secret not exposed to JS; impact of XSS reduced to request-forgery within the browser session (mitigated by CSRF) |
| Revocation | **Immediate** — delete/revoke server row |
| CSRF | **Required** — synchronizer token + Origin allowlist |
| SPA simplicity | Medium — credentials mode, CSRF header, proxy/same-site preferred |
| Non-browser clients | Keep **separate** machine credential path (API token or still JWT) later; not required for Sprint 1 browser |
| Migration cost | Medium–high — schema, auth routes, frontend client, Playwright, many tests |

### Option C — Dual browser systems (JWT localStorage + cookie sessions)

Rejected: doubles attack surface, confuses tests, violates “one canonical browser authentication model.”

---

## 4. Recommendation (pending owner approval)

**Adopt Option B as the single browser authentication model:**

1. **Opaque session** identifier in a cookie:
   - Production name: `__Host-grantpilot_session`
   - `HttpOnly; Secure; SameSite=Lax; Path=/;` (no Domain attribute)
   - Development may use a non-`__Host-` name and `Secure=False` only when `GRANTPILOT_ENV` is development/test
2. **Server table** (e.g. `auth_sessions`) storing only a **hash** of the session secret, plus `user_id`, `organisation_id`, timestamps, `revoked_at`, rotation lineage.
3. **Policies (initial defaults, configurable in Settings):**
   - Idle timeout: 30 minutes
   - Absolute lifetime: 12 hours
   - Logout and privilege/membership loss → immediate revoke
4. **CSRF:** synchronizer token bound to session; `GET /api/v1/auth/csrf`; require token on unsafe methods; validate `Origin` against exact allowlist (no wildcard with credentials).
5. **Deployment preference:** same-origin frontend/API via reverse proxy; if cross-origin, credentialed CORS only for exact trusted origins (already the direction of `GRANTPILOT_CORS_ORIGINS`).
6. **Do not** retain a localStorage JWT fallback for the browser.
7. **API tokens for automation** (if ever needed) are a separate future ADR — out of Sprint 1 scope.

Register/login would set the cookie and stop returning a browser-usable access token in JSON (or return only non-secret profile ids). Existing Bearer-based unit tests would move to cookie (or test helper) clients.

---

## 5. Affected surface (implementation checklist after approval)

### Backend

- New migration: `auth_sessions` (+ optional membership `status` / user `is_active`)
- `app/security.py` / new `app/services/sessions.py`: create, validate, rotate, revoke
- `app/api/auth.py`: login, register, logout, me, csrf; stop issuing browser JWT **or** issue only for non-browser with explicit flag (prefer stop for browser)
- `get_current_context`: resolve session from cookie (primary)
- CSRF + Origin middleware or dependencies on mutating routes
- Settings: cookie flags, timeouts, trusted origins

### Frontend

- Remove `grantpilot_token` localStorage helpers
- `fetch(..., { credentials: "include" })`
- CSRF fetch + header on POST/PUT/PATCH/DELETE
- Session expiry / 401 handling; logout calls API
- Route guards remain UX-only

### Tests

- Backend: session lifecycle, CSRF, Origin, revocation, membership loss
- Playwright: login, refresh retention, logout, **no token in localStorage/sessionStorage**, workflow regression
- Update all Bearer-centric API tests

### Docs

- ADR-001 accepted auth row
- ARCHITECTURE-MAP, SECURITY-REMEDIATION, runbooks, `.env.example`

---

## 6. Compatibility and migration approach

1. Ship schema + session service behind explicit settings only after approval.
2. Single cutover on the feature branch: browser path becomes cookie-only (no dual read of localStorage).
3. Re-issue sessions on login after deploy; old JWTs in localStorage become inert once API stops accepting Bearer for browser routes (optional short dual-accept window is **discouraged** unless owner requires it).
4. CI Playwright and backend suites must pass on the cutover commit.

---

## 7. Security implications summary

| Threat | JWT + localStorage (current) | Opaque HttpOnly session + CSRF (proposed) |
|--------|------------------------------|-------------------------------------------|
| XSS token theft | High | Reduced (no JS-readable session secret) |
| CSRF | N/A (Bearer) | Mitigated by token + Origin |
| Logout | Client-only | Server revoke |
| Stolen credential window | Until JWT exp (up to 24h) | Until idle/absolute or revoke |
| Multi-tab | Shared localStorage | Shared cookie |

---

## 8. What this proposal does **not** authorize

- Merging PR #4 or modifying `main`
- CCAK integration, live SMTP, live billing, automated external submission
- Implementing the migration **before** written owner approval of this document
- Dual competing browser auth systems

---

## 9. Decision request

Project owner: please approve **one** of:

1. **Approve Option B** (opaque HttpOnly sessions + CSRF) as the canonical browser model — proceed to Sprint 1 Phases 2–7.  
2. **Reject Option B; retain JWT** with a written hardening subset (specify: memory-only access token, refresh design, TTL, revocation).  
3. **Defer** session migration; continue other Sprint 1 items that do not depend on cookie cutover (headers, env hardening, RLS verification) only.

Implementation will not cross Gate 1 without explicit approval of (1) or a written alternative under (2).
