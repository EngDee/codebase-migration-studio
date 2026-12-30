# TASK-F09

| Field | Value |
|-------|-------|
| Task ID | F09 |
| Checkpoint ID | F-09 |
| Status | IMPLEMENTATION_COMPLETE |
| Created | 2026-12-30T11:56:00Z |
| Updated | 2026-12-30T12:10:00Z |

## Objective

Implement a durable execution-continuity protocol so AI coding agents can recover from token exhaustion, disconnects, timeouts, and crashes without falsely reporting incomplete work as complete.

## Authorised scope

- In scope:
  - Documentation under `docs/engineering/agent-execution/`
  - Templates, protocol, task/progress/recovery records for F-09
  - Controlled recovery simulation descriptions and acceptance checklist
- Out of scope:
  - Application runtime behaviour changes
  - F-01 through F-08 product checkpoints
  - Merging, deploying, or modifying `main`

## Starting state

| Field | Value |
|-------|-------|
| Repository | EngDee/codebase-migration-studio |
| Branch | feature/grantpilot-ai-portal |
| Starting SHA | 9db51fb3d47e2644a6a1556cfc9e867cfa88f149 |
| Working tree | assumed clean at remote HEAD (agent session has no local clone by default) |
| Remote HEAD (start) | 9db51fb3d47e2644a6a1556cfc9e867cfa88f149 |
| PR | #4 open, draft, unmerged |

## Implementation SHAs

| Commit | Message |
|--------|---------|
| 3cc61bf3625534f5072292a3c902629752a0c4e3 | protocol, README, templates |
| (this commit) | task ledgers, simulations, checkpoint |

## Files expected to change

- `docs/engineering/agent-execution/*`
- `docs/engineering/checkpoints/F-09-agent-continuity.md`

## Acceptance criteria

- [x] Protocol documents the mandatory ledger, progress checkpoints, token exhaustion, recovery, state model, file integrity, and safe commit policy
- [x] Templates exist for TASK / PROGRESS / RECOVERY
- [x] F-09 itself is tracked with TASK/PROGRESS/RECOVERY records
- [x] Simulation matrix covers the seven required interruption scenarios
- [x] No application code behaviour changed by this checkpoint
- [x] main unchanged; PR #4 not merged; no force-push
- [ ] Owner ACCEPTED (requires explicit approval)

## Required tests

- Manual: recovery checklist applied against branch HEAD after push
- Simulation walkthrough documented in SIMULATIONS.md
- Verify remote tree contains agent-execution files after commit

## Prohibited actions

- Do not merge PR #4
- Do not modify main
- Do not force-push
- Do not deploy
- Do not enable live billing or external submissions
- Do not delete uncommitted user work
- Do not reconstruct critical application source from summaries

## Status history

| When | Status | Note |
|------|--------|------|
| 2026-12-30T11:56:00Z | NOT_STARTED | Spec received |
| 2026-12-30T12:00:00Z | IN_PROGRESS | Protocol and templates authored |
| 2026-12-30T12:05:00Z | CHECKPOINT_SAVED | First push 3cc61bf |
| 2026-12-30T12:10:00Z | IMPLEMENTATION_COMPLETE | Ledgers + simulations + checkpoint doc |
