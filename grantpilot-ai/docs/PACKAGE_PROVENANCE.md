# Package provenance (Stage 2A)

## Package-hashed fields (integrity-bound)

Included in `build_package_payload` / `compute_package_hash` (schema_version `1`):

| Field | Notes |
| --- | --- |
| `schema_version` | Fixed package schema identifier |
| `application_id` | Application UUID |
| `organisation_id` | Tenant UUID |
| `version_number` | Monotonic per application |
| `opportunity` | Snapshot via `opportunity_snapshot` (id, title, funder, URLs, amounts, eligibility_text, content_fingerprint, verification_status, countries, sectors, deadlines, status, …) |
| `eligibility` | Full eligibility JSON snapshot |
| `proposal` | Full proposal/draft JSON snapshot |
| `quality` | Full quality JSON snapshot |
| `budget` | Always `null` in Stage 2A |
| `declarations` | Founder declarations at freeze |
| `facts[]` | `fact_id`, `fact_key`, `fact_value`, `document_id`, `content_hash`, `page_ref` |
| `documents[]` | `document_id`, `content_hash`, `filename`, `role` |
| `generator` | mode/agent/generation_meta (includes evidence fingerprint when present) |

Underlying file **bytes** are not embedded; only `content_hash` values are hashed. Byte integrity is verified separately by `verify_evidence_objects`.

## Supplemental informational fields (not package-hashed)

| Field | Notes |
| --- | --- |
| `freeze_note` | Operator note on freeze |
| `created_by` / `frozen_at` / `created_at` | Audit timestamps |
| `excerpt` on version facts | Stored for display; page_ref is hashed |
| Approval token secrets | Never hashed into package |
| Mutable application row fields while pending | Preview uses `frozen.*` only |

## Mutation policy

Any change to a package-hashed field requires a **new freeze** (new version_number + new package_hash). Approval tokens bind to exact `application_version_id` + `package_hash`.
