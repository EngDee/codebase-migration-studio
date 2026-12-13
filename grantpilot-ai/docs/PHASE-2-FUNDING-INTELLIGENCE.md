# Phase 2 — Global Funding Intelligence (in progress)

## Operational now

- `funding_sources` registry table + seed SAMPLE sources
- Opportunity enrichment columns (countries, sectors, amounts, evidence, fingerprint)
- Deduplicated ingest from parsed documents
- **Parse success does not set `verification_status=verified`**

## Still simulated / not live

- Live HTTP fetch of government / DFI / UN portals (adapters stubbed via fixtures)
- Human verification queue UI
- Full multi-adapter network for every region

## Rules

1. Only allowlisted hosts may be fetched when live mode is enabled.
2. Evidence JSON must record what was extracted.
3. Verification is a separate explicit step by platform staff.
