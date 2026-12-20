"""Deterministic evidence-selection fingerprint (Stage 2A R3-B).

Binds a mutable draft/quality assessment to the exact application-scoped
evidence set: sorted document IDs, content hashes, and confirmed fact IDs.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Sequence


def compute_evidence_fingerprint(
    *,
    document_ids: Sequence[str],
    content_hashes: dict[str, str | None],
    fact_ids: Sequence[str],
) -> str:
    """Return hex SHA-256 of a canonical JSON payload.

    document_ids and fact_ids are sorted for order independence.
    Missing content hashes are represented as empty strings.
    """
    docs = sorted({d for d in document_ids if d})
    facts = sorted({f for f in fact_ids if f})
    payload: dict[str, Any] = {
        "v": 1,
        "documents": [
            {
                "id": doc_id,
                "content_hash": (content_hashes.get(doc_id) or "").lower(),
            }
            for doc_id in docs
        ],
        "facts": facts,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def fingerprint_from_draft(draft: dict[str, Any] | None) -> str | None:
    """Extract stored fingerprint from a draft dict, if present."""
    if not isinstance(draft, dict):
        return None
    meta = draft.get("generation_meta")
    if isinstance(meta, dict):
        fp = meta.get("evidence_selection_fingerprint")
        if isinstance(fp, str) and len(fp) == 64:
            return fp.lower()
    fp = draft.get("evidence_selection_fingerprint")
    if isinstance(fp, str) and len(fp) == 64:
        return fp.lower()
    return None
