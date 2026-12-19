"""Canonical package hashing for immutable application versions.

SHA-256 over a fixed-schema JSON object. Attachment bytes are not embedded;
only content hashes are included. Timestamps and token secrets are excluded.
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
from typing import Any


PACKAGE_SCHEMA_VERSION = "1"


def _nfc(value: str) -> str:
    return unicodedata.normalize("NFC", value)


def _normalize(obj: Any) -> Any:
    """Recursively normalize for stable hashing."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, int) and not isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        return format(obj, ".12g")
    if isinstance(obj, str):
        return _nfc(obj)
    if isinstance(obj, dict):
        return {str(k): _normalize(obj[k]) for k in sorted(obj.keys(), key=lambda x: str(x))}
    if isinstance(obj, (list, tuple)):
        return [_normalize(x) for x in obj]
    return _nfc(str(obj))


def canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    normalized = _normalize(payload)
    text = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return text.encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_hash_bytes(data: bytes) -> str:
    """SHA-256 hex of raw file bytes."""
    return sha256_hex(data)


def build_package_payload(
    *,
    application_id: str,
    organisation_id: str,
    version_number: int,
    opportunity: dict[str, Any],
    eligibility: dict[str, Any] | None,
    proposal: dict[str, Any] | None,
    quality: dict[str, Any] | None,
    budget: dict[str, Any] | None,
    declarations: dict[str, Any] | None,
    facts: list[dict[str, Any]],
    documents: list[dict[str, Any]],
    generator: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the hash input object (schema_version + domain fields only)."""
    facts_sorted = sorted(
        facts,
        key=lambda f: (
            str(f.get("fact_key") or ""),
            str(f.get("fact_id") or f.get("id") or ""),
            str(f.get("document_id") or ""),
        ),
    )
    docs_sorted = sorted(
        documents,
        key=lambda d: (str(d.get("document_id") or d.get("id") or ""), str(d.get("role") or "")),
    )
    return {
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "application_id": application_id,
        "organisation_id": organisation_id,
        "version_number": version_number,
        "opportunity": opportunity or {},
        "eligibility": eligibility,
        "proposal": proposal,
        "quality": quality,
        "budget": budget,
        "declarations": declarations or {},
        "facts": [
            {
                "fact_id": f.get("fact_id") or f.get("id"),
                "fact_key": f.get("fact_key"),
                "fact_value": f.get("fact_value"),
                "document_id": f.get("document_id"),
                "content_hash": f.get("content_hash"),
                "page_ref": f.get("page_ref"),
            }
            for f in facts_sorted
        ],
        "documents": [
            {
                "document_id": d.get("document_id") or d.get("id"),
                "content_hash": d.get("content_hash") or "",
                "filename": d.get("filename"),
                "role": d.get("role") or d.get("category") or "other",
            }
            for d in docs_sorted
        ],
        "generator": generator or {},
    }


def compute_package_hash(payload: dict[str, Any]) -> str:
    """Return lowercase hex SHA-256 of canonical package JSON."""
    return sha256_hex(canonical_json_bytes(payload))


def opportunity_snapshot(opp: Any) -> dict[str, Any]:
    """Minimal stable snapshot from a FundingOpportunity ORM row or dict."""
    if opp is None:
        return {}
    if isinstance(opp, dict):
        get = opp.get
    else:
        get = lambda k, default=None: getattr(opp, k, default)  # noqa: E731

    def _iso(dt: Any) -> str | None:
        if dt is None:
            return None
        if hasattr(dt, "isoformat"):
            s = dt.isoformat()
            if s.endswith("+00:00"):
                return s.replace("+00:00", "Z")
            return s
        return str(dt)

    return {
        "id": get("id"),
        "title": get("title"),
        "funder": get("funder"),
        "source_url": get("source_url"),
        "opportunity_type": get("opportunity_type"),
        "record_type": get("record_type"),
        "deadline": _iso(get("deadline")),
        "summary": get("summary"),
        "verification_status": get("verification_status"),
        "application_url": get("application_url"),
        "countries": get("countries"),
        "sectors": get("sectors"),
        "currency": get("currency"),
        "amount_min": get("amount_min"),
        "amount_max": get("amount_max"),
        "eligibility_text": get("eligibility_text"),
        "content_fingerprint": get("content_fingerprint"),
        "source_id": get("source_id"),
        "status": get("status"),
        "last_checked_at": _iso(get("last_checked_at")),
        "verified_at": _iso(get("verified_at")),
        "published_at": _iso(get("published_at")),
    }
