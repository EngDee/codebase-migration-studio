"""Applications + approval workflow + gated external submit."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agents.eligibility import assess_eligibility_from_models
from app.agents.proposal import draft_proposal
from app.agents.quality import review_draft
from app.agents.schemas import DocumentSnapshot, OpportunitySnapshot, ProfileSnapshot
from app.deps import CurrentContext, DbSession, write_audit
from app.models import Application, Document, FundingOpportunity, StartupProfile, User
from app.services.notifications import (
    notify_founder_approval_decided,
    notify_founder_approval_requested,
)
from app.services.safety import assert_not_automated_portal_action
from app.workflow import (
    advance_application,
    consume_approval_for_external_action,
    create_or_get_application,
    decide_approval,
    get_org_application,
    issue_approval_token,
)

router = APIRouter(prefix="/api/v1/applications", tags=["applications"])


class CreateApplicationIn(BaseModel):
    opportunity_id: str


class ApplicationOut(BaseModel):
    id: str
    organisation_id: str
    opportunity_id: str
    status: str
    eligibility_json: str | None = None
    draft_json: str | None = None
    quality_json: str | None = None

    class Config:
        from_attributes = True


class ApprovalRequestIn(BaseModel):
    action: str = "external_submit"


class ApprovalDecideIn(BaseModel):
    token: str
    decide: str = Field(description="approved or rejected")


class ExternalSubmitIn(BaseModel):
    note: str | None = None


@router.get("", response_model=list[ApplicationOut])
async def list_applications(ctx: CurrentContext, db: DbSession):
    result = await db.execute(
        select(Application).where(Application.organisation_id == ctx["organisation_id"])
    )
    return list(result.scalars().all())


@router.post("", response_model=ApplicationOut)
async def create_application(body: CreateApplicationIn, ctx: CurrentContext, db: DbSession):
    opp = await db.get(FundingOpportunity, body.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    app = await create_or_get_application(
        db,
        organisation_id=ctx["organisation_id"],
        opportunity_id=body.opportunity_id,
        user_id=ctx["user_id"],
    )
    await write_audit(db, "application.create", ctx["organisation_id"], ctx["user_id"], app.id)
    await db.commit()
    await db.refresh(app)
    return app


@router.get("/{application_id}", response_model=ApplicationOut)
async def get_application(application_id: str, ctx: CurrentContext, db: DbSession):
    return await get_org_application(db, application_id, ctx["organisation_id"])


@router.post("/{application_id}/run-eligibility", response_model=ApplicationOut)
async def run_eligibility_step(application_id: str, ctx: CurrentContext, db: DbSession):
    app = await get_org_application(db, application_id, ctx["organisation_id"])
    profile = await db.execute(
        select(StartupProfile).where(StartupProfile.organisation_id == ctx["organisation_id"])
    )
    prof = profile.scalar_one_or_none()
    if not prof:
        raise HTTPException(status_code=400, detail="Profile required")
    opp = await db.get(FundingOpportunity, app.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity missing")

    result = assess_eligibility_from_models(prof, opp)
    app.eligibility_json = result.model_dump_json()
    if app.status == "discovered":
        await advance_application(db, app, "eligibility")
    await write_audit(db, "application.eligibility", ctx["organisation_id"], ctx["user_id"], app.id)
    await db.commit()
    await db.refresh(app)
    return app


@router.post("/{application_id}/run-draft", response_model=ApplicationOut)
async def run_draft_step(application_id: str, ctx: CurrentContext, db: DbSession):
    app = await get_org_application(db, application_id, ctx["organisation_id"])
    profile = await db.execute(
        select(StartupProfile).where(StartupProfile.organisation_id == ctx["organisation_id"])
    )
    prof = profile.scalar_one_or_none()
    if not prof:
        raise HTTPException(status_code=400, detail="Profile required")
    opp = await db.get(FundingOpportunity, app.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity missing")
    docs = await db.execute(select(Document).where(Document.organisation_id == ctx["organisation_id"]))
    doc_snaps = [DocumentSnapshot(filename=d.filename, category=d.category) for d in docs.scalars().all()]

    draft = draft_proposal(
        ProfileSnapshot(
            company_name=prof.company_name,
            country=prof.country,
            sector=prof.sector,
            stage=prof.stage,
            summary=prof.summary,
        ),
        OpportunitySnapshot(
            id=opp.id,
            title=opp.title,
            funder=opp.funder,
            opportunity_type=opp.opportunity_type,
            summary=opp.summary,
            source_url=opp.source_url,
            verification_status=opp.verification_status,
            countries=opp.countries,
            sectors=opp.sectors,
            eligibility_text=opp.eligibility_text,
        ),
        doc_snaps,
    )
    quality = review_draft(draft)
    app.draft_json = draft.model_dump_json()
    app.quality_json = quality.model_dump_json()
    if app.status == "discovered":
        await advance_application(db, app, "eligibility")
        await advance_application(db, app, "draft")
    elif app.status == "eligibility":
        await advance_application(db, app, "draft")
    await write_audit(db, "application.draft", ctx["organisation_id"], ctx["user_id"], app.id)
    await db.commit()
    await db.refresh(app)
    return app


@router.post("/{application_id}/request-approval")
async def request_approval(
    application_id: str,
    body: ApprovalRequestIn,
    ctx: CurrentContext,
    db: DbSession,
):
    try:
        assert_not_automated_portal_action(body.action)
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    app = await get_org_application(db, application_id, ctx["organisation_id"])
    if app.quality_json:
        quality = json.loads(app.quality_json)
        if quality.get("approved_for_pending") is False:
            raise HTTPException(
                status_code=400,
                detail="Quality Officer blocked pending_approval — resolve fabrication flags first",
            )
    if app.status not in ("draft", "pending_approval"):
        raise HTTPException(status_code=400, detail="Application must be in draft to request approval")

    token = await issue_approval_token(
        db,
        application=app,
        action=body.action,
        requested_by=ctx["user_id"],
    )
    note = await notify_founder_approval_requested(
        db,
        organisation_id=ctx["organisation_id"],
        user_id=ctx["user_id"],
        application_id=app.id,
        action=token.action,
        token_hint=token.token,
        expires_at=token.expires_at.isoformat() if token.expires_at else None,
    )
    await write_audit(
        db,
        "application.request_approval",
        ctx["organisation_id"],
        ctx["user_id"],
        f"{token.id};notify={note.status}",
    )
    await db.commit()
    return {
        "application_id": app.id,
        "application_status": app.status,
        "token": token.token,
        "action": token.action,
        "expires_at": token.expires_at.isoformat() if token.expires_at else None,
        "founder_notification": {
            "status": note.status,
            "detail": note.detail,
            "channel": note.channel,
        },
    }


@router.post("/approvals/decide")
async def approval_decide(body: ApprovalDecideIn, ctx: CurrentContext, db: DbSession):
    row = await decide_approval(
        db,
        token_value=body.token,
        organisation_id=ctx["organisation_id"],
        decide=body.decide,
        decided_by=ctx["user_id"],
    )
    user = await db.get(User, ctx["user_id"]) if ctx.get("user_id") else None
    if user and user.email:
        notify_founder_approval_decided(
            to_email=user.email,
            application_id=row.application_id,
            decision=body.decide,
        )
    await write_audit(
        db,
        f"application.approval_{body.decide}",
        ctx["organisation_id"],
        ctx["user_id"],
        row.application_id,
    )
    await db.commit()
    app = await db.get(Application, row.application_id)
    return {
        "token_status": row.status,
        "application_id": row.application_id,
        "application_status": app.status if app else None,
    }


@router.post("/{application_id}/external-submit")
async def external_submit(
    application_id: str,
    body: ExternalSubmitIn,
    ctx: CurrentContext,
    db: DbSession,
):
    """Record human-led submit only after approved token consumed — no portal automation."""
    assert_not_automated_portal_action("portal_submit")  # documents intent; raises if misused
    token = await consume_approval_for_external_action(
        db,
        application_id=application_id,
        organisation_id=ctx["organisation_id"],
        action="external_submit",
    )
    app = await get_org_application(db, application_id, ctx["organisation_id"])
    await advance_application(db, app, "submitted")
    await write_audit(
        db,
        "application.external_submit",
        ctx["organisation_id"],
        ctx["user_id"],
        f"token={token.id};note={body.note or ''};portal_automation=false",
    )
    await db.commit()
    return {
        "status": "submitted",
        "application_id": app.id,
        "approval_token_id": token.id,
        "approval_token_status": "consumed",
        "portal_automation": False,
        "detail": (
            "Recorded as submitted after founder approval token was consumed. "
            "No automated portal submit — founder completes any funder site steps manually."
        ),
    }
