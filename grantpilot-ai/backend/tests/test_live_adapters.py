"""Allowlist, extract, and live hunter with mocked HTTP."""
from __future__ import annotations

import json

import pytest
import pytest_asyncio
import httpx
from sqlalchemy import select

from app.db import Base, SessionLocal, engine, init_db
from app.discovery.adapters.extract import extract_candidates_from_html
from app.discovery.allowlist import is_url_allowed, load_allowlist
from app.discovery.http_fetch import fetch_allowlisted_url
from app.discovery.hunter import run_grant_hunter
from app.models import FundingOpportunity, FundingSource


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
    assert is_url_allowed("https://api.grants.gov/v1/api/search2", allow)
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
    """Deterministic mock of Grants.gov Search2 JSON → persisted open_call rows."""
    payload = {
        "errorcode": 0,
        "hitCount": 1,
        "oppHits": [
            {
                "id": "999001",
                "number": "TEST-CLIMATE-2026-01",
                "title": "Sample Climate Grant Window for Cooperatives",
                "agencyName": "Test Federal Agency",
                "agencyCode": "TEST",
                "oppStatus": "posted",
                "openDate": "01012026",
                "closeDate": "12312026",
                "cfdaList": "10.001",
            }
        ],
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        # Accept POST to api.grants.gov and GET fallbacks
        if "api.grants.gov" in str(request.url):
            return httpx.Response(
                200,
                json=payload,
                headers={"content-type": "application/json"},
            )
        html = """
        <html><h1>Sample Climate Grant Window</h1>
        <a href="/funding/call-1">Open funding call for green energy</a>
        </html>
        """
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    transport = httpx.MockTransport(handler)

    from app.discovery import http_fetch as hf

    async def mock_fetch(url, **kwargs):
        kwargs = dict(kwargs)
        kwargs.pop("client", None)
        # Skip DNS in unit test; still enforce allowlist
        kwargs["skip_dns_check"] = True
        async with httpx.AsyncClient(transport=transport) as client:
            return await hf.fetch_allowlisted_url(url, client=client, **kwargs)

    monkeypatch.setattr("app.discovery.adapters.network.fetch_allowlisted_url", mock_fetch)

    async with SessionLocal() as db:
        result = await run_grant_hunter(
            db,
            use_fixtures=False,
            live=True,
            region="americas",
            triggered_by="test",
        )

        # Diagnostic on failure
        detail = result.get("detail") or []
        diag = {
            "status": result.get("status"),
            "sources_ok": result.get("sources_ok"),
            "sources_failed": result.get("sources_failed"),
            "errors": result.get("errors"),
            "detail": detail,
        }

        assert result["status"] in ("ok", "partial"), diag
        assert result["mode"] == "live"
        assert result.get("scan_run_id"), diag
        assert result.get("sources_ok", 0) >= 1, diag

        rows = (await db.execute(select(FundingOpportunity))).scalars().all()
        assert len(rows) >= 1, diag
        assert all(r.verification_status in ("unverified", "sample") for r in rows)
        # At least one open_call from Grants.gov mock
        assert any(getattr(r, "record_type", None) == "open_call" for r in rows), [
            (r.title, getattr(r, "record_type", None)) for r in rows
        ]


@pytest.mark.asyncio
async def test_disabled_source_not_scanned(monkeypatch):
    monkeypatch.setenv("GRANTPILOT_DISCOVERY_LIVE", "true")

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"oppHits": []}, headers={"content-type": "application/json"})

    transport = httpx.MockTransport(handler)
    from app.discovery import http_fetch as hf

    async def mock_fetch(url, **kwargs):
        kwargs = dict(kwargs)
        kwargs.pop("client", None)
        kwargs["skip_dns_check"] = True
        async with httpx.AsyncClient(transport=transport) as client:
            return await hf.fetch_allowlisted_url(url, client=client, **kwargs)

    monkeypatch.setattr("app.discovery.adapters.network.fetch_allowlisted_url", mock_fetch)

    async with SessionLocal() as db:
        # Seed then disable grants-gov-api
        from app.discovery.registry import ensure_seed_sources, sync_network_sources

        await ensure_seed_sources(db)
        await sync_network_sources(db)
        row = (
            await db.execute(select(FundingSource).where(FundingSource.slug == "grants-gov-api"))
        ).scalar_one_or_none()
        if row:
            row.enabled = False
            await db.commit()

        result = await run_grant_hunter(
            db, use_fixtures=False, live=True, region="americas", triggered_by="test"
        )
        scanned = [d.get("source") for d in (result.get("detail") or [])]
        assert "grants-gov-api" not in scanned
