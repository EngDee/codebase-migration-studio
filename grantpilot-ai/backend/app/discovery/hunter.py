"""Grant Hunter — fetch allowlisted sources (or fixtures) and upsert catalog rows.

Rules:
- Never invent titles, deadlines, amounts, or eligibility.
- Mark new rows verification_status='unverified' unless fixture declares sample.
- Live HTTP is opt-in; default CI path uses local fixtures only.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.discovery.allowlist import is_url_allowed, load_allowlist
from app.discovery.parser import parse_opportunity_document
from app.discovery.schemas import DiscoveryBatchResult, ExtractedOpportunity
from app.models import FundingOpportunity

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


async def upsert_opportunity(
    db: AsyncSession,
    item: ExtractedOpportunity,
    *,
    status: str = "unverified",
) -> str:
    if item.insufficient_source:
        return "skipped_insufficient"

    opp_id = stable_opportunity_id(item.source_url, item.title)
    existing = await db.get(FundingOpportunity, opp_id)

    if existing:
        existing.title = item.title
        existing.funder = item.funder
        existing.source_url = item.source_url
        existing.opportunity_type = item.opportunity_type
        existing.deadline = item.deadline
        existing.summary = item.summary
        if existing.verification_status not in ("verified", "sample"):
            existing.verification_status = status
        return "updated"

    db.add(
        FundingOpportunity(
            id=opp_id,
            title=item.title,
            funder=item.funder,
            source_url=item.source_url,
            opportunity_type=item.opportunity_type,
            deadline=item.deadline,
            summary=item.summary,
            verification_status=status,
        )
    )
    return "created"


async def run_grant_hunter(
    db: AsyncSession,
    *,
    use_fixtures: bool = True,
    fixture_names: list[str] | None = None,
) -> dict:
    """Run discovery. CI/tests: use_fixtures=True (no network)."""
    allowlist = load_allowlist()
    created = updated = skipped = 0
    errors: list[str] = []
    batch_count = 0

    if not use_fixtures:
        return {
            "status": "disabled",
            "mode": "live",
            "errors": [
                "live HTTP discovery not enabled in this slice; use fixtures or implement fetch with allowlist checks"
            ],
        }

    names = fixture_names or sorted(p.name for p in FIXTURES_DIR.glob("*") if p.is_file())
    for name in names:
        path = FIXTURES_DIR / name
        if not path.is_file():
            errors.append(f"missing fixture: {name}")
            continue
        raw = path.read_text(encoding="utf-8")
        source_url = f"https://fixtures.grantpilot.local/{name}"
        if not is_url_allowed(source_url, allowlist):
            errors.append(f"fixture URL not allowlisted: {source_url}")
            continue
        try:
            items = parse_opportunity_document(
                raw,
                source_url,
                content_type="text/html" if name.endswith(".html") else "application/json",
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")
            continue

        batch = DiscoveryBatchResult(source_id=name, opportunities=items)
        for item in items:
            if item.insufficient_source:
                skipped += 1
                batch.skipped += 1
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

    await db.commit()
    return {
        "status": "ok",
        "mode": "fixtures",
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "batches": batch_count,
        "hunter_prompt_chars": len(HUNTER_SYSTEM_PROMPT),
    }
