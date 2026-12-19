from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.deps import CurrentContext, DbSession
from app.models import FundingOpportunity
from app.schemas import OpportunityOut
from app.services.opportunity_gate import evaluate_opportunity, opportunity_visible_in_list

router = APIRouter(prefix="/api/v1/opportunities", tags=["opportunities"])


@router.get("", response_model=list[OpportunityOut])
async def list_opportunities(
    ctx: CurrentContext,
    db: DbSession,
    opportunity_type: str | None = None,
    q: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
):
    """Founder list — only gate-passing opportunities (verified/demo sample, actionable, not expired)."""
    stmt = select(FundingOpportunity).where(
        FundingOpportunity.verification_status.in_(["verified", "sample"])
    )
    if opportunity_type:
        stmt = stmt.where(FundingOpportunity.opportunity_type == opportunity_type.strip().lower())
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (FundingOpportunity.title.ilike(like)) | (FundingOpportunity.summary.ilike(like))
        )
    stmt = stmt.order_by(FundingOpportunity.title).limit(min(limit * 3, 300))
    rows = list((await db.execute(stmt)).scalars().all())
    visible = [r for r in rows if opportunity_visible_in_list(r)]
    return visible[:limit]


@router.get("/{opportunity_id}", response_model=OpportunityOut)
async def get_opportunity(opportunity_id: str, ctx: CurrentContext, db: DbSession):
    opp = await db.get(FundingOpportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Not found")
    gate = evaluate_opportunity(opp, require_actionable=False)
    if not gate.ok:
        raise HTTPException(status_code=404, detail=gate.reason or "Not found")
    return opp
