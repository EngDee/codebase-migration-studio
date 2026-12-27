"""Ingest parsed documents into the opportunity catalog with dedup."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.discovery.parser import parse_opportunity_document
from app.discovery.registry import ensure_seed_sources, list_enabled_sources, upsert_parsed_opportunity
from app.models import FundingSource
from app.services.source_evidence import record_retrieval_if_changed


async def ingest_fixture_document(
    db: AsyncSession,
    *,
    html: str,
    source_slug: str | None = None,
    source_url: str = "https://example.org/sample/",
) -> dict[str, Any]:
    """Parse fixture HTML/JSON and upsert opportunities. Does not mark verified."""
    await ensure_seed_sources(db)
    sources = await list_enabled_sources(db)
    source: FundingSource | None = None
    if source_slug:
        source = next((s for s in sources if s.slug == source_slug), None)

    extracted = parse_opportunity_document(html, source_url=source_url, content_type="text/html")
    if not extracted:
        if source:
            source.consecutive_failures = (source.consecutive_failures or 0) + 1
        return {"status": "insufficient_source", "created": 0, "updated": 0}

    item = extracted[0]
    if getattr(item, "insufficient_source", False) or item.title == "insufficient-source":
        if source:
            source.consecutive_failures = (source.consecutive_failures or 0) + 1
        return {
            "status": "insufficient_source",
            "created": 0,
            "updated": 0,
            "reason": getattr(item, "insufficiency_reason", None),
        }

    opp, created = await upsert_parsed_opportunity(
        db,
        source=source,
        title=item.title,
        funder=item.funder,
        source_url=item.source_url or (source.official_url if source else source_url),
        opportunity_type=item.opportunity_type or "grant",
        summary=item.summary,
        evidence={
            "parser": "deterministic_html",
            "evidence_quotes": list(item.evidence_quotes or [])[:8],
            "verification": "not_performed",
        },
    )

    # S1-05: record retrieval as pending source evidence (not verification).
    url = (opp.source_url or source_url or "").strip()
    if url:
        capture = html if len(html) <= 64_000 else html[:64_000] + "\n/* truncated */"
        await record_retrieval_if_changed(
            db,
            opportunity_id=opp.id,
            source_url=url,
            captured_representation=capture,
            evidence_spans=[
                {"quote": q, "role": "evidence"}
                for q in list(item.evidence_quotes or [])[:8]
                if isinstance(q, str) and q.strip()
            ]
            or None,
        )

    if source:
        source.last_successful_scan_at = datetime.now(timezone.utc)
        source.consecutive_failures = 0
        source.reliability_score = min(1.0, (source.reliability_score or 0.4) + 0.01)

    return {
        "status": "ok",
        "created": 1 if created else 0,
        "updated": 0 if created else 1,
        "opportunity_id": opp.id,
        "verification_status": opp.verification_status,
        "note": "Parse success does not imply verified",
    }
