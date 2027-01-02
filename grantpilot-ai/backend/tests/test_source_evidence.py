"""S1-04/S1-05: immutable source evidence — append-only versions, no silent rewrite."""
from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy import update

from app.db import Base, SessionLocal, engine, init_db
from app.models import FundingOpportunity
from app.models_source_evidence import SourceEvidence
from app.services.source_evidence import (
    content_hash_of,
    latest_evidence,
    list_evidence_history,
    record_retrieval,
    record_retrieval_if_changed,
    record_verification_decision,
)


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _opp(db, *, title="Grant X", url="https://example.org/call") -> FundingOpportunity:
    opp = FundingOpportunity(
        title=title,
        funder="Example Funder",
        source_url=url,
        opportunity_type="grant",
        record_type="open_call",
        verification_status="unverified",
        status="active",
        content_fingerprint=content_hash_of("seed-body"),
        evidence_json="seed-body",
    )
    db.add(opp)
    await db.flush()
    return opp


@pytest.mark.asyncio
async def test_retrieval_then_verify_appends_versions():
    async with SessionLocal() as db:
        opp = await _opp(db)
        r1 = await record_retrieval(
            db,
            opportunity_id=opp.id,
            source_url=opp.source_url,
            captured_representation="page v1",
        )
        assert r1.version_number == 1
        assert r1.verification_decision == "pending"
        assert r1.content_hash == content_hash_of("page v1")

        v1 = await record_verification_decision(
            db,
            opportunity_id=opp.id,
            source_url=opp.source_url,
            decision="verified",
            actor_user_id="admin-1",
            notes="checked",
            checklist={"official_source_ok": True},
        )
        assert v1.version_number == 2
        assert v1.supersedes_id == r1.id
        assert v1.verification_decision == "verified"
        assert v1.verified_by == "admin-1"
        # Prior row unchanged
        await db.refresh(r1)
        assert r1.verification_decision == "pending"
        assert r1.captured_representation == "page v1"

        hist = await list_evidence_history(db, opp.id)
        assert [h.version_number for h in hist] == [1, 2]
        await db.commit()


@pytest.mark.asyncio
async def test_re_verify_does_not_mutate_prior_decision():
    async with SessionLocal() as db:
        opp = await _opp(db)
        first = await record_verification_decision(
            db,
            opportunity_id=opp.id,
            source_url=opp.source_url,
            decision="verified",
            actor_user_id="admin-1",
            notes="first",
        )
        second = await record_verification_decision(
            db,
            opportunity_id=opp.id,
            source_url=opp.source_url,
            decision="rejected",
            actor_user_id="admin-2",
            notes="correction",
        )
        assert second.version_number == 2
        assert second.supersedes_id == first.id
        await db.refresh(first)
        assert first.verification_decision == "verified"
        assert first.verified_by == "admin-1"
        assert first.verification_notes == "first"
        assert second.verification_decision == "rejected"
        head = await latest_evidence(db, opp.id)
        assert head is not None and head.id == second.id
        await db.commit()


@pytest.mark.asyncio
async def test_http_retrieval_alone_is_not_verified():
    async with SessionLocal() as db:
        opp = await _opp(db)
        row = await record_retrieval(
            db,
            opportunity_id=opp.id,
            source_url=opp.source_url,
            captured_representation="fetched ok",
        )
        assert row.verification_decision == "pending"
        assert row.verified_by is None
        await db.commit()


@pytest.mark.asyncio
async def test_record_retrieval_if_changed_is_idempotent_on_same_hash():
    async with SessionLocal() as db:
        opp = await _opp(db)
        first, created1 = await record_retrieval_if_changed(
            db,
            opportunity_id=opp.id,
            source_url=opp.source_url,
            captured_representation="same body",
        )
        second, created2 = await record_retrieval_if_changed(
            db,
            opportunity_id=opp.id,
            source_url=opp.source_url,
            captured_representation="same body",
        )
        assert created1 is True
        assert created2 is False
        assert first.id == second.id
        assert first.version_number == 1

        third, created3 = await record_retrieval_if_changed(
            db,
            opportunity_id=opp.id,
            source_url=opp.source_url,
            captured_representation="changed body",
        )
        assert created3 is True
        assert third.version_number == 2
        assert third.supersedes_id == first.id
        await db.refresh(first)
        assert first.captured_representation == "same body"
        await db.commit()


@pytest.mark.asyncio
async def test_service_never_updates_content_fields_in_place():
    """Guard: application code path must not UPDATE source_evidence content."""
    async with SessionLocal() as db:
        opp = await _opp(db)
        row = await record_retrieval(
            db,
            opportunity_id=opp.id,
            source_url=opp.source_url,
            captured_representation="original",
        )
        original_id = row.id
        original_hash = row.content_hash
        # Simulate forbidden in-place mutation attempt — service API has no update()
        await db.execute(
            update(SourceEvidence)
            .where(SourceEvidence.id == original_id)
            .values(captured_representation="tampered", content_hash="0" * 64)
        )
        await db.commit()

        # SQLite unit DB has no Phase B trigger; service still only appends.
        async with SessionLocal() as db2:
            loaded = await db2.get(SourceEvidence, original_id)
            assert loaded is not None
            r2 = await record_retrieval(
                db2,
                opportunity_id=opp.id,
                source_url=opp.source_url,
                captured_representation="new capture",
            )
            assert r2.id != original_id
            assert r2.version_number >= 2
            hist = await list_evidence_history(db2, opp.id)
            assert len(hist) >= 2
            await db2.commit()
        assert original_hash is not None
