"""Unit tests for canonical application package hashing."""
from __future__ import annotations

from app.services.package_hash import (
    build_package_payload,
    compute_package_hash,
    content_hash_bytes,
    opportunity_snapshot,
)


def _base_kwargs(**overrides):
    base = dict(
        application_id="app-1",
        organisation_id="org-1",
        version_number=1,
        opportunity={"id": "opp-1", "title": "Grant A", "funder": "Funder"},
        eligibility={"score": 0.9, "status": "eligible"},
        proposal={"title": "Draft", "sections": [{"heading": "H", "body": "B"}]},
        quality={"approved_for_pending": True},
        budget=None,
        declarations={"truthful": True},
        facts=[
            {
                "fact_id": "f1",
                "fact_key": "registration_number",
                "fact_value": "REG-1",
                "document_id": "d1",
                "content_hash": "aaa",
                "page_ref": "1",
            }
        ],
        documents=[
            {
                "document_id": "d1",
                "content_hash": "bbb",
                "filename": "reg.pdf",
                "role": "registration",
            }
        ],
        generator={"mode": "deterministic"},
    )
    base.update(overrides)
    return base


def test_hash_stable_across_calls():
    payload = build_package_payload(**_base_kwargs())
    h1 = compute_package_hash(payload)
    h2 = compute_package_hash(payload)
    assert h1 == h2
    assert len(h1) == 64


def test_hash_order_independent_for_facts_and_docs():
    kwargs = _base_kwargs(
        facts=[
            {
                "fact_id": "f2",
                "fact_key": "year_founded",
                "fact_value": "2019",
                "document_id": "d2",
                "content_hash": "ccc",
            },
            {
                "fact_id": "f1",
                "fact_key": "registration_number",
                "fact_value": "REG-1",
                "document_id": "d1",
                "content_hash": "aaa",
            },
        ],
        documents=[
            {"document_id": "d2", "content_hash": "ddd", "filename": "b.pdf", "role": "other"},
            {"document_id": "d1", "content_hash": "bbb", "filename": "a.pdf", "role": "registration"},
        ],
    )
    p1 = build_package_payload(**kwargs)
    # reverse order input should still canonicalize the same
    kwargs2 = _base_kwargs(
        facts=list(reversed(kwargs["facts"])),
        documents=list(reversed(kwargs["documents"])),
    )
    p2 = build_package_payload(**kwargs2)
    assert compute_package_hash(p1) == compute_package_hash(p2)


def test_material_change_alters_hash():
    p1 = build_package_payload(**_base_kwargs())
    p2 = build_package_payload(**_base_kwargs(proposal={"title": "Draft CHANGED", "sections": []}))
    assert compute_package_hash(p1) != compute_package_hash(p2)


def test_document_content_hash_change_alters_package_hash():
    p1 = build_package_payload(**_base_kwargs())
    p2 = build_package_payload(
        **_base_kwargs(
            documents=[
                {
                    "document_id": "d1",
                    "content_hash": "DIFFERENT",
                    "filename": "reg.pdf",
                    "role": "registration",
                }
            ]
        )
    )
    assert compute_package_hash(p1) != compute_package_hash(p2)


def test_content_hash_bytes_sha256():
    assert content_hash_bytes(b"hello") == (
        "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
    )


def test_opportunity_snapshot_stable_fields():
    class Opp:
        id = "o1"
        title = "T"
        funder = "F"
        source_url = None
        opportunity_type = "grant"
        record_type = "other"
        deadline = None
        summary = "S"
        verification_status = "verified"
        application_url = None
        countries = "KE"
        sectors = "tech"
        currency = "USD"
        amount_min = 1000
        amount_max = 5000
        eligibility_text = "el"
        content_fingerprint = "fp"
        source_id = None
        status = "active"
        last_checked_at = None
        verified_at = None
        published_at = None

    snap = opportunity_snapshot(Opp())
    assert snap["id"] == "o1"
    assert snap["title"] == "T"
    assert "random" not in snap
