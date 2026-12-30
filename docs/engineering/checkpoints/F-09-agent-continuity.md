# Checkpoint F-09 — Agent token exhaustion and execution continuity

| Field | Value |
|-------|-------|
| Checkpoint | F-09 |
| Branch | feature/grantpilot-ai-portal |
| Baseline SHA | 9db51fb3d47e2644a6a1556cfc9e867cfa88f149 |
| Implementation SHA (protocol) | 3cc61bf3625534f5072292a3c902629752a0c4e3 |
| Status | IMPLEMENTATION_COMPLETE — owner ACCEPTED pending |

## Problem

AI coding agents can stop mid-task. Without durable ledgers, progress is lost and incomplete work may be misreported as complete.

## Solution

`docs/engineering/agent-execution/` with PROTOCOL, templates, TASK/PROGRESS/RECOVERY for F09, SIMULATIONS, and this checkpoint record.

## Evidence

- `docs/engineering/agent-execution/PROTOCOL.md`
- `docs/engineering/agent-execution/templates/`
- `docs/engineering/agent-execution/TASK-F09.md`
- `docs/engineering/agent-execution/PROGRESS-F09.md`
- `docs/engineering/agent-execution/RECOVERY-F09.md`
- `docs/engineering/agent-execution/SIMULATIONS.md`

## Restrictions observed

- No merge of PR #4
- No change to main
- No force-push
- No application runtime behaviour change

## Gate

VERIFIED requires remote file presence at recorded SHAs plus recovery checklist applied. ACCEPTED requires explicit owner approval. Do not auto-start other checkpoints.
