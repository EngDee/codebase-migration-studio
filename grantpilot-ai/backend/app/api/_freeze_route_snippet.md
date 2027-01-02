# Freeze route remediation (Stage 2A)

Target behaviour for `POST /applications/{id}/versions`:

1. Acquire application row lock first (`lock_and_load_fingerprint`).
2. Reject incomplete evidence via canonical fingerprint builder (schema v2).
3. Require draft fingerprint match before freeze.
4. Pass `document_ids=None` to domain service (complete saved associations only).
5. Schema rejects non-null `document_ids`.

See `applications_evidence_ops.py` helpers and `application_versions.freeze_application_version`.
