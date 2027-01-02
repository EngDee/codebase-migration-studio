"""Per-portal structured parsers — extract only explicit evidence, never invent."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html import unescape
from urllib.parse import urljoin, urlparse

from app.discovery.adapters.extract import clean_text, extract_candidates_from_html
from app.discovery.schemas import ExtractedOpportunity

JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)
META_RE = re.compile(
    r'<meta[^>]+(?:property|name)=["\']([^"\']+)["\'][^>]+content=["\']([^"\']*)["\']',
    re.I,
)
META_RE_2 = re.compile(
    r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']([^"\']+)["\']',
    re.I,
)

SKIP_JSON_LD_TYPES = {
    "organization",
    "governmentorganization",
    "corporation",
    "person",
    "website",
}

# Only currently-open posted opportunities are open_call.
# forecasted / closed / unknown are never open_call.
OPEN_CALL_STATUSES = frozenset({"posted"})
FORECAST_STATUSES = frozenset({"forecasted", "forecast"})
CLOSED_STATUSES = frozenset({"closed", "archived", "cancelled", "canceled"})


def _parse_grants_date(value: str | None) -> datetime | None:
    if not value or not str(value).strip():
        return None
    raw = str(value).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m%d%Y", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(raw[:19] if "T" in raw else raw, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None


def _grants_record_type(status: str) -> str:
    status = (status or "").strip().lower()
    if status in OPEN_CALL_STATUSES:
        return "open_call"
    if status in FORECAST_STATUSES:
        return "funding_programme"  # not yet open
    if status in CLOSED_STATUSES:
        return "other"
    # Unknown / empty status — never treat as open call
    return "other"


def parse_grants_gov_search2_json(payload: dict) -> list[ExtractedOpportunity]:
    """Parse official Grants.gov Search2 JSON.

    Response shape: { errorcode, data: { hitCount, oppHits: [...] } }

    Semantics:
    - Only oppStatus=posted → open_call
    - forecasted / closed / unknown → not open_call
    - countries always US (never invent international eligibility)
    - application route = official grants.gov detail URL
    """
    out: list[ExtractedOpportunity] = []
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    hits = data.get("oppHits") or payload.get("oppHits") or []
    if not isinstance(hits, list):
        return out

    for hit in hits[:25]:
        if not isinstance(hit, dict):
            continue
        title = unescape((hit.get("title") or hit.get("opportunityTitle") or "").strip())
        if len(title) < 5:
            continue
        number = hit.get("number") or hit.get("opportunityNumber")
        opp_id = hit.get("id") or number
        source_url = f"https://www.grants.gov/search-results-detail/{opp_id}"

        agency = hit.get("agencyName") or hit.get("agency") or hit.get("agencyCode")
        status_raw = hit.get("oppStatus") or hit.get("status") or ""
        status = str(status_raw).lower().strip()
        record_type = _grants_record_type(status)

        deadline = _parse_grants_date(hit.get("closeDate") or hit.get("closingDate"))
        published = _parse_grants_date(hit.get("openDate") or hit.get("openingDate"))

        cfda = hit.get("cfdaList") or hit.get("alnist") or hit.get("cfda")
        summary_bits = []
        if number:
            summary_bits.append(f"Opportunity number: {number}.")
        if status:
            summary_bits.append(f"Status: {status}.")
        else:
            summary_bits.append("Status: unknown (not classified as open_call).")
        if cfda:
            summary_bits.append(f"CFDA/ALN: {cfda}.")
        summary_bits.append(
            "Geography: United States federal opportunity (US applicants). "
            "Do not assume eligibility for Kenyan or other international applicants."
        )

        evidence = [title[:300]]
        if number:
            evidence.append(str(number)[:100])
        if agency:
            evidence.append(str(agency)[:100])
        if status:
            evidence.append(f"oppStatus={status}")
        if hit.get("closeDate") or hit.get("closingDate"):
            evidence.append(f"closeDate={hit.get('closeDate') or hit.get('closingDate')}")

        elig = (
            "US federal grant opportunity listed on Grants.gov. "
            "Eligibility is determined by the official notice; "
            "international/Kenyan eligibility is not implied by presence on Grants.gov."
        )

        out.append(
            ExtractedOpportunity(
                title=title[:500],
                funder=str(agency)[:255] if agency else "U.S. Government (Grants.gov)",
                source_url=source_url[:1000],
                application_url=source_url[:1000],
                opportunity_type="grant",
                record_type=record_type,  # type: ignore[arg-type]
                deadline=deadline,
                published_at=published,
                countries="US",
                eligibility_text=elig,
                summary=" ".join(summary_bits)[:2000] or None,
                evidence_quotes=evidence,
            )
        )
    return out


def _meta_map(html: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in META_RE.finditer(html):
        out[m.group(1).lower()] = unescape(m.group(2)).strip()
    for m in META_RE_2.finditer(html):
        out[m.group(2).lower()] = unescape(m.group(1)).strip()
    return out


def _from_json_ld(html: str, page_url: str) -> list[ExtractedOpportunity]:
    items: list[ExtractedOpportunity] = []
    for m in JSON_LD_RE.finditer(html):
        raw = m.group(1).strip()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        nodes = data if isinstance(data, list) else [data]
        for node in nodes:
            if not isinstance(node, dict):
                continue
            typ = str(node.get("@type") or "").lower()
            if typ in SKIP_JSON_LD_TYPES:
                continue
            name = node.get("name") or node.get("headline")
            if not name:
                continue
            blob = f"{name} {node.get('description') or ''}"
            if typ in ("", "webpage") and not re.search(
                r"grant|funding|fund|opportunity|tender|call for|project", blob, re.I
            ):
                continue
            url = node.get("url") or page_url
            if isinstance(url, dict):
                url = url.get("url") or page_url
            desc = node.get("description")
            items.append(
                ExtractedOpportunity(
                    title=str(name)[:500],
                    funder=str(node.get("funder") or node.get("author") or "")[:255] or None,
                    source_url=str(url)[:1000],
                    opportunity_type="grant",
                    record_type="other",
                    summary=str(desc)[:2000] if desc else None,
                    evidence_quotes=[str(name)[:300]],
                )
            )
    return items


def parse_grants_gov(html: str, page_url: str) -> list[ExtractedOpportunity]:
    out: list[ExtractedOpportunity] = []
    meta = _meta_map(html)
    for m in re.finditer(
        r'data-opp-number=["\']([^"\']+)["\'][^>]*>.*?<(?:h[23]|a)[^>]*>(.*?)</(?:h[23]|a)>',
        html,
        re.I | re.S,
    ):
        opp_no, title_html = m.group(1), m.group(2)
        title = clean_text(title_html)
        if len(title) < 8:
            continue
        out.append(
            ExtractedOpportunity(
                title=title[:500],
                funder="U.S. Government (Grants.gov)",
                source_url=urljoin(page_url, f"/search-results-detail/{opp_no}")[:1000],
                application_url=urljoin(page_url, f"/search-results-detail/{opp_no}")[:1000],
                opportunity_type="grant",
                record_type="other",  # HTML listing alone does not prove posted status
                countries="US",
                eligibility_text=(
                    "US federal listing; posted status and international eligibility "
                    "must be confirmed on the official notice."
                ),
                evidence_quotes=[f"opp={opp_no}", title[:300]],
            )
        )
    for item in _from_json_ld(html, page_url):
        if not item.funder:
            item.funder = "U.S. Government (Grants.gov)"
        item.record_type = "other"
        item.countries = item.countries or "US"
        out.append(item)
    if not out and meta.get("og:title"):
        title = meta["og:title"]
        if re.search(r"grant|funding|opportunity", title, re.I):
            out.append(
                ExtractedOpportunity(
                    title=title[:500],
                    funder="U.S. Government (Grants.gov)",
                    source_url=page_url,
                    opportunity_type="grant",
                    record_type="other",
                    countries="US",
                    summary=meta.get("og:description"),
                    evidence_quotes=[title[:300]],
                )
            )
    if not out:
        return extract_candidates_from_html(html, page_url)
    return out[:25]


def parse_afdb(html: str, page_url: str) -> list[ExtractedOpportunity]:
    out: list[ExtractedOpportunity] = []
    seen: set[str] = set()

    for m in re.finditer(
        r'<tr[^>]*>\s*<td[^>]*>\s*<a[^>]+href=["\']([^"\']+)["\'][^>]*>(P-[A-Z0-9-]+)</a>'
        r'.*?href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
        html,
        re.I | re.S,
    ):
        id_href, project_id, name_href, title_html = m.group(1), m.group(2), m.group(3), m.group(4)
        title = clean_text(title_html)
        if len(title) < 8:
            continue
        url = urljoin(page_url, name_href or id_href)
        key = url.lower()
        if key in seen:
            continue
        seen.add(key)
        row_snippet = clean_text(m.group(0))[:400]
        out.append(
            ExtractedOpportunity(
                title=title[:500],
                funder="African Development Bank",
                source_url=url[:1000],
                opportunity_type="other",
                record_type="project_portfolio",
                summary=f"AfDB project {project_id}. {row_snippet[:240]}"[:2000],
                evidence_quotes=[project_id, title[:300], row_snippet[:200]],
            )
        )
        if len(out) >= 25:
            return out

    for item in _from_json_ld(html, page_url):
        if not item.funder:
            item.funder = "African Development Bank"
        item.record_type = "project_portfolio"
        item.opportunity_type = "other"
        if item.source_url.lower() not in seen:
            seen.add(item.source_url.lower())
            out.append(item)

    if not out:
        fallback = extract_candidates_from_html(html, page_url)
        for item in fallback:
            item.record_type = "project_portfolio"
            item.opportunity_type = "other"
            if not item.funder:
                item.funder = "African Development Bank"
        return fallback[:25]

    for item in out:
        if not item.funder:
            item.funder = "African Development Bank"
        item.record_type = "project_portfolio"
    return out[:25]


def parse_world_bank(html: str, page_url: str) -> list[ExtractedOpportunity]:
    out = _from_json_ld(html, page_url)
    for item in out:
        if not item.funder:
            item.funder = "World Bank"
        item.record_type = "other"
    if not out:
        return extract_candidates_from_html(html, page_url)
    return out[:25]


def parse_ec_europa(html: str, page_url: str) -> list[ExtractedOpportunity]:
    out = _from_json_ld(html, page_url)
    for item in out:
        if not item.funder:
            item.funder = "European Commission"
        item.record_type = "funding_programme"
    for m in re.finditer(
        r'<a[^>]+href=["\']([^"\']*funding-tenders[^"\']*)["\'][^>]*>(.*?)</a>',
        html,
        re.I | re.S,
    ):
        href, inner = m.group(1), m.group(2)
        title = clean_text(inner)
        if len(title) < 10:
            continue
        out.append(
            ExtractedOpportunity(
                title=title[:500],
                funder="European Commission",
                source_url=urljoin(page_url, href)[:1000],
                opportunity_type="grant",
                record_type="funding_programme",
                evidence_quotes=[title[:300]],
            )
        )
    if not out:
        return extract_candidates_from_html(html, page_url)
    return out[:25]


def parse_by_host(html: str, page_url: str) -> list[ExtractedOpportunity]:
    host = (urlparse(page_url).hostname or "").lower()
    if "grants.gov" in host:
        return parse_grants_gov(html, page_url)
    if "afdb.org" in host:
        return parse_afdb(html, page_url)
    if "worldbank.org" in host:
        return parse_world_bank(html, page_url)
    if "europa.eu" in host or host.endswith("ec.europa.eu"):
        return parse_ec_europa(html, page_url)
    return extract_candidates_from_html(html, page_url)
