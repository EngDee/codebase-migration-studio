# F-01 — Browser API environment contract

| Field | Value |
|-------|--------|
| Baseline SHA | 8770c022e4a63d1c8e04f9de730debf17b26d2cd |
| Implementation SHA | 6eb6df5811cda25e66af9040cfafd91dbd16d9be |
| Closure | **FAIL** (source corrected; full Playwright suite not executed on the corrected commit) |

## Problem

`grantpilot-ai/src/api.ts` read `VITE_GRANTPILOT_API_URL` and otherwise used `http://localhost:8001`.
CI job `browser-e2e` starts uvicorn on port **8000** and exported `VITE_API_BASE`, which the client never reads.
Playwright specs repeated the 8001 fallback.

## Root cause

Two names and two ports. The browser always missed the CI API.

## Files inspected

- grantpilot-ai/src/api.ts
- grantpilot-ai/src/vite-env.d.ts
- grantpilot-ai/vite.config.ts
- grantpilot-ai/playwright.config.ts
- grantpilot-ai/package.json
- grantpilot-ai/e2e/*.spec.ts
- grantpilot-ai/docker-compose.yml (local API remains port 8001)
- .github/workflows/grantpilot-ci.yml

## Files changed

- grantpilot-ai/src/resolveApiBase.ts (new)
- grantpilot-ai/src/resolveApiBase.test.mts (new)
- grantpilot-ai/src/api.ts
- grantpilot-ai/src/vite-env.d.ts
- grantpilot-ai/e2e/apiBase.ts (new)
- grantpilot-ai/e2e/founder-journey.spec.ts
- grantpilot-ai/e2e/founder-journey-full.spec.ts
- grantpilot-ai/e2e/browser-security.spec.ts
- grantpilot-ai/e2e/stale-evidence-load.spec.ts
- grantpilot-ai/package.json
- .github/workflows/grantpilot-ci.yml

## Contract

| Context | Value |
|---------|--------|
| Canonical variable | `VITE_GRANTPILOT_API_URL` |
| CI | `http://127.0.0.1:8000` plus `VITE_GRANTPILOT_STRICT_API=1` |
| Local dev if unset | `http://127.0.0.1:8001` (docker-compose / RUNBOOK-LOCAL) |
| Production or strict without the variable | throw; no port guess |
| Removed | `VITE_API_BASE` |

## Tests run

```
node --experimental-strip-types src/resolveApiBase.test.mts
resolveApiBase: 5 passed, 0 failed
```

Playwright: **NOT_RUN** (no browser/backend matrix executed here).
CI on the corrected commit: **NOT_RUN** until this commit is pushed and Actions finishes.

## Security

No secrets added to Vite env. CSRF and cookie session client behaviour unchanged. Only the base URL resolver changed.

## Outstanding

F-01 stays FAIL until Playwright on the implementation SHA reports the existing browser suite passing, with requests aimed at port 8000.
