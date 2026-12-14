"""Multi-region adapter network — official portal registry + scan orchestration."""
from __future__ import annotations

from app.discovery.adapters.base import AdapterSource, ScanOutcome
from app.discovery.adapters.portals import parse_by_host
from app.discovery.http_fetch import fetch_allowlisted_url
from app.discovery.allowlist import load_allowlist, sources_from_funding_rows

REGIONAL_SOURCES: list[AdapterSource] = [
    AdapterSource(
        slug="afdb-en",
        name="African Development Bank",
        # Projects & Operations listing — not the corporate homepage alone
        official_url="https://www.afdb.org/en/projects-and-operations",
        host="www.afdb.org",
        path_prefix="/",
        region="africa",
        country_codes="ZA,NG,KE,GH,ET",
        categories="development,infrastructure",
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
        slug="innovation-canada",
        name="Innovation, Science and Economic Development Canada",
        official_url="https://innovation.ised-isde.canada.ca/",
        host="innovation.ised-isde.canada.ca",
        path_prefix="/",
        region="americas",
        country_codes="CA",
        categories="innovation",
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
        slug="gov-uk",
        name="GOV.UK",
        official_url="https://www.gov.uk/",
        host="www.gov.uk",
        path_prefix="/",
        region="europe",
        country_codes="GB",
        categories="government",
    ),
    AdapterSource(
        slug="giz",
        name="GIZ",
        official_url="https://www.giz.de/en/html/index.html",
        host="www.giz.de",
        path_prefix="/",
        region="europe",
        country_codes="DE",
        categories="development",
    ),
    AdapterSource(
        slug="adb",
        name="Asian Development Bank",
        official_url="https://www.adb.org/",
        host="www.adb.org",
        path_prefix="/",
        region="asia",
        categories="development,finance",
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
    AdapterSource(
        slug="undp",
        name="United Nations Development Programme",
        official_url="https://www.undp.org/",
        host="www.undp.org",
        path_prefix="/",
        region="global",
        categories="development,un",
    ),
    AdapterSource(
        slug="unido",
        name="UNIDO",
        official_url="https://www.unido.org/",
        host="www.unido.org",
        path_prefix="/",
        region="global",
        categories="industry,un",
    ),
    AdapterSource(
        slug="ifc",
        name="International Finance Corporation",
        official_url="https://www.ifc.org/",
        host="www.ifc.org",
        path_prefix="/",
        region="global",
        categories="private-sector,dfi",
    ),
]


def sources_for_region(region: str | None = None) -> list[AdapterSource]:
    if not region or region == "all":
        return list(REGIONAL_SOURCES)
    return [s for s in REGIONAL_SOURCES if s.region == region]


async def scan_adapter_source(
    source: AdapterSource,
    *,
    live: bool = True,
    allowlist: list[dict] | None = None,
) -> ScanOutcome:
    if not live:
        return ScanOutcome(
            source_slug=source.slug,
            url=source.official_url,
            success=False,
            error="live_disabled",
        )

    sources = allowlist if allowlist is not None else load_allowlist()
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
    usable = [i for i in items if not i.insufficient_source]
    # Homepage-only success without extractable opportunities is a soft failure for health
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
