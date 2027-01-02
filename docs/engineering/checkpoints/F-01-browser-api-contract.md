# F-01 — Browser API environment contract

| Field | Value |
|-------|--------|
| Baseline SHA (API contract) | 8770c022e4a63d1c8e04f9de730debf17b26d2cd |
| API contract implementation | 6eb6df5811cda25e66af9040cfafd91dbd16d9be |
| TypeScript build fix parent | 1c41484f026894499f8088d29e30923f18b6797b |
| TypeScript build fix SHA | (this commit) |
| Closure | **PARTIAL** — production `npm run build` PASS locally; full Playwright + CI on this SHA still required for PASS |

## Problem (build)

`tsc --noEmit` failed on current HEAD:

```
src/resolveApiBase.test.mts(1,20): error TS2307:
Cannot find module 'node:assert/strict' or its corresponding type declarations.
```

Production `tsconfig.json` included all of `src`, so the Node-only unit test entered the browser application compilation scope.

## Correction

Exclude Node/unit test files from production TypeScript compilation:

- `src/**/*.test.mts`
- `src/**/*.test.ts`
- `src/**/*.test.tsx`

Strict compiler options unchanged. The five resolver tests remain and run via `npm run test:api-base` (`node --experimental-strip-types`).

## Local verification (this fix)

```
npx tsc --noEmit          → exit 0
npm run test:api-base     → resolveApiBase: 5 passed, 0 failed
npm run build             → tsc --noEmit && vite build → exit 0
```

## Contract (unchanged)

| Context | Value |
|---------|--------|
| Canonical variable | `VITE_GRANTPILOT_API_URL` |
| CI | `http://127.0.0.1:8000` plus `VITE_GRANTPILOT_STRICT_API=1` |
| Local dev if unset | `http://127.0.0.1:8001` |
| Strict / production without variable | throw; no port guess |

## Outstanding for F-01 PASS

- [ ] GitHub Actions GrantPilot CI green on the fix commit
- [ ] Complete Playwright suite executes (not skipped) on that commit
- [ ] No accidental port-8001 fallback in CI browser runs

F-09 remains CLOSED. F-02+ not started.
