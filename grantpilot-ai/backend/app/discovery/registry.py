"""Funding source registry — DB is the live scan authority."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FundingOpportunity, FundingSource

# Curated starter registry — identities only; opportunities still require evidence.
SEED_SOURCES: list[dict[str, Any]] = [
    {
        "slug": "sample-africa-climate",
        "name": "[SAMPLE] Africa Climate Innovation Portal",
        "official_url": "https://example.org/sample/africa-climate/",
        "host": "example.org",
        "path_prefix": "/sample/africa-climate/",
        "country_codes": "KE,NG,GH,ZA",
        "geographic_coverage": "Africa",
        "categories": "climate,energy",
        "access_method": "fixture",
        "access_rules": "Test fixture only — never mark production-verified from this source alone.",
        "scan_frequency_hours": 24,
        "notes": "Sample source for CI and local demos",
    },
    {
        "slug": "sample-agri-coop",
        "name": "[SAMPLE] Agricultural Cooperative Grants Directory",
        "official_url": "https://example.org/sample/agri/",
        "host": "example.org",
        "path_prefix": "/sample/agri/",
        "country_codes": "KE,TZ,UG",
        "geographic_coverage": "East Africa",
        "categories": "agriculture,food",
        "access_method": "fixture",
        "access_rules": "Test fixture only.",
        "scan_frequency_hours": 48,
        "notes": "Sample source",
    },
]

ACTIONABLE_RECORD_TYPES = frozenset({"open_call", "funding_programme"})
NON_ACTIONABLE_RECORD_TYPES = frozenset({"project_portfolio", "procurement_notice", "other"})


def fingerprint_opportunity(*, title: str, source_url: str | None, funder: str | None) -> str:
    raw = f"{(title or '').strip().lower()}|{(source_url or '').strip().lower()}|{(funder or '').strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


async def ensure_seed_sources(db: AsyncSession) -> list[FundingSource]:
    out: list[FundingSource] = []
    for item in SEED_SOURCES:
        result = await db.execute(select(FundingSource).where(FundingSource.slug == item["slug"]))
        existing = result.scalar_one_or_none()
        if existing:
            out.append(existing)
            continue
        row = FundingSource(**item, enabled=True, reliability_score=0.4)
        db.add(row)
        await db.flush()
        out.append(row)
    return out


async def sync_network_sources(db: AsyncSession) -> int:
    """Insert missing adapter catalog rows only — never re-enable or overwrite admin config."""
    from app.discovery.adapters.network import REGIONAL_SOURCES

    count = 0
    for src in REGIONAL_SOURCES:
        result = await db.execute(select(FundingSource).where(FundingSource.slug == src.slug))
        existing = result.scalar_one_or_none()
        if existing:
            # Preserve enabled flag, official_url, host, path_prefix, notes set by admins.
            # Only fill blanks for identity fields that were never set.
            if not existing.name:
                existing.name = src.name
            if not existing.access_method:
                existing.access_method = src.access_method
            count += 1
            continue
        db.add(
            FundingSource(
                slug=src.slug,
                name=src.name,
                official_url=src.official_url,
                host=src.host,
                path_prefix=src.path_prefix,
                country_codes=src.country_codes,
                geographic_coverage=src.region,
                categories=src.categories,
                access_method=src.access_method,
                access_rules=(
                    "Allowlisted HTTPS only; human verification required. "
                    "Admin may disable without code deploy."
                ),
                enabled=True,
                reliability_score=0.6,
            )
        )
        count += 1
    await db.flush()
    return count


async def list_enabled_sources(db: AsyncSession) -> list[FundingSource]:
    result = await db.execute(select(FundingSource).where(FundingSource.enabled.is_(True)))
    return list(result.scalars().all())


async def list_enabled_sources_for_region(
    db: AsyncSession, region: str | None = None
) -> list[FundingSource]:
    rows = await list_enabled_sources(db)
    if not region or region == "all":
        return rows
    region_l = region.lower()
    return [
        r
        for r in rows
        if (r.geographic_coverage or "").lower() == region_l
        or region_l in (r.geographic_coverage or "").lower()
    ]


def is_actionable_record(record_type: str | None, verification_status: str | None) -> bool:
    rt = (record_type or "other").lower()
    vs = (verification_status or "").lower()
    if vs != "verified":
        return False
    return rt in ACTIONABLE_RECORD_TYPES


async def upsert_parsed_opportunity(
    db: AsyncSession,
    *,
    source: FundingSource | None,
    title: str,
    funder: str | None,
    source_url: str | None,
    opportunity_type: str,
    summary: str | None,
    evidence: dict | None = None,
    countries: str | None = None,
    sectors: str | None = None,
    record_type: str = "other",
    application_url: str | None = None,
    deadline: datetime | None = None,
    currency: str | None = None,
    amount_min: int | None = None,
    amount_max: int | None = None,
    eligibility_text: str | None = None,
    published_at: datetime | None = None,
) -> tuple[FundingOpportunity, bool]:
    """Insert or refresh opportunity. Never sets verification_status to verified."""
    fp = fingerprint_opportunity(title=title, source_url=source_url, funder=funder)
    result = await db.execute(
        select(FundingOpportunity).where(FundingOpportunity.content_fingerprint == fp)
    )
    existing = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    evidence_json = json.dumps(evidence or {"note": "parsed; human verification required"})
    rt = (record_type or "other").lower()
    if rt not in (
        "open_call",
        "project_portfolio",
        "procurement_notice",
        "funding_programme",
        "other",
    ):
        rt = "other"

    if existing:
        existing.summary = summary or existing.summary
        existing.last_checked_at = now
        existing.evidence_json = evidence_json
        existing.record_type = rt
        if source:
            existing.source_id = source.id
        if countries:
            existing.countries = countries
        if sectors:
            existing.sectors = sectors
        if application_url:
            existing.application_url = application_url
        if deadline is not None:
            existing.deadline = deadline
        if currency:
            existing.currency = currency
        if amount_min is not None:
            existing.amount_min = amount_min
        if amount_max is not None:
            existing.amount_max = amount_max
        if eligibility_text:
            existing.eligibility_text = eligibility_text
        if published_at is not None:
            existing.published_at = published_at
        return existing, False

    opp = FundingOpportunity(
        title=title,
        funder=funder,
        source_url=source_url,
        opportunity_type=opportunity_type or "grant",
        record_type=rt,
        summary=summary,
        verification_status="unverified",
        source_id=source.id if source else None,
        countries=countries,
        sectors=sectors,
        application_url=application_url,
        deadline=deadline,
        currency=currency,
        amount_min=amount_min,
        amount_max=amount_max,
        eligibility_text=eligibility_text,
        published_at=published_at,
        last_checked_at=now,
        evidence_json=evidence_json,
        content_fingerprint=fp,
        status="active",
    )
    db.add(opp)
    await db.flush()
    return opp, True
