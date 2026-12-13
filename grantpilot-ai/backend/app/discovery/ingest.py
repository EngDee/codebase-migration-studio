"""Ingest parsed documents into the opportunity catalog with dedup."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.discovery.parser import parse_opportunity_document
from app.discovery.registry import ensure_seed_sources, list_enabled_sources, upsert_parsed_opportunity
from app.models import FundingSource


async def ingest_fixture_document(
    db: AsyncSession,
    *,
    html: str,
    source_slug: str | None = None,
) -> dict[str, Any]:
    """Parse fixture HTML and upsert opportunities. Does not mark verified."""
    await ensure_seed_sources(db)
    sources = await list_enabled_sources(db)
    source: FundingSource | None = None
    if source_slug:
        source = next((s for s in sources if s.slug == source_slug), None)

    parsed = parse_opportunity_document(html)
    if not parsed or not parsed.get("title"):
        if source:
            source.consecutive_failures = (source.consecutive_failures or 0) + 1
        return {"status": "insufficient_source", "created": 0, "updated": 0}

    opp, created = await upsert_parsed_opportunity(
        db,
        source=source,
        title=parsed["title"],
        funder=parsed.get("funder"),
        source_url=parsed.get("source_url") or (source.official_url if source else None),
        opportunity_type=parsed.get("opportunity_type") or "grant",
        summary=parsed.get("summary"),
        evidence={
            "parser": "deterministic_html",
            "fields_present": [k for k, v in parsed.items() if v],
            "verification": "not_performed",
        },
        countries=parsed.get("countries"),
        sectors=parsed.get("sectors"),
    )

    if source:
        source.last_successful_scan_at = datetime.now(timezone.utc)
        source.consecutive_failures = 0
        # Reliability nudge — still not verification of individual opportunities
        source.reliability_score = min(1.0, (source.reliability_score or 0.4) + 0.01)

    return {
        "status": "ok",
        "created": 1 if created else 0,
        "updated": 0 if created else 1,
        "opportunity_id": opp.id,
        "verification_status": opp.verification_status,
        "note": "Parse success does not imply verified",
    }
