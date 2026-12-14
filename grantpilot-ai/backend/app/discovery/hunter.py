"""Grant Hunter — fixtures and allowlisted live multi-region scans."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.discovery.adapters.network import scan_adapter_source, sources_for_region
from app.discovery.allowlist import is_url_allowed, load_allowlist, sources_from_funding_rows
from app.discovery.parser import parse_opportunity_document
from app.discovery.registry import ensure_seed_sources, list_enabled_sources, sync_network_sources, upsert_parsed_opportunity
from app.discovery.schemas import ExtractedOpportunity
from app.models import ScanRun

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

HUNTER_SYSTEM_PROMPT = """
You are Grant Hunter for GrantPilot AI.
Extract funding opportunities ONLY from the provided source text.
Never invent grants, deadlines, amounts, geographies, or eligibility rules.
If a field is not explicit in the source, set it to null.
Classify instrument type as grant | loan | equity | prize | other.
Include evidence_quotes: short verbatim snippets supporting each claim.
If the source is insufficient, set insufficient_source=true and explain why.
""".strip()


def stable_opportunity_id(source_url: str, title: str) -> str:
    digest = hashlib.sha256(f"{source_url}|{title}".encode("utf-8")).hexdigest()
    return digest[:32]


def live_discovery_enabled() -> bool:
    return os.getenv("GRANTPILOT_DISCOVERY_LIVE", "false").lower() in ("1", "true", "yes")


async def upsert_opportunity(
    db: AsyncSession,
    item: ExtractedOpportunity,
    *,
    status: str = "unverified",
) -> str:
    if item.insufficient_source:
        return "skipped_insufficient"

    opp, created = await upsert_parsed_opportunity(
        db,
        source=None,
        title=item.title,
        funder=item.funder,
        source_url=item.source_url,
        opportunity_type=item.opportunity_type or "grant",
        summary=item.summary,
        evidence={
            "evidence_quotes": list(item.evidence_quotes or [])[:8],
            "verification": "not_performed",
        },
    )
    if status == "sample" and opp.verification_status not in ("verified",):
        opp.verification_status = "sample"
    elif opp.verification_status not in ("verified", "sample", "rejected"):
        opp.verification_status = "unverified"
    return "created" if created else "updated"


async def run_grant_hunter(
    db: AsyncSession,
    *,
    use_fixtures: bool = True,
    fixture_names: list[str] | None = None,
    live: bool | None = None,
    region: str | None = None,
    triggered_by: str | None = None,
) -> dict:
    """Run discovery. CI: fixtures only. Live: require GRANTPILOT_DISCOVERY_LIVE."""
    created = updated = skipped = 0
    errors: list[str] = []
    batch_count = 0
    sources_ok = sources_failed = 0
    detail: list[dict] = []

    want_live = live if live is not None else (not use_fixtures)
    if want_live and not live_discovery_enabled():
        return {
            "status": "disabled",
            "mode": "live",
            "errors": ["Set GRANTPILOT_DISCOVERY_LIVE=true to enable allowlisted live fetches"],
        }

    mode = "live" if want_live else "fixtures"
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

    # DB-backed allowlist is authority for live; fixtures still use static + fixture hosts
    db_sources = await list_enabled_sources(db)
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
            detail.append({"source": name, "ok": True, "mode": "fixture"})
    else:
        sources = sources_for_region(region)
        for src in sources:
            outcome = await scan_adapter_source(src, live=True, allowlist=allowlist)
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
                    }
                )
                continue
            sources_ok += 1
            for item in outcome.opportunities:
                if item.insufficient_source:
                    skipped += 1
                    continue
                result = await upsert_opportunity(db, item, status="unverified")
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
                    "region": src.region,
                    "candidates": len(outcome.opportunities),
                    "bytes": outcome.bytes_fetched,
                }
            )

    run.sources_scanned = batch_count
    run.sources_ok = sources_ok
    run.sources_failed = sources_failed
    run.opportunities_created = created
    run.opportunities_updated = updated
    run.opportunities_skipped = skipped
    run.finished_at = datetime.now(timezone.utc)
    run.status = "completed"
    run.detail_json = json.dumps({"errors": errors[:50], "sources": detail[:50]})

    await db.commit()
    return {
        "status": "ok",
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
        "hunter_prompt_chars": len(HUNTER_SYSTEM_PROMPT),
        "note": "New rows are unverified until a platform admin approves them",
    }
