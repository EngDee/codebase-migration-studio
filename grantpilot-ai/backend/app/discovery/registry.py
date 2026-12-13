"""Funding source registry helpers + seed catalog (not live scrape)."""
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
    """Upsert multi-region adapter catalog into funding_sources (identity only)."""
    from app.discovery.adapters.network import REGIONAL_SOURCES

    count = 0
    for src in REGIONAL_SOURCES:
        result = await db.execute(select(FundingSource).where(FundingSource.slug == src.slug))
        existing = result.scalar_one_or_none()
        if existing:
            existing.name = src.name
            existing.official_url = src.official_url
            existing.host = src.host
            existing.path_prefix = src.path_prefix
            existing.country_codes = src.country_codes
            existing.geographic_coverage = src.region
            existing.categories = src.categories
            existing.access_method = src.access_method
            existing.enabled = True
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
                access_rules="Allowlisted HTTPS GET only; human verification required for opportunities.",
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
) -> tuple[FundingOpportunity, bool]:
    """Insert or refresh opportunity. Never sets verification_status to verified."""
    fp = fingerprint_opportunity(title=title, source_url=source_url, funder=funder)
    result = await db.execute(
        select(FundingOpportunity).where(FundingOpportunity.content_fingerprint == fp)
    )
    existing = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    evidence_json = json.dumps(evidence or {"note": "parsed; human verification required"})

    if existing:
        existing.summary = summary or existing.summary
        existing.last_checked_at = now
        existing.evidence_json = evidence_json
        if source:
            existing.source_id = source.id
        if countries:
            existing.countries = countries
        if sectors:
            existing.sectors = sectors
        # Keep verification_status unchanged — parse success ≠ verified
        return existing, False

    opp = FundingOpportunity(
        title=title,
        funder=funder,
        source_url=source_url,
        opportunity_type=opportunity_type or "grant",
        summary=summary,
        verification_status="unverified",
        source_id=source.id if source else None,
        countries=countries,
        sectors=sectors,
        last_checked_at=now,
        evidence_json=evidence_json,
        content_fingerprint=fp,
        status="active",
    )
    db.add(opp)
    await db.flush()
    return opp, True
