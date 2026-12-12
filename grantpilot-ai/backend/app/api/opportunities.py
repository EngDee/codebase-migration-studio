from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.deps import CurrentContext, DbSession
from app.models import FundingOpportunity
from app.schemas import OpportunityOut

router = APIRouter(prefix="/api/v1/opportunities", tags=["opportunities"])


@router.get("", response_model=list[OpportunityOut])
async def list_opportunities(ctx: CurrentContext, db: DbSession):
    result = await db.execute(
        select(FundingOpportunity).order_by(FundingOpportunity.title).limit(100)
    )
    return list(result.scalars().all())


@router.get("/{opportunity_id}", response_model=OpportunityOut)
async def get_opportunity(opportunity_id: str, ctx: CurrentContext, db: DbSession):
    opp = await db.get(FundingOpportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Not found")
    return opp
