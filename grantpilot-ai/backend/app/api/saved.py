from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.deps import CurrentContext, DbSession, write_audit
from app.models import FundingOpportunity, SavedOpportunity
from app.schemas import OpportunityOut, SavedOpportunityIn, SavedOpportunityOut

router = APIRouter(prefix="/api/v1/saved-opportunities", tags=["saved-opportunities"])


@router.get("", response_model=list[SavedOpportunityOut])
async def list_saved(ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    result = await db.execute(
        select(SavedOpportunity).where(SavedOpportunity.organisation_id == org_id)
    )
    rows = list(result.scalars().all())
    out: list[SavedOpportunityOut] = []
    for row in rows:
        opp = await db.get(FundingOpportunity, row.opportunity_id)
        item = SavedOpportunityOut.model_validate(row)
        if opp:
            item.opportunity = OpportunityOut.model_validate(opp)
        out.append(item)
    return out


@router.post("", response_model=SavedOpportunityOut)
async def save_opportunity(body: SavedOpportunityIn, ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    opp = await db.get(FundingOpportunity, body.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    existing = await db.execute(
        select(SavedOpportunity).where(
            SavedOpportunity.organisation_id == org_id,
            SavedOpportunity.opportunity_id == body.opportunity_id,
        )
    )
    row = existing.scalar_one_or_none()
    if row:
        row.status = body.status
        row.notes = body.notes
    else:
        row = SavedOpportunity(
            organisation_id=org_id,
            opportunity_id=body.opportunity_id,
            status=body.status,
            notes=body.notes,
        )
        db.add(row)
    await write_audit(db, "saved_opportunity.upsert", org_id, ctx["user_id"], body.opportunity_id)
    await db.commit()
    await db.refresh(row)
    out = SavedOpportunityOut.model_validate(row)
    out.opportunity = OpportunityOut.model_validate(opp)
    return out


@router.delete("/{saved_id}")
async def delete_saved(saved_id: str, ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    row = await db.get(SavedOpportunity, saved_id)
    if not row or row.organisation_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")
    await db.delete(row)
    await write_audit(db, "saved_opportunity.delete", org_id, ctx["user_id"], saved_id)
    await db.commit()
    return {"status": "deleted"}
