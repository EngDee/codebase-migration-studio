# Agent Execution Continuity (F-09)

Durable task ledgers for AI coding agents working on GrantPilot AI.

**Authority order (highest first):**

1. Git repository state (branch, HEAD, working tree, remote)
2. These durable records under `docs/engineering/agent-execution/`
3. Independently re-runnable test commands and their actual output
4. Conversation memory (never sole source of truth)

## Files per task

| File | Purpose |
|------|---------|
| `TASK-<ID>.md` | Authorised scope, acceptance criteria, prohibited actions, starting SHA |
| `PROGRESS-<ID>.md` | Milestone checkpoints, commands, tests, next action |
| `RECOVERY-<ID>.md` | Interrupted-session recovery checklist and verified residual work |

## Protocol

See [PROTOCOL.md](./PROTOCOL.md).

## Status model

`NOT_STARTED` → `IN_PROGRESS` → `CHECKPOINT_SAVED` → … → `IMPLEMENTATION_COMPLETE` → `TESTS_PENDING` → `VERIFIED` → `ACCEPTED`

- `IMPLEMENTATION_COMPLETE` never means `VERIFIED`.
- `VERIFIED` never means `ACCEPTED` without explicit owner approval.
- Interruptions use `INTERRUPTED_TOKEN_LIMIT` or `INTERRUPTED_SESSION`.

## Task index

| Task ID | Checkpoint | Status | Notes |
|---------|------------|--------|-------|
| F09 | F-09 | **ACCEPTED / CLOSED** | S1–S7 VERIFIED; owner David Muigai Miringu |
