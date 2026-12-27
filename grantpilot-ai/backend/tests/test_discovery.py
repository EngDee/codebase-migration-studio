"""Grant Hunter: allowlist, parsers, fixture upsert — no network."""
import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.db import Base, SessionLocal, engine, init_db
from app.discovery.allowlist import is_url_allowed, load_allowlist
from app.discovery.hunter import run_grant_hunter, stable_opportunity_id
from app.discovery.parser import parse_opportunity_document
from app.models import FundingOpportunity
from app.models_source_evidence import SourceEvidence


@pytest_asyncio.fixture(autouse=True)
async def prepare_db():
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


def test_allowlist_accepts_fixture_host():
    sources = load_allowlist()
    assert is_url_allowed("https://fixtures.grantpilot.local/sample_opportunities.json", sources)
    assert is_url_allowed("https://example.org/sample/coastal", sources)
    assert not is_url_allowed("https://evil.example/phish", sources)


def test_parse_json_fixture():
    from pathlib import Path

    raw = (Path(__file__).resolve().parents[1] / "app/discovery/fixtures/sample_opportunities.json").read_text()
    items = parse_opportunity_document(raw, "https://fixtures.grantpilot.local/sample_opportunities.json")
    assert len(items) == 2
    assert items[0].opportunity_type == "grant"
    assert items[1].opportunity_type == "prize"
    assert items[0].evidence_quotes


def test_parse_html_and_insufficient():
    from pathlib import Path

    base = Path(__file__).resolve().parents[1] / "app/discovery/fixtures"
    html = (base / "sample_page.html").read_text()
    items = parse_opportunity_document(html, "https://fixtures.grantpilot.local/sample_page.html", "text/html")
    assert len(items) == 1
    assert items[0].title.startswith("[SAMPLE]")
    assert items[0].funder
    assert items[0].deadline is not None

    bad = (base / "insufficient.html").read_text()
    weak = parse_opportunity_document(bad, "https://fixtures.grantpilot.local/insufficient.html", "text/html")
    assert weak[0].insufficient_source is True


@pytest.mark.asyncio
async def test_hunter_upserts_from_fixtures():
    async with SessionLocal() as db:
        result = await run_grant_hunter(db, use_fixtures=True)
        assert result["status"] == "ok"
        assert result["created"] >= 2
        assert result["mode"] == "fixtures"

        rows = await db.execute(select(FundingOpportunity))
        opps = list(rows.scalars().all())
        assert len(opps) >= 2
        assert all(o.verification_status in ("sample", "unverified") for o in opps)
        # Idempotent second run
        result2 = await run_grant_hunter(db, use_fixtures=True)
        assert result2["created"] == 0
        assert result2["updated"] >= 2


@pytest.mark.asyncio
async def test_hunter_records_pending_source_evidence():
    """S1-05: fixture discovery appends pending SourceEvidence; never verified."""
    async with SessionLocal() as db:
        result = await run_grant_hunter(db, use_fixtures=True)
        assert result["status"] == "ok"
        assert result["created"] >= 2

        opps = list((await db.execute(select(FundingOpportunity))).scalars().all())
        assert len(opps) >= 2

        evidence_count = await db.scalar(select(func.count()).select_from(SourceEvidence))
        assert evidence_count is not None and evidence_count >= len(opps)

        for opp in opps:
            ev_rows = list(
                (
                    await db.execute(
                        select(SourceEvidence)
                        .where(SourceEvidence.opportunity_id == opp.id)
                        .order_by(SourceEvidence.version_number.asc())
                    )
                )
                .scalars()
                .all()
            )
            assert len(ev_rows) >= 1
            head = ev_rows[-1]
            assert head.verification_decision == "pending"
            assert head.verified_by is None
            assert head.source_url
            assert head.content_hash
            assert opp.verification_status in ("sample", "unverified")

        # Identical rescan must not invent extra pending rows per opportunity.
        before = evidence_count
        await run_grant_hunter(db, use_fixtures=True)
        after = await db.scalar(select(func.count()).select_from(SourceEvidence))
        assert after == before


def test_stable_ids_are_deterministic():
    a = stable_opportunity_id("https://example.org/a", "Title")
    b = stable_opportunity_id("https://example.org/a", "Title")
    c = stable_opportunity_id("https://example.org/a", "Other")
    assert a == b and a != c
