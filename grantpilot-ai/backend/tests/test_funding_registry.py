"""Phase 2: source registry + dedup ingest; never auto-verify."""
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.discovery.ingest import ingest_fixture_document
from app.discovery.registry import ensure_seed_sources, fingerprint_opportunity
from app.models import FundingOpportunity, FundingSource

FIXTURE = Path(__file__).resolve().parents[1] / "app" / "discovery" / "fixtures" / "sample_page.html"


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_seed_sources_and_ingest_unverified():
    async with SessionLocal() as db:
        sources = await ensure_seed_sources(db)
        assert len(sources) >= 2
        await db.commit()

    html = FIXTURE.read_text(encoding="utf-8")
    async with SessionLocal() as db:
        result = await ingest_fixture_document(db, html=html, source_slug="sample-africa-climate")
        await db.commit()
        assert result["status"] == "ok"
        assert result["verification_status"] == "unverified"

        # Dedup on second ingest
        result2 = await ingest_fixture_document(db, html=html, source_slug="sample-africa-climate")
        await db.commit()
        assert result2["created"] == 0
        assert result2["updated"] == 1

        rows = (await db.execute(select(FundingOpportunity))).scalars().all()
        assert len(rows) == 1
        assert rows[0].verification_status == "unverified"
        assert rows[0].content_fingerprint


def test_fingerprint_stable():
    a = fingerprint_opportunity(title=" Climate Call ", source_url="https://X.org/a", funder="X")
    b = fingerprint_opportunity(title="climate call", source_url="https://x.org/a", funder="x")
    assert a == b
