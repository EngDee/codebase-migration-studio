"""Unit tests for canonical package hashing (Stage 2A)."""
from __future__ import annotations

from app.services.package_hash import (
    PACKAGE_SCHEMA_VERSION,
    build_package_payload,
    compute_package_hash,
    content_hash_bytes,
    opportunity_snapshot,
)


def test_content_hash_bytes_stable():
    assert content_hash_bytes(b"hello") == content_hash_bytes(b"hello")
    assert content_hash_bytes(b"hello") != content_hash_bytes(b"world")
    assert len(content_hash_bytes(b"x")) == 64


def test_package_hash_stable_and_order_independent():
    base_kwargs = dict(
        application_id="app-1",
        organisation_id="org-1",
        version_number=1,
        opportunity={"id": "opp-1", "title": "Grant A"},
        eligibility={"score": 0.8},
        proposal={"title": "Draft", "sections": [{"heading": "Intro", "body": "Hi"}]},
        quality={"approved_for_pending": True},
        budget=None,
        declarations={},
        facts=[
            {
                "fact_id": "f2",
                "fact_key": "year_founded",
                "fact_value": "2019",
                "document_id": "d1",
                "content_hash": "abc",
            },
            {
                "fact_id": "f1",
                "fact_key": "registration_number",
                "fact_value": "CPR-1",
                "document_id": "d1",
                "content_hash": "abc",
            },
        ],
        documents=[
            {"document_id": "d2", "content_hash": "def", "filename": "b.pdf", "role": "other"},
            {"document_id": "d1", "content_hash": "abc", "filename": "a.pdf", "role": "registration"},
        ],
        generator={"mode": "deterministic"},
    )
    p1 = build_package_payload(**base_kwargs)
    kwargs2 = dict(base_kwargs)
    kwargs2["facts"] = list(reversed(base_kwargs["facts"]))
    kwargs2["documents"] = list(reversed(base_kwargs["documents"]))
    p2 = build_package_payload(**kwargs2)
    assert compute_package_hash(p1) == compute_package_hash(p2)
    assert p1["schema_version"] == PACKAGE_SCHEMA_VERSION


def test_material_change_changes_hash():
    kwargs = dict(
        application_id="app-1",
        organisation_id="org-1",
        version_number=1,
        opportunity={"id": "opp-1", "title": "Grant A"},
        eligibility=None,
        proposal={"title": "Draft", "sections": [{"heading": "Intro", "body": "Hi"}]},
        quality=None,
        budget=None,
        declarations={},
        facts=[],
        documents=[],
        generator={},
    )
    h1 = compute_package_hash(build_package_payload(**kwargs))
    kwargs["proposal"] = {"title": "Draft", "sections": [{"heading": "Intro", "body": "Changed"}]}
    h2 = compute_package_hash(build_package_payload(**kwargs))
    assert h1 != h2


def test_version_number_affects_hash():
    kwargs = dict(
        application_id="app-1",
        organisation_id="org-1",
        version_number=1,
        opportunity={},
        eligibility=None,
        proposal={"title": "x"},
        quality=None,
        budget=None,
        declarations={},
        facts=[],
        documents=[],
    )
    h1 = compute_package_hash(build_package_payload(**kwargs))
    kwargs["version_number"] = 2
    h2 = compute_package_hash(build_package_payload(**kwargs))
    assert h1 != h2


def test_opportunity_snapshot_keys():
    class Opp:
        id = "o1"
        title = "T"
        funder = "F"
        source_url = None
        opportunity_type = "grant"
        record_type = "other"
        deadline = None
        summary = None
        verification_status = "verified"
        application_url = None
        countries = None
        sectors = None
        currency = None
        amount_min = None
        amount_max = None
        eligibility_text = None
        content_fingerprint = "fp"
        source_id = None
        status = "active"
        last_checked_at = None
        verified_at = None
        published_at = None

    snap = opportunity_snapshot(Opp())
    assert snap["id"] == "o1"
    assert snap["title"] == "T"
    assert snap["verification_status"] == "verified"
    assert snap["content_fingerprint"] == "fp"
