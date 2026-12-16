"""Agent endpoints — eligibility, proposal draft, quality review."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agents.eligibility import assess_eligibility_from_models
from app.agents.quality import review_draft
from app.agents.schemas import (
    DocumentSnapshot,
    EligibilityResult,
    OpportunitySnapshot,
    ProfileSnapshot,
    ProposalDraft,
    QualityReview,
)
from app.deps import CurrentContext, DbSession, write_audit
from app.models import Document, DocumentFact, FundingOpportunity, StartupProfile
from app.services.model_service import generate_proposal
from app.services.opportunity_gate import assert_opportunity_usable

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])


class OpportunityRequest(BaseModel):
    opportunity_id: str = Field(min_length=1)


class ProposalRequest(BaseModel):
    opportunity_id: str = Field(min_length=1)


class QualityRequest(BaseModel):
    draft: ProposalDraft


async def _load_profile(db, org_id: str) -> StartupProfile:
    result = await db.execute(select(StartupProfile).where(StartupProfile.organisation_id == org_id))
    profile = result.scalar_one_or_none()
    if not profile:
        raise HTTPException(status_code=400, detail="Save a startup profile before running agents")
    return profile


async def _load_opportunity(db, opportunity_id: str) -> FundingOpportunity:
    opp = await db.get(FundingOpportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    return opp


def _gate_or_400(opp: FundingOpportunity, *, for_external_action: bool = False) -> None:
    try:
        assert_opportunity_usable(opp, for_external_action=for_external_action)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _profile_snap(p: StartupProfile) -> ProfileSnapshot:
    return ProfileSnapshot(
        company_name=p.company_name,
        country=p.country,
        sector=p.sector,
        stage=p.stage,
        summary=p.summary,
    )


def _opp_snap(o: FundingOpportunity) -> OpportunitySnapshot:
    return OpportunitySnapshot(
        id=o.id,
        title=o.title,
        funder=o.funder,
        opportunity_type=o.opportunity_type,
        summary=o.summary,
        source_url=o.source_url,
        verification_status=o.verification_status,
        countries=o.countries,
        sectors=o.sectors,
        eligibility_text=o.eligibility_text,
    )


@router.post("/eligibility", response_model=EligibilityResult)
async def run_eligibility(body: OpportunityRequest, ctx: CurrentContext, db: DbSession):
    profile = await _load_profile(db, ctx["organisation_id"])
    opp = await _load_opportunity(db, body.opportunity_id)
    _gate_or_400(opp)
    result = assess_eligibility_from_models(profile, opp)
    await write_audit(
        db,
        "agent.eligibility",
        ctx["organisation_id"],
        ctx["user_id"],
        f"{opp.id}:{result.overall_status}:{result.score}:match={result.match_score}",
    )
    await db.commit()
    return result


@router.post("/proposal", response_model=ProposalDraft)
async def run_proposal(body: ProposalRequest, ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    profile = await _load_profile(db, org_id)
    opp = await _load_opportunity(db, body.opportunity_id)
    _gate_or_400(opp)
    docs_result = await db.execute(select(Document).where(Document.organisation_id == org_id))
    docs = [
        DocumentSnapshot(filename=d.filename, category=d.category)
        for d in docs_result.scalars().all()
    ]
    facts_result = await db.execute(
        select(DocumentFact).where(
            DocumentFact.organisation_id == org_id,
            DocumentFact.status == "confirmed",
        )
    )
    confirmed_facts = [
        {
            "id": f.id,
            "fact_id": f.id,
            "evidence_id": f.id,
            "fact_key": f.fact_key,
            "fact_value": f.fact_value,
            "page_ref": f.page_ref,
            "page_ref_approximate": bool(
                f.page_ref and str(f.page_ref).startswith("approx_")
            ),
            "excerpt": f.excerpt,
            "document_id": f.document_id,
            "confirmed_by": f.confirmed_by,
        }
        for f in facts_result.scalars().all()
    ]
    draft = await generate_proposal(
        _profile_snap(profile),
        _opp_snap(opp),
        docs,
        confirmed_facts=confirmed_facts,
    )
    await write_audit(
        db,
        "agent.proposal",
        org_id,
        ctx["user_id"],
        f"{opp.id}:mode={draft.mode}:facts={len(confirmed_facts)}",
    )
    await db.commit()
    return draft


@router.post("/quality", response_model=QualityReview)
async def run_quality(body: QualityRequest, ctx: CurrentContext, db: DbSession):
    review = review_draft(body.draft)
    await write_audit(
        db,
        "agent.quality",
        ctx["organisation_id"],
        ctx["user_id"],
        f"pending={review.approved_for_pending};risk={review.risk_level}",
    )
    await db.commit()
    return review
