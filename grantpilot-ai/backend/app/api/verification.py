"""Human verification queue for discovered opportunities."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.admin import require_platform_admin
from app.deps import CurrentContext, DbSession, write_audit
from app.models import FundingOpportunity

router = APIRouter(prefix="/api/v1/admin/verification", tags=["verification"])


class VerifyDecision(BaseModel):
    decision: str = Field(description="verified | rejected")
    notes: str | None = None


@router.get("/queue")
async def verification_queue(
    ctx: CurrentContext,
    db: DbSession,
    status: str = "unverified",
    limit: int = 50,
):
    await require_platform_admin(ctx, db)
    limit = max(1, min(limit, 200))
    q = select(FundingOpportunity).where(FundingOpportunity.verification_status == status).limit(limit)
    rows = (await db.execute(q)).scalars().all()
    return {
        "items": [
            {
                "id": r.id,
                "title": r.title,
                "funder": r.funder,
                "source_url": r.source_url,
                "opportunity_type": r.opportunity_type,
                "summary": r.summary,
                "verification_status": r.verification_status,
                "evidence_json": r.evidence_json,
                "last_checked_at": r.last_checked_at.isoformat() if r.last_checked_at else None,
            }
            for r in rows
        ],
        "count": len(rows),
        "status_filter": status,
    }


@router.post("/queue/{opportunity_id}")
async def decide_verification(
    opportunity_id: str,
    body: VerifyDecision,
    ctx: CurrentContext,
    db: DbSession,
):
    await require_platform_admin(ctx, db)
    if body.decision not in ("verified", "rejected"):
        raise HTTPException(status_code=400, detail="decision must be verified or rejected")

    opp = await db.get(FundingOpportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    # Human must have a source URL to verify
    if body.decision == "verified" and not (opp.source_url and opp.source_url.strip()):
        raise HTTPException(status_code=400, detail="Cannot verify without source_url")

    opp.verification_status = body.decision
    opp.verified_by = ctx["user_id"]
    opp.verified_at = datetime.now(timezone.utc)
    opp.verification_notes = body.notes

    await write_audit(
        db,
        f"verification.{body.decision}",
        None,
        ctx["user_id"],
        f"opp={opportunity_id}",
    )
    await db.commit()
    return {
        "id": opp.id,
        "verification_status": opp.verification_status,
        "verified_at": opp.verified_at.isoformat() if opp.verified_at else None,
    }
