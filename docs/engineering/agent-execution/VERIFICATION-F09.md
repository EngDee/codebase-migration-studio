# VERIFICATION-F09 — Live S1–S7 recovery evidence

| Field | Value |
|-------|-------|
| Verified against remote HEAD | `2f5812f87036127d524eb168ef4e6640adaed2cc` |
| Method | Disposable git worktrees under `/tmp/f09-live` |
| Application runtime code modified | **no** |
| main modified | **no** (`333410c07ba4448dc9f254daf4d3c411dcdaebe5`) |
| PR #4 merged | **no** |
| Status after verification | **VERIFIED** |
| ACCEPTED | **no** (owner approval required) |

## Results matrix

| Scenario | Result | Evidence summary |
|----------|--------|------------------|
| S1 uncommitted edit | **PASS** | `M docs/engineering/agent-execution/README.md`; HEAD unchanged; no invented SHA |
| S2 tests then interrupt | **PASS** | Progress dirty; `claimed_verified=false`; e2e classified `not_run` |
| S3 staged before commit | **PASS** | `git diff --cached` showed README; HEAD still baseline |
| S4 local commit not pushed | **PASS** | local `b307432…` ≠ remote `2f5812f…`; `commits_ahead=1` |
| S5 multi-file partial | **PASS** | only `fileA-sim.md` present; B/C absent; not claimed complete |
| S6 repeated restart | **PASS** | CP-S6-A and CP-S6-B both present (append-only) |
| S7 stale ledger | **PASS** | ledger claimed `9db51fb…`; actual `2f5812f…`; decision `trust_git_over_ledger` |

## Critical integrity checks

| Check | Result |
|-------|--------|
| Token exhaustion cannot silent-complete | PASS (status model) |
| No VERIFIED without evidence | PASS (S2) |
| No ACCEPTED without owner | PASS (explicit) |
| Local commit ≠ remote | PASS (S4) |
| No silent overwrite of unrelated work | PASS (isolated worktrees) |
| Incomplete suite not marked passing | PASS (S2) |
| Resume from Git + durable records | PASS (S1–S7) |

## Protocol corrections required

None identified during live runs.

## Final remote tip after this evidence commit

Recorded by push; see branch tip after merge of this file.
