from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.deps import CurrentContext, DbSession
from app.models import FundingOpportunity
from app.schemas import OpportunityOut

router = APIRouter(prefix="/api/v1/opportunities", tags=["opportunities"])

# Founders see verified + sample by default; unverified stays in admin verification queue.
DEFAULT_STATUSES = ("verified", "sample")


@router.get("", response_model=list[OpportunityOut])
async def list_opportunities(
    ctx: CurrentContext,
    db: DbSession,
    verification_status: str | None = Query(
        default=None,
        description="Comma-separated: verified,sample,unverified. Default verified+sample.",
    ),
    opportunity_type: str | None = None,
    q: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
):
    statuses = (
        [s.strip() for s in verification_status.split(",") if s.strip()]
        if verification_status
        else list(DEFAULT_STATUSES)
    )
    stmt = select(FundingOpportunity).where(FundingOpportunity.verification_status.in_(statuses))
    if opportunity_type:
        stmt = stmt.where(FundingOpportunity.opportunity_type == opportunity_type.strip().lower())
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (FundingOpportunity.title.ilike(like)) | (FundingOpportunity.summary.ilike(like))
        )
    stmt = stmt.order_by(FundingOpportunity.title).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.get("/{opportunity_id}", response_model=OpportunityOut)
async def get_opportunity(opportunity_id: str, ctx: CurrentContext, db: DbSession):
    opp = await db.get(FundingOpportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Not found")
    return opp
