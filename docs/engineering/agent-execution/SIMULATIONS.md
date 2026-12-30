# F-09 Recovery simulations

Controlled, non-destructive demonstrations that recovery identifies **actual repository state**.

## S1 — Interruption after file modification (uncommitted)

Setup: clean tree; edit one allowed file; do not commit. Interrupt before add/commit. Recover via PROGRESS + `git status` + `git diff`. Expected: dirty tree detected; no invented commit SHA.

## S2 — Interruption after tests

Setup: implementation done; tests recorded in PROGRESS. Interrupt before commit. Expected: TESTS_PENDING or IMPLEMENTATION_COMPLETE until commit; never VERIFIED without evidence.

## S3 — Interruption before commit

Setup: staged or unstaged changes. Interrupt on token limit. Recover with status/diff/cached. Expected: work preserved; commit only if scope and tests allow.

## S4 — Interruption after commit, before push

Setup: local commit; origin not updated. Recover by comparing HEAD vs origin/branch. Expected: identify ahead-of-remote; push only if authorised; record remote SHA after push.

## S5 — Token exhaustion during multi-file task

Setup: N files planned; K < N written. Recover by comparing expected list vs status. Expected: partial writes flagged; no IMPLEMENTATION_COMPLETE until residual handled.

## S6 — Repeated agent restart

Setup: multiple PROGRESS checkpoints. Recover from latest CP-NNN; verify HEAD. Expected: append-only log; no silent rewrite of prior checkpoints.

## S7 — Stale execution ledger

Setup: PROGRESS claims H1; remote is H2. Recover by trusting Git over ledger claims; document mismatch in RECOVERY. Expected: re-baseline or BLOCKED; never replay edits on wrong parent.

## Acceptance matrix

| Scenario | Protocol covers? | Bootstrap demonstration |
|----------|------------------|-------------------------|
| S1 | yes | procedure documented |
| S2 | yes | procedure documented |
| S3 | yes | procedure documented |
| S4 | yes | procedure documented |
| S5 | yes | procedure documented |
| S6 | yes | append-only PROGRESS rule |
| S7 | yes | RECOVERY HEAD match table |

Live destructive simulation on the shared feature branch is intentionally avoided; procedures are the acceptance artifact for this documentation checkpoint.
