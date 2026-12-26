"""Adapter network — code adapters implement fetch/parse; DB owns activation."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urlparse

from app.discovery.adapters.base import AdapterSource, ScanOutcome
from app.discovery.adapters.portals import parse_by_host, parse_grants_gov_search2_json
from app.discovery.http_fetch import fetch_allowlisted_url
from app.discovery.allowlist import load_allowlist
from app.models import FundingSource

REGIONAL_SOURCES: list[AdapterSource] = [
    AdapterSource(
        slug="grants-gov-api",
        name="US Grants.gov Search2 API (open opportunities)",
        official_url="https://api.grants.gov/v1/api/search2",
        host="api.grants.gov",
        path_prefix="/",
        region="americas",
        country_codes="US",
        categories="federal,grants,open_call",
        access_method="https_post_json",
    ),
    AdapterSource(
        slug="afdb-en",
        name="African Development Bank Project Portfolio",
        official_url="https://www.afdb.org/en/projects-and-operations/project-portfolio/33",
        host="www.afdb.org",
        path_prefix="/",
        region="africa",
        country_codes="ZA,NG,KE,GH,ET",
        categories="development,infrastructure,project_portfolio",
    ),
    AdapterSource(
        slug="grants-gov",
        name="US Grants.gov",
        official_url="https://www.grants.gov/",
        host="www.grants.gov",
        path_prefix="/",
        region="americas",
        country_codes="US",
        categories="federal,grants",
    ),
    AdapterSource(
        slug="usaid",
        name="USAID",
        official_url="https://www.usaid.gov/",
        host="www.usaid.gov",
        path_prefix="/",
        region="americas",
        categories="development,aid",
    ),
    AdapterSource(
        slug="ec-funding-tenders",
        name="European Commission Funding & Tenders",
        official_url="https://ec.europa.eu/info/funding-tenders_en",
        host="ec.europa.eu",
        path_prefix="/",
        region="europe",
        country_codes="EU",
        categories="research,innovation",
    ),
    AdapterSource(
        slug="worldbank",
        name="World Bank",
        official_url="https://www.worldbank.org/",
        host="www.worldbank.org",
        path_prefix="/",
        region="global",
        categories="development,finance",
    ),
]


def sources_for_region(region: str | None = None) -> list[AdapterSource]:
    if not region or region == "all":
        return list(REGIONAL_SOURCES)
    return [s for s in REGIONAL_SOURCES if s.region == region]


async def scan_db_source(
    source: FundingSource,
    *,
    live: bool = True,
    allowlist: list[dict] | None = None,
) -> ScanOutcome:
    """Scan a DB-registered source using the appropriate connector."""
    if not live:
        return ScanOutcome(
            source_slug=source.slug,
            url=source.official_url,
            success=False,
            error="live_disabled",
        )

    sources = allowlist if allowlist is not None else load_allowlist()
    method = (source.access_method or "https_get").lower()

    if method == "https_post_json" or "search2" in (source.official_url or ""):
        # Grants.gov Search2 — open opportunities only
        body = {
            "rows": 25,
            "startRecordNum": 0,
            "oppStatuses": "posted|forecasted",
            "keyword": "",
        }
        fetched = await fetch_allowlisted_url(
            source.official_url,
            allowlist=sources,
            method="POST",
            json_body=body,
        )
        if not fetched.ok:
            return ScanOutcome(
                source_slug=source.slug,
                url=source.official_url,
                success=False,
                error=fetched.error or "fetch_failed",
                http_status=fetched.status_code,
            )
        try:
            payload = json.loads(fetched.body)
        except json.JSONDecodeError:
            return ScanOutcome(
                source_slug=source.slug,
                url=fetched.url,
                success=False,
                error="invalid_json",
                http_status=fetched.status_code,
            )
        items = parse_grants_gov_search2_json(payload)
        usable = [i for i in items if not i.insufficient_source]
        if not usable:
            return ScanOutcome(
                source_slug=source.slug,
                url=fetched.url,
                success=False,
                error="no_structured_opportunities_extracted",
                http_status=fetched.status_code,
                bytes_fetched=len(fetched.body.encode("utf-8", errors="ignore")),
                opportunities=items,
            )
        return ScanOutcome(
            source_slug=source.slug,
            url=fetched.url,
            success=True,
            opportunities=usable,
            http_status=fetched.status_code,
            bytes_fetched=len(fetched.body.encode("utf-8", errors="ignore")),
        )

    fetched = await fetch_allowlisted_url(source.official_url, allowlist=sources)
    if not fetched.ok:
        return ScanOutcome(
            source_slug=source.slug,
            url=source.official_url,
            success=False,
            error=fetched.error or "fetch_failed",
            http_status=fetched.status_code,
        )

    items = parse_by_host(fetched.body, fetched.url or source.official_url)
    # Force portfolio classification for AfDB portfolio pages
    host = (urlparse(fetched.url or source.official_url).hostname or "").lower()
    if "afdb.org" in host and "project-portfolio" in (fetched.url or source.official_url):
        for it in items:
            it.record_type = "project_portfolio"
            if it.opportunity_type == "grant":
                it.opportunity_type = "other"

    usable = [i for i in items if not i.insufficient_source]
    if not usable:
        return ScanOutcome(
            source_slug=source.slug,
            url=fetched.url,
            success=False,
            error="no_structured_opportunities_extracted",
            http_status=fetched.status_code,
            bytes_fetched=len(fetched.body.encode("utf-8", errors="ignore")),
            opportunities=items,
        )

    return ScanOutcome(
        source_slug=source.slug,
        url=fetched.url,
        success=True,
        opportunities=usable,
        http_status=fetched.status_code,
        bytes_fetched=len(fetched.body.encode("utf-8", errors="ignore")),
    )


async def scan_adapter_source(
    source: AdapterSource,
    *,
    live: bool = True,
    allowlist: list[dict] | None = None,
) -> ScanOutcome:
    """Legacy path for tests — wrap AdapterSource as a temporary FundingSource-like scan."""
    pseudo = FundingSource(
        slug=source.slug,
        name=source.name,
        official_url=source.official_url,
        host=source.host,
        path_prefix=source.path_prefix,
        geographic_coverage=source.region,
        access_method=source.access_method,
        enabled=True,
    )
    return await scan_db_source(pseudo, live=live, allowlist=allowlist)
