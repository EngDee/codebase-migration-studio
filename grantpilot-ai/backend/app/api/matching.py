"""Match authenticated org profile to funding opportunities."""
from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.deps import CurrentContext, DbSession
from app.discovery.registry import ACTIONABLE_RECORD_TYPES
from app.models import FundingOpportunity, StartupProfile
from app.services.matching import match_many

router = APIRouter(prefix="/api/v1/matches", tags=["matching"])


class MatchReasonOut(BaseModel):
    code: str
    detail: str
    weight: float


class MatchOut(BaseModel):
    opportunity_id: str
    score: float
    band: str
    reasons: list[MatchReasonOut]
    gaps: list[str]
    title: str | None = None
    funder: str | None = None
    verification_status: str | None = None
    opportunity_type: str | None = None
    record_type: str | None = None
    source_url: str | None = None


@router.get("", response_model=list[MatchOut])
async def list_matches(
    ctx: CurrentContext,
    db: DbSession,
    min_score: float = Query(default=0.0, ge=0.0, le=1.0),
    include_unverified: bool = Query(default=False),
    include_non_actionable: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
):
    """Rank opportunities against the org profile. Does not claim formal eligibility.

    By default excludes project_portfolio and other non-actionable record types.
    """
    profile = (
        await db.execute(
            select(StartupProfile).where(StartupProfile.organisation_id == ctx["organisation_id"])
        )
    ).scalar_one_or_none()

    q = select(FundingOpportunity).where(FundingOpportunity.status == "active")
    if not include_unverified:
        q = q.where(FundingOpportunity.verification_status.in_(["verified", "sample"]))
    else:
        q = q.where(FundingOpportunity.verification_status != "rejected")

    opps = list((await db.execute(q.limit(300))).scalars().all())
    if not include_non_actionable:
        opps = [
            o
            for o in opps
            if (getattr(o, "record_type", None) or "other") in ACTIONABLE_RECORD_TYPES
            or (o.verification_status or "") == "sample"
        ]

    ranked = match_many(profile, opps, min_score=min_score)[:limit]
    by_id = {o.id: o for o in opps}

    out: list[MatchOut] = []
    for r in ranked:
        o = by_id.get(r.opportunity_id)
        out.append(
            MatchOut(
                opportunity_id=r.opportunity_id,
                score=r.score,
                band=r.band,
                reasons=[MatchReasonOut(code=x.code, detail=x.detail, weight=x.weight) for x in r.reasons],
                gaps=r.gaps,
                title=o.title if o else None,
                funder=o.funder if o else None,
                verification_status=o.verification_status if o else None,
                opportunity_type=o.opportunity_type if o else None,
                record_type=getattr(o, "record_type", None) if o else None,
                source_url=o.source_url if o else None,
            )
        )
    return out
