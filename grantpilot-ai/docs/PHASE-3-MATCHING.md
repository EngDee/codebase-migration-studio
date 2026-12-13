# Phase 3 — Matching (profile fit)

## Endpoint
`GET /api/v1/matches?min_score=0&include_unverified=false`

Ranks active opportunities against the authenticated organisation’s startup profile.

## Scoring signals (deterministic)
- Geography (country / regional tokens)
- Sector token overlap (profile sector vs opportunity sectors/title/summary)
- Verification trust (verified > sample > unverified)
- Soft stage keyword in summary when present

## Non-claims
- Match score is **not** formal eligibility.
- Missing profile fields produce gaps, not invented positives.
- Rejected opportunities score 0.

## Catalog filter
`GET /api/v1/opportunities` defaults to `verified,sample` only so founders do not see the raw verification queue.
