"""Unit tests for evidence selection fingerprint (R3-B)."""
from __future__ import annotations

import pytest

from app.services.evidence_fingerprint import (
    EvidenceFingerprintError,
    compute_evidence_fingerprint,
    fingerprint_from_draft,
)


def _doc(id_: str, h: str, filename: str = "a.pdf", category: str = "other") -> dict:
    return {"id": id_, "content_hash": h, "filename": filename, "category": category}


def _fact(
    id_: str,
    document_id: str,
    key: str = "k",
    value: str = "v",
    *,
    confirmed_by: str = "user-1",
    status: str = "confirmed",
) -> dict:
    return {
        "id": id_,
        "document_id": document_id,
        "fact_key": key,
        "fact_value": value,
        "status": status,
        "confirmed_by": confirmed_by,
        "extractor_version": "text-v1",
        "page_ref": "1",
    }


def test_order_independent():
    d1 = _doc("d1", "a" * 64)
    d2 = _doc("d2", "b" * 64)
    f1 = _fact("f1", "d1")
    f2 = _fact("f2", "d2")
    a = compute_evidence_fingerprint(documents=[d1, d2], facts=[f1, f2])
    b = compute_evidence_fingerprint(documents=[d2, d1], facts=[f2, f1])
    assert a == b
    assert len(a) == 64


def test_different_document_hash_changes_fingerprint():
    base = compute_evidence_fingerprint(
        documents=[_doc("d1", "a" * 64)], facts=[]
    )
    other = compute_evidence_fingerprint(
        documents=[_doc("d1", "b" * 64)], facts=[]
    )
    assert base != other


def test_different_fact_value_changes_fingerprint():
    a = compute_evidence_fingerprint(
        documents=[_doc("d1", "a" * 64)],
        facts=[_fact("f1", "d1", value="one")],
    )
    b = compute_evidence_fingerprint(
        documents=[_doc("d1", "a" * 64)],
        facts=[_fact("f1", "d1", value="two")],
    )
    assert a != b


def test_different_fact_provenance_changes_fingerprint():
    a = compute_evidence_fingerprint(
        documents=[_doc("d1", "a" * 64)],
        facts=[_fact("f1", "d1", confirmed_by="user-a")],
    )
    b = compute_evidence_fingerprint(
        documents=[_doc("d1", "a" * 64)],
        facts=[_fact("f1", "d1", confirmed_by="user-b")],
    )
    assert a != b


def test_different_fact_selection_changes_fingerprint():
    docs = [_doc("d1", "a" * 64)]
    a = compute_evidence_fingerprint(documents=docs, facts=[_fact("f1", "d1")])
    b = compute_evidence_fingerprint(
        documents=docs, facts=[_fact("f1", "d1"), _fact("f2", "d1", key="other")]
    )
    assert a != b


def test_missing_content_hash_fails_closed():
    with pytest.raises(EvidenceFingerprintError):
        compute_evidence_fingerprint(
            documents=[{"id": "d1", "content_hash": None, "filename": "x"}],
            facts=[],
        )
    with pytest.raises(EvidenceFingerprintError):
        compute_evidence_fingerprint(
            document_ids=["d1"],
            content_hashes={"d1": ""},
            fact_ids=[],
        )
    with pytest.raises(EvidenceFingerprintError):
        compute_evidence_fingerprint(
            document_ids=["d1"],
            content_hashes={"d1": "not-a-hash"},
            fact_ids=[],
        )


def test_fingerprint_from_draft_reads_generation_meta():
    fp = "c" * 64
    assert fingerprint_from_draft(
        {"generation_meta": {"evidence_selection_fingerprint": fp}}
    ) == fp
    assert fingerprint_from_draft({"evidence_selection_fingerprint": fp}) == fp
    assert fingerprint_from_draft({"generation_meta": {}}) is None
    assert fingerprint_from_draft(None) is None
