"""Allowlist, extract, and live hunter with mocked HTTP."""
from __future__ import annotations

import pytest
import pytest_asyncio
import httpx
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.discovery.adapters.extract import extract_candidates_from_html
from app.discovery.allowlist import is_url_allowed, load_allowlist
from app.discovery.http_fetch import fetch_allowlisted_url
from app.discovery.hunter import run_grant_hunter
from app.models import FundingOpportunity


@pytest_asyncio.fixture(autouse=True)
async def prepare_db(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_DISCOVERY_LIVE", "true")
    await init_db()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


def test_allowlist_blocks_unknown_host():
    allow = load_allowlist()
    assert is_url_allowed("https://www.grants.gov/search", allow)
    assert not is_url_allowed("https://evil.example/phishing", allow)


def test_extract_funding_links_only():
    html = """
    <html><body>
    <a href="/programs/climate-grant">Climate adaptation grant for SMEs</a>
    <a href="/about">About us</a>
    </body></html>
    """
    items = extract_candidates_from_html(html, "https://www.afdb.org/en")
    assert any("grant" in i.title.lower() for i in items if not i.insufficient_source)


@pytest.mark.asyncio
async def test_fetch_rejects_non_allowlisted():
    res = await fetch_allowlisted_url("https://not-on-list.example/")
    assert res.error == "url_not_allowlisted"


@pytest.mark.asyncio
async def test_live_hunter_with_mock_transport(monkeypatch):
    html = """
    <html><h1 data-funder="Test Funder" data-type="grant">Sample Climate Grant Window</h1>
    <p class="summary">Official programme text for cooperatives.</p>
    <a href="/funding/call-1">Open funding call for green energy</a>
    </html>
    """

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    transport = httpx.MockTransport(handler)

    real_fetch = None
    from app.discovery import http_fetch as hf

    async def mock_fetch(url, **kwargs):
        async with httpx.AsyncClient(transport=transport) as client:
            return await hf.fetch_allowlisted_url(url, client=client, **{k: v for k, v in kwargs.items() if k != "client"})

    monkeypatch.setattr("app.discovery.adapters.network.fetch_allowlisted_url", mock_fetch)

    async with SessionLocal() as db:
        result = await run_grant_hunter(
            db,
            use_fixtures=False,
            live=True,
            region="africa",
            triggered_by="test",
        )
        assert result["status"] == "ok"
        assert result["mode"] == "live"
        assert result.get("scan_run_id")

        rows = (await db.execute(select(FundingOpportunity))).scalars().all()
        assert len(rows) >= 1
        assert all(r.verification_status in ("unverified", "sample") for r in rows)
