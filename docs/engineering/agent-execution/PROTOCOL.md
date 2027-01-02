# F-09 — AI Coding Agent Token Exhaustion, Session Recovery and Execution Continuity

## Mission

Keep GrantPilot development recoverable when an AI coding agent hits a token limit, loses context, disconnects, times out, crashes, or stops mid-task.

Token exhaustion must never cause an incomplete task to be reported as complete.

## 1. Mandatory execution ledger

Before any implementation work, create or update `TASK-<ID>.md` with:

- Task ID and Checkpoint ID
- Task objective
- Authorised scope
- Starting repository SHA and branch
- Working-tree status at start
- Files expected to change
- Acceptance criteria
- Required tests
- Prohibited actions
- Current execution status

Update the same file whenever status changes.

## 2. Mandatory progress checkpoints

After each meaningful milestone, append to `PROGRESS-<ID>.md`:

- Files inspected / modified
- Changes completed and still outstanding
- Commands executed (exact)
- Tests passed / failed / not yet run
- Current branch and HEAD
- Uncommitted changes summary
- Outstanding blockers
- Exact next action

Do not rely on conversation memory as the only progress record.

## 3. Token exhaustion protocol

When approaching a limit:

1. Stop starting new implementation work.
2. Finish or safely abort the current atomic operation.
3. Write a progress checkpoint.
4. Preserve all working-tree changes (do not discard).
5. Record test results accurately (never invent pass counts).
6. Note any incomplete or partial write.
7. Flag potentially corrupted files for re-verification.
8. Record the exact next action for the next agent.

Never automatically commit, push, merge, or deploy because the session is ending.

## 4. Interrupted-session recovery

On a new agent session:

1. Read `TASK-<ID>.md`, `PROGRESS-<ID>.md`, and any `RECOVERY-<ID>.md`.
2. Inspect actual Git branch, local HEAD, remote HEAD.
3. Run `git status` and review diffs.
4. Verify the latest commit message and SHA.
5. Diff recorded progress against actual files.
6. Re-run relevant tests where necessary.
7. Reconstruct remaining work from repository truth, not prior claims.
8. Write an updated `RECOVERY-<ID>.md` before continuing implementation.

Do not trust a previous agent's completion report without independent verification.

## 5. Task state model

| Status | Meaning |
|--------|---------|
| NOT_STARTED | Ledger created; no work begun |
| IN_PROGRESS | Active implementation |
| CHECKPOINT_SAVED | Durable progress written; safe pause |
| INTERRUPTED_TOKEN_LIMIT | Stopped due to token/context limit |
| INTERRUPTED_SESSION | Stopped due to disconnect/crash/timeout |
| BLOCKED | Cannot proceed without external decision |
| IMPLEMENTATION_COMPLETE | Code changes done; tests not fully proven |
| TESTS_PENDING | Implementation done; tests still required |
| VERIFICATION_FAILED | Tests or checks failed |
| VERIFIED | Required tests passed with recorded evidence |
| ACCEPTED | Owner explicitly accepted the checkpoint |

Rules:

- `IMPLEMENTATION_COMPLETE` ≠ `VERIFIED`
- `VERIFIED` ≠ `ACCEPTED` without owner approval

## 6. File integrity

For every modified file:

- Record path and Git diff (or hash)
- Preserve existing user changes
- Avoid partial/truncated writes
- Validate syntax where applicable
- Run relevant tests
- Record final state

Never reconstruct critical source from summaries or partial excerpts. Git history and verified blobs are the recovery authority.

## 7. Safe commit policy

A commit is allowed only when:

- Authorised scope is respected
- Changes have been reviewed against the task
- Relevant tests have been executed (or explicitly deferred with status `TESTS_PENDING`)
- Commit message identifies the task/checkpoint
- Resulting SHA is recorded in the ledger

If tests remain incomplete, do not mark the checkpoint VERIFIED or ACCEPTED.

Never force-push or rewrite shared history.

## 8. Durable execution records location

```
docs/engineering/agent-execution/
  README.md
  PROTOCOL.md
  templates/
    TASK-TEMPLATE.md
    PROGRESS-TEMPLATE.md
    RECOVERY-TEMPLATE.md
  TASK-<ID>.md
  PROGRESS-<ID>.md
  RECOVERY-<ID>.md
```

Records must be sufficient for a different coding agent to resume without the prior conversation.

## 9. Recovery acceptance simulations

Demonstrate recovery for:

1. Interruption after file modification (uncommitted)
2. Interruption after tests
3. Interruption before commit
4. Interruption after commit, before push
5. Token exhaustion during multi-file work
6. Repeated agent restart
7. Stale execution ledger vs actual Git state

Recovery must identify actual repository state rather than replaying prior instructions blindly.

## 10. Restrictions

This protocol and F-09 work must not:

- Modify production application behaviour unless the authorised task requires it
- Change `main`
- Merge PR #4
- Deploy
- Enable live billing
- Perform external funder submissions
- Delete uncommitted user work
- Auto-resume high-risk operations without verifying state

## 11. Acceptance criteria for F-09

PASS only when:

- [ ] Progress survives session interruption (ledger files committed or explicitly preserved)
- [ ] Next agent can reconstruct exact task state from ledger + Git
- [ ] Uncommitted work is preserved and detected
- [ ] Partial operations are identified
- [ ] Tests are never falsely reported as passed
- [ ] Commit and remote states are independently verified
- [ ] Recovery can resume safely
- [ ] Every interruption is auditable via PROGRESS/RECOVERY records
