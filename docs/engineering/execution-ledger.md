# GrantPilot execution ledger

Programme status: **A1 PENDING**. PR [#4](https://github.com/EngDee/codebase-migration-studio/pull/4) remains draft and unmerged. No production deploy.

| Checkpoint | Status | Baseline | Result | Decision |
|---|---|---|---|---|
| CP-00 Repository truth | PASS_PENDING_REVIEW | `aece969d` | this commit | Hold before CP-01 |
| CP-01 Permanent source restoration | FAILED | `3a126022` | `67467aa` source, verified at `60fb39d` | Hold. Do not start CP-02 |
| CP-02 Migration consistency | NOT_STARTED | | | Hold |
| CP-03 Trust and security | NOT_STARTED | | | Hold |
| CP-04 Durable scanning | NOT_STARTED | | | Hold |
| CP-05 Resource enforcement | NOT_STARTED | | | Hold |
| CP-06 Discovery | NOT_STARTED | | | Hold |
| CP-07 Matching | NOT_STARTED | | | Hold |
| CP-08 Evidence | NOT_STARTED | | | Hold |
| CP-09 Proposal and budget | NOT_STARTED | | | Hold |
| CP-10 Lifecycle | NOT_STARTED | | | Hold |
| CP-11 Award management | NOT_STARTED | | | Hold |
| CP-12 Adaptive intelligence | NOT_STARTED | | | Hold |
| CP-13 Billing | NOT_STARTED | | | Hold |
| CP-14 Observability | NOT_STARTED | | | Hold |
| CP-15 Performance | NOT_STARTED | | | Hold |
| CP-16 End-to-end acceptance | NOT_STARTED | | | Hold |

## CP-00 evidence

Recorded 2026-12-28 from GitHub API, not from an unpushed local tree.

- Remote branch: `feature/grantpilot-ai-portal`
- Remote HEAD at inspection: `aece969df5bfc133baa12d050d0d6230e9b591cc`
- Parent: `111b1f6f004dc85e98a88faa16d6189178ec62c1`
- PR #4: open, draft, unmerged. Head SHA matched `aece969d`. Base `main` at `333410c07ba4448dc9f254daf4d3c411dcdaebe5`. `mergeable_state=unstable`.
- No merge to `main`. No production deployment recorded by this checkpoint.
- `grantpilot-ai/backend/app/models.py` on remote is 622 bytes and is the zlib offline loader, not expanded static source.
- Compressed modules still on remote: `mz0.py`, `mz0a.py`, `mz0b.py`, `mz1.py`, `mz2.py`, `mz3.py`. Partial module `models_identity.py` also remains.
- Migration file `20261228_0031_trust_resolution_incidents.py` is on the branch (commit `5afe266c`). Rehearsal test expects `20261228_0031` (commit `aece969d`). Workflow and composite FK assertions were not confirmed updated on this remote HEAD.
- Abandoned local commit `1d7a9bd` is not an ancestor of remote HEAD and must not be pushed.
- Local candidate `4847033` was parented on `aece969d` in a previous workspace. That object is not on the remote and is not present in the current sandbox. It is not remote truth.
- Git HTTPS and SSH push from the implementation sandbox failed earlier (`could not read Username`, `Permission denied (publickey)`). GitHub Contents API can publish small files. It has not published the 29 KB expanded `models.py`.

## Stop-the-line

CP-01 gate: canonical readable `models.py` must exist on the remote feature branch before migration, trust, worker, or later checkpoints are accepted.

Accepted historical CI cited in the PR body is for `25ced3f9`, not for current HEAD. It is not current-HEAD evidence.


## CP-01 evidence

- Baseline remote HEAD: `3a1260221c4113a2cd1ec024d320449d6514f0b1`
- Result remote HEAD: `67467aac3ce1097e526e7d1a094f45a12bd6e98d`
- Parent: `3a126022` (ancestor check passed before push)
- Publication: normal `git push` to `origin/feature/grantpilot-ai-portal` (not force)
- Source: recovered `/workspace/artifacts/models_restore.py`
- Remote re-fetch SHA-256: `f6a3f11ff4cb27b2d668803bc109736777e70c58557c6a8415f56876b64746f7`
- Remote size: 29497 bytes
- AST classes: 21. `py_compile` passed. No zlib, urllib, or exec.
- Removed from this commit: `mz0.py`, `mz0a.py`, `mz0b.py`, `mz1.py`, `mz2.py`, `mz3.py`, `models_identity.py`. Re-fetch returned HTTP 404 for each.
- Import: `from app import models` succeeded with SQLAlchemy, Pydantic, and aiosqlite. 22 metadata tables. All 21 classes plus `PostSubmissionIncident` exported. This is a local import check, not CI.
- CI: not executed for `67467aa`.
- Decision: PASS_PENDING_REVIEW. Do not start CP-02 until this review holds. A1 remains PENDING.


## CP-01 final verification (2026-12-29)

Verified remote HEAD `60fb39d58bde48c4d1cef9e2b325e43b127ac550`.
`67467aac3ce1097e526e7d1a094f45a12bd6e98d` is its parent. No later commit changed `models.py`.

Source re-fetch at that HEAD:
- SHA-256 `f6a3f11ff4cb27b2d668803bc109736777e70c58557c6a8415f56876b64746f7`
- 29,497 bytes, 21 classes, `PostSubmissionIncident` import present
- no zlib, urllib, or exec
- mz0, mz0a, mz0b, mz1, mz2, mz3, models_identity absent (HTTP 404)

Local integration at the same tree:
- `py_compile` passed
- Alembic head `20261228_0031`
- `pkgutil` import sweep: 65 imported, 0 failed
- Local pytest excluding PostgreSQL jobs: 307 passed, 1 failed, 3 skipped
- Failure: `tests/test_version_application_binding.py::test_concurrent_decide_only_one_succeeds` returned `['approved', 'rejected']` instead of one success

CI on exact HEAD `60fb39d`, run https://github.com/EngDee/codebase-migration-studio/actions/runs/52314380858 :
- backend: success
- frontend: success
- clamav-eicar: success
- postgres-rls: failure. Step "Populated migration rehearsal (0022 seed then upgrade head through 0030)" failed. Workflow still asserts `20261228_0030` (grantpilot-ci.yml). Later RLS steps skipped because of that failure.
- browser-e2e: failure. Playwright 14 failed, 2 passed (40.8m). Failed specs include browser-security, founder-journey, founder-journey-full, and stale-evidence-load.

Decision: FAILED. Canonical source is preserved. CP-02 is not authorized. A1 remains PENDING.
