"""Test/dev-only helpers — disabled outside development and test."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.config import get_settings, reload_settings
from app.deps import CurrentContext, DbSession, write_audit
from app.models import FundingOpportunity

router = APIRouter(prefix="/api/v1/dev", tags=["dev"])

E2E_OPPORTUNITY_ID = "e2e-verified-climate-grant"


def _dev_endpoints_enabled() -> bool:
    """Use central Settings only — never silently enable from missing env.

    Reloads Settings so process env / .env changes in tests are visible even when
    get_settings() was cached at import time.
    """
    settings = reload_settings()
    return settings.dev_endpoints_enabled()


@router.post("/seed-e2e-opportunity")
async def seed_e2e_opportunity(ctx: CurrentContext, db: DbSession):
    """Upsert a deterministic verified open_call for browser E2E (not for production)."""
    if not _dev_endpoints_enabled():
        raise HTTPException(status_code=404, detail="Not found")

    existing = await db.get(FundingOpportunity, E2E_OPPORTUNITY_ID)
    if existing:
        existing.verification_status = "verified"
        existing.record_type = "open_call"
        existing.status = "active"
        existing.title = "E2E Kenya Climate Adaptation Grant"
        existing.funder = "E2E Test Foundation"
        existing.opportunity_type = "grant"
        existing.countries = "KE"
        existing.sectors = "Climate & environment"
        existing.summary = (
            "Controlled fixture opportunity for automated founder journey tests. "
            "Open call for climate adaptation cooperatives in Kenya."
        )
        existing.eligibility_text = (
            "Open to registered organisations in Kenya working on climate adaptation."
        )
        existing.source_url = "https://example.org/e2e/climate-grant"
        opp = existing
    else:
        opp = FundingOpportunity(
            id=E2E_OPPORTUNITY_ID,
            title="E2E Kenya Climate Adaptation Grant",
            funder="E2E Test Foundation",
            source_url="https://example.org/e2e/climate-grant",
            opportunity_type="grant",
            record_type="open_call",
            summary=(
                "Controlled fixture opportunity for automated founder journey tests. "
                "Open call for climate adaptation cooperatives in Kenya."
            ),
            verification_status="verified",
            countries="KE",
            sectors="Climate & environment",
            eligibility_text=(
                "Open to registered organisations in Kenya working on climate adaptation."
            ),
            status="active",
        )
        db.add(opp)

    await write_audit(
        db,
        "dev.seed_e2e_opportunity",
        ctx["organisation_id"],
        ctx["user_id"],
        E2E_OPPORTUNITY_ID,
    )
    await db.commit()
    await db.refresh(opp)
    return {
        "id": opp.id,
        "title": opp.title,
        "verification_status": opp.verification_status,
        "record_type": opp.record_type,
    }
