"""Test/dev-only helpers — disabled outside development and test."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.config import get_settings, reload_settings
from app.deps import CurrentContext, DbSession, write_audit
from app.models import FundingOpportunity

router = APIRouter(prefix="/api/v1/dev", tags=["dev"])

E2E_OPPORTUNITY_ID = "e2e-verified-climate-grant"
E2E_OPPORTUNITY_ID_B = "e2e-verified-climate-grant-b"


def _dev_endpoints_enabled() -> bool:
    """Use central Settings only — never silently enable from missing env.

    Reloads Settings so process env / .env changes in tests are visible even when
    get_settings() was cached at import time.
    """
    settings = reload_settings()
    return settings.dev_endpoints_enabled()


async def _upsert_e2e_opportunity(
    db: DbSession,
    *,
    opp_id: str,
    title: str,
) -> FundingOpportunity:
    existing = await db.get(FundingOpportunity, opp_id)
    if existing:
        existing.verification_status = "verified"
        existing.record_type = "open_call"
        existing.status = "active"
        existing.title = title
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
        existing.source_url = f"https://example.org/e2e/{opp_id}"
        return existing

    opp = FundingOpportunity(
        id=opp_id,
        title=title,
        funder="E2E Test Foundation",
        source_url=f"https://example.org/e2e/{opp_id}",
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
    return opp


@router.post("/seed-e2e-opportunity")
async def seed_e2e_opportunity(ctx: CurrentContext, db: DbSession):
    """Upsert deterministic verified open_calls for browser E2E (not for production).

    Seeds two distinct opportunities so multi-application UI tests (e.g. FI-07)
    can create two applications under the unique (org, opportunity) constraint.
    """
    if not _dev_endpoints_enabled():
        raise HTTPException(status_code=404, detail="Not found")

    opp_a = await _upsert_e2e_opportunity(
        db,
        opp_id=E2E_OPPORTUNITY_ID,
        title="E2E Kenya Climate Adaptation Grant",
    )
    opp_b = await _upsert_e2e_opportunity(
        db,
        opp_id=E2E_OPPORTUNITY_ID_B,
        title="E2E Kenya Climate Adaptation Grant B",
    )

    await write_audit(
        db,
        "dev.seed_e2e_opportunity",
        ctx["organisation_id"],
        ctx["user_id"],
        f"{E2E_OPPORTUNITY_ID},{E2E_OPPORTUNITY_ID_B}",
    )
    await db.commit()
    await db.refresh(opp_a)
    await db.refresh(opp_b)
    return {
        "id": opp_a.id,
        "title": opp_a.title,
        "verification_status": opp_a.verification_status,
        "record_type": opp_a.record_type,
        "secondary_id": opp_b.id,
    }
