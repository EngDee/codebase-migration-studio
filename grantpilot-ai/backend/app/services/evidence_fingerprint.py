"""Deterministic evidence-selection fingerprint (Stage 2A R3-B).

Binds a mutable draft/quality assessment to the exact application-scoped
evidence set. Schema version 2 includes document metadata and fact
provenance so material changes always change the fingerprint.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Mapping, Sequence

_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")

FINGERPRINT_SCHEMA_VERSION = 2


class EvidenceFingerprintError(ValueError):
    """Raised when fingerprint inputs are incomplete or malformed."""


def _require_content_hash(doc_id: str, raw: Any) -> str:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise EvidenceFingerprintError(
            f"Document {doc_id} is missing content_hash; cannot fingerprint evidence"
        )
    if not isinstance(raw, str):
        raise EvidenceFingerprintError(
            f"Document {doc_id} content_hash must be a string"
        )
    h = raw.strip().lower()
    if not _HEX64.match(h):
        raise EvidenceFingerprintError(
            f"Document {doc_id} content_hash is not a valid SHA-256 hex digest"
        )
    return h


def compute_evidence_fingerprint(
    *,
    documents: Sequence[Mapping[str, Any]] | None = None,
    facts: Sequence[Mapping[str, Any]] | None = None,
    # Backward-compatible kwargs used by older call sites
    document_ids: Sequence[str] | None = None,
    content_hashes: Mapping[str, str | None] | None = None,
    fact_ids: Sequence[str] | None = None,
) -> str:
    """Return hex SHA-256 of a canonical JSON payload (schema v2).

    Preferred input: ``documents`` list of dicts with at least
    ``id``, ``content_hash``, and optionally ``filename`` / ``category``;
    ``facts`` list of dicts with ``id``, ``document_id``, ``fact_key``,
    ``fact_value``, and optional confirmation fields.

    Legacy kwargs (document_ids + content_hashes + fact_ids) remain supported
    but still require a valid content_hash for every selected document.
    """
    doc_rows: list[dict[str, Any]] = []
    if documents is not None:
        for d in documents:
            if not isinstance(d, Mapping):
                raise EvidenceFingerprintError("Each document must be a mapping")
            doc_id = str(d.get("id") or d.get("document_id") or "").strip()
            if not doc_id:
                raise EvidenceFingerprintError("Document entry missing id")
            content_hash = _require_content_hash(doc_id, d.get("content_hash"))
            doc_rows.append(
                {
                    "id": doc_id,
                    "content_hash": content_hash,
                    "filename": str(d.get("filename") or ""),
                    "category": str(d.get("category") or d.get("role") or ""),
                }
            )
    elif document_ids is not None:
        hashes = content_hashes or {}
        for doc_id in document_ids:
            if not doc_id:
                continue
            content_hash = _require_content_hash(str(doc_id), hashes.get(str(doc_id)))
            doc_rows.append(
                {
                    "id": str(doc_id),
                    "content_hash": content_hash,
                    "filename": "",
                    "category": "",
                }
            )
    else:
        raise EvidenceFingerprintError("documents or document_ids required")

    # Deduplicate by id, prefer first occurrence, then sort
    by_id: dict[str, dict[str, Any]] = {}
    for row in doc_rows:
        if row["id"] not in by_id:
            by_id[row["id"]] = row
    sorted_docs = [by_id[k] for k in sorted(by_id.keys())]

    fact_rows: list[dict[str, Any]] = []
    if facts is not None:
        for f in facts:
            if not isinstance(f, Mapping):
                raise EvidenceFingerprintError("Each fact must be a mapping")
            fact_id = str(f.get("id") or f.get("fact_id") or f.get("evidence_id") or "").strip()
            if not fact_id:
                raise EvidenceFingerprintError("Fact entry missing id")
            doc_id = str(f.get("document_id") or "").strip()
            if not doc_id:
                raise EvidenceFingerprintError(f"Fact {fact_id} missing document_id")
            fact_rows.append(
                {
                    "id": fact_id,
                    "document_id": doc_id,
                    "fact_key": str(f.get("fact_key") or ""),
                    "fact_value": str(f.get("fact_value") or ""),
                    "status": str(f.get("status") or "confirmed"),
                    "confirmed_by": str(f.get("confirmed_by") or ""),
                    "extractor_version": str(f.get("extractor_version") or ""),
                    "page_ref": str(f.get("page_ref") or ""),
                }
            )
    elif fact_ids is not None:
        for fid in fact_ids:
            if not fid:
                continue
            fact_rows.append(
                {
                    "id": str(fid),
                    "document_id": "",
                    "fact_key": "",
                    "fact_value": "",
                    "status": "confirmed",
                    "confirmed_by": "",
                    "extractor_version": "",
                    "page_ref": "",
                }
            )

    fact_by_id: dict[str, dict[str, Any]] = {}
    for row in fact_rows:
        if row["id"] not in fact_by_id:
            fact_by_id[row["id"]] = row
    sorted_facts = [fact_by_id[k] for k in sorted(fact_by_id.keys())]

    payload: dict[str, Any] = {
        "v": FINGERPRINT_SCHEMA_VERSION,
        "documents": sorted_docs,
        "facts": sorted_facts,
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
        if isinstance(fp, str) and len(fp) == 64 and _HEX64.match(fp):
            return fp.lower()
    fp = draft.get("evidence_selection_fingerprint")
    if isinstance(fp, str) and len(fp) == 64 and _HEX64.match(fp):
        return fp.lower()
    return None
