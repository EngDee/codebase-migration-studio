"""Grant Hunter — fixtures and allowlisted live scans driven by DB registry."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.discovery.adapters.network import scan_db_source
from app.discovery.allowlist import is_url_allowed, load_allowlist, sources_from_funding_rows
from app.discovery.parser import parse_opportunity_document
from app.discovery.registry import (
    ensure_seed_sources,
    list_enabled_sources_for_region,
    sync_network_sources,
    upsert_parsed_opportunity,
)
from app.discovery.schemas import ExtractedOpportunity
from app.models import FundingSource, ScanRun
from app.services.source_evidence import record_retrieval_if_changed

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

HUNTER_SYSTEM_PROMPT = """
You are Grant Hunter for GrantPilot AI.
Extract funding opportunities ONLY from the provided source text.
Never invent grants, deadlines, amounts, geographies, or eligibility rules.
If a field is not explicit in the source, set it to null.
Classify instrument type as grant | loan | equity | prize | other.
Classify record_type as open_call | project_portfolio | procurement_notice | funding_programme | other.
Include evidence_quotes: short verbatim snippets supporting each claim.
If the source is insufficient, set insufficient_source=true and explain why.
""".strip()


def stable_opportunity_id(source_url: str, title: str) -> str:
    digest = hashlib.sha256(f"{source_url}|{title}".encode("utf-8")).hexdigest()
    return digest[:32]


def live_discovery_enabled() -> bool:
    return os.getenv("GRANTPILOT_DISCOVERY_LIVE", "false").lower() in ("1", "true", "yes")


def _retrieval_capture(item: ExtractedOpportunity) -> str:
    """Stable capture body for content hashing (quotes + summary + title)."""
    quotes = list(item.evidence_quotes or [])[:12]
    payload = {
        "title": item.title,
        "funder": item.funder,
        "summary": item.summary,
        "record_type": getattr(item, "record_type", None) or "other",
        "evidence_quotes": quotes,
        "source_url": item.source_url,
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False)


async def upsert_opportunity(
    db: AsyncSession,
    item: ExtractedOpportunity,
    *,
    status: str = "unverified",
    source: FundingSource | None = None,
) -> str:
    if item.insufficient_source:
        return "skipped_insufficient"

    opp, created = await upsert_parsed_opportunity(
        db,
        source=source,
        title=item.title,
        funder=item.funder,
        source_url=item.source_url,
        opportunity_type=item.opportunity_type or "grant",
        record_type=getattr(item, "record_type", None) or "other",
        summary=item.summary,
        countries=getattr(item, "countries", None),
        sectors=getattr(item, "sectors", None),
        application_url=getattr(item, "application_url", None),
        deadline=getattr(item, "deadline", None),
        currency=getattr(item, "currency", None),
        amount_min=getattr(item, "amount_min", None),
        amount_max=getattr(item, "amount_max", None),
        eligibility_text=getattr(item, "eligibility_text", None),
        published_at=getattr(item, "published_at", None),
        evidence={
            "evidence_quotes": list(item.evidence_quotes or [])[:8],
            "verification": "not_performed",
            "record_type": getattr(item, "record_type", None) or "other",
        },
    )
    if status == "sample" and opp.verification_status not in ("verified",):
        opp.verification_status = "sample"
    elif opp.verification_status not in ("verified", "sample", "rejected"):
        opp.verification_status = "unverified"

    # S1-05: retrieval evidence is pending — never implies verified.
    url = (item.source_url or opp.source_url or "").strip()
    if url:
        spans = [
            {"quote": q, "role": "evidence"}
            for q in list(item.evidence_quotes or [])[:8]
            if isinstance(q, str) and q.strip()
        ]
        await record_retrieval_if_changed(
            db,
            opportunity_id=opp.id,
            source_url=url,
            captured_representation=_retrieval_capture(item),
            evidence_spans=spans or None,
        )

    return "created" if created else "updated"


async def run_grant_hunter(
    db: AsyncSession,
    *,
    use_fixtures: bool = True,
    fixture_names: list[str] | None = None,
    live: bool | None = None,
    region: str | None = None,
    triggered_by: str | None = None,
    scan_run_id: str | None = None,
) -> dict:
    """Run discovery. CI: fixtures only. Live: require GRANTPILOT_DISCOVERY_LIVE.

    When ``scan_run_id`` is provided (API accept path), resume that ScanRun
    instead of creating a new row.
    """
    created = updated = skipped = 0
    errors: list[str] = []
    batch_count = 0
    sources_ok = sources_failed = 0
    detail: list[dict] = []

    want_live = live if live is not None else (not use_fixtures)
    if want_live and not live_discovery_enabled():
        if scan_run_id:
            existing = await db.get(ScanRun, scan_run_id)
            if existing:
                existing.status = "failed"
                existing.finished_at = datetime.now(timezone.utc)
                existing.detail_json = json.dumps(
                    {"errors": ["GRANTPILOT_DISCOVERY_LIVE is not enabled"]}
                )
                await db.commit()
        return {
            "status": "disabled",
            "mode": "live",
            "scan_run_id": scan_run_id,
            "errors": ["Set GRANTPILOT_DISCOVERY_LIVE=true to enable allowlisted live fetches"],
        }

    mode = "live" if want_live else "fixtures"
    if scan_run_id:
        run = await db.get(ScanRun, scan_run_id)
        if not run:
            return {
                "status": "failed",
                "mode": mode,
                "scan_run_id": scan_run_id,
                "errors": [f"ScanRun {scan_run_id} not found"],
            }
        run.status = "running"
        run.mode = mode
        run.region = region or run.region or "all"
        if triggered_by:
            run.triggered_by = triggered_by
        await db.flush()
    else:
        run = ScanRun(
            mode=mode,
            region=region or "all",
            triggered_by=triggered_by,
            status="running",
        )
        db.add(run)
        await db.flush()

    await ensure_seed_sources(db)
    await sync_network_sources(db)

    db_sources = await list_enabled_sources_for_region(db, region if want_live else None)
    allowlist = sources_from_funding_rows(db_sources) if want_live else load_allowlist()

    if not want_live:
        names = fixture_names or sorted(p.name for p in FIXTURES_DIR.glob("*") if p.is_file())
        for name in names:
            path = FIXTURES_DIR / name
            if not path.is_file():
                errors.append(f"missing fixture: {name}")
                sources_failed += 1
                continue
            raw = path.read_text(encoding="utf-8")
            source_url = f"https://fixtures.grantpilot.local/{name}"
            if not is_url_allowed(source_url, allowlist):
                errors.append(f"fixture URL not allowlisted: {source_url}")
                sources_failed += 1
                continue
            try:
                items = parse_opportunity_document(
                    raw,
                    source_url,
                    content_type="text/html" if name.endswith(".html") else "application/json",
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{name}: {exc}")
                sources_failed += 1
                continue

            sources_ok += 1
            for item in items:
                if item.insufficient_source:
                    skipped += 1
                    continue
                if not getattr(item, "record_type", None) or item.record_type == "other":
                    if "call" in item.title.lower() or "grant" in item.title.lower():
                        item.record_type = "open_call"
                status = (
                    "sample"
                    if "sample" in name.lower() or item.title.startswith("[SAMPLE]")
                    else "unverified"
                )
                result = await upsert_opportunity(db, item, status=status)
                if result == "created":
                    created += 1
                elif result == "updated":
                    updated += 1
                else:
                    skipped += 1
            batch_count += 1
            detail.append({"source": name, "ok": True, "mode": "fixture", "candidates": len(items)})
    else:
        for src in db_sources:
            if (src.host or "").lower() in ("example.org", "fixtures.grantpilot.local"):
                continue
            if (src.access_method or "").lower() == "fixture":
                continue

            outcome = await scan_db_source(src, live=True, allowlist=allowlist)
            batch_count += 1
            if not outcome.success:
                sources_failed += 1
                errors.append(f"{src.slug}: {outcome.error}")
                detail.append(
                    {
                        "source": src.slug,
                        "ok": False,
                        "error": outcome.error,
                        "http_status": outcome.http_status,
                        "url": outcome.url,
                        "candidates": len(outcome.opportunities),
                        "parsed_titles": [o.title[:80] for o in outcome.opportunities[:5]],
                    }
                )
                src.consecutive_failures = (src.consecutive_failures or 0) + 1
                continue

            sources_ok += 1
            src.consecutive_failures = 0
            src.last_successful_scan_at = datetime.now(timezone.utc)
            for item in outcome.opportunities:
                if item.insufficient_source:
                    skipped += 1
                    continue
                result = await upsert_opportunity(db, item, status="unverified", source=src)
                if result == "created":
                    created += 1
                elif result == "updated":
                    updated += 1
                else:
                    skipped += 1
            detail.append(
                {
                    "source": src.slug,
                    "ok": True,
                    "region": src.geographic_coverage,
                    "candidates": len(outcome.opportunities),
                    "bytes": outcome.bytes_fetched,
                    "url": outcome.url,
                    "parsed_titles": [o.title[:80] for o in outcome.opportunities[:5]],
                }
            )

    run.sources_scanned = batch_count
    run.sources_ok = sources_ok
    run.sources_failed = sources_failed
    run.opportunities_created = created
    run.opportunities_updated = updated
    run.opportunities_skipped = skipped
    run.finished_at = datetime.now(timezone.utc)

    if batch_count == 0:
        overall = "failed"
    elif sources_ok == 0:
        overall = "failed"
    elif sources_failed > 0:
        overall = "partial"
    else:
        overall = "ok"

    run.status = "completed" if overall in ("ok", "partial") else "failed"
    run.detail_json = json.dumps(
        {"errors": errors[:50], "sources": detail[:50], "overall": overall}
    )

    await db.commit()
    return {
        "status": overall,
        "mode": mode,
        "scan_run_id": run.id,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "sources_ok": sources_ok,
        "sources_failed": sources_failed,
        "errors": errors,
        "batches": batch_count,
        "region": region or "all",
        "detail": detail[:20],
        "hunter_prompt_chars": len(HUNTER_SYSTEM_PROMPT),
        "note": "New rows are unverified until a platform admin approves them; retrieval evidence is pending only",
    }
