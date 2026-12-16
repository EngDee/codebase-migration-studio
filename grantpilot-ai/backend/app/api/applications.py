"""Applications + approval workflow + gated external submit."""
from __future__ import annotations

import json
from datetime import datetime, timezone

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
from app.services.opportunity_gate import assert_opportunity_usable
from app.services.outbox import build_final_funder_message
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
    submission_reference: str | None = None
    submission_notes: str | None = None
    submitted_at: datetime | None = None

    class Config:
        from_attributes = True


class ApprovalRequestIn(BaseModel):
    action: str = "external_submit"
    to_email: str | None = None
    subject: str | None = None
    body: str | None = None
    reply_to: str | None = None


class ApprovalDecideIn(BaseModel):
    token: str
    decide: str = Field(description="approved or rejected")


class ExternalSubmitIn(BaseModel):
    note: str | None = None
    submission_reference: str | None = Field(
        default=None,
        description="Funder portal confirmation / tracking number from human-led submit",
    )


def _gate_or_400(opp: FundingOpportunity, *, for_external_action: bool = False) -> None:
    try:
        assert_opportunity_usable(opp, for_external_action=for_external_action)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
    _gate_or_400(opp)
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
    _gate_or_400(opp)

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
    _gate_or_400(opp)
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
    opp = await db.get(FundingOpportunity, app.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity missing")
    for_ext = body.action in ("send_funder_email", "external_submit")
    _gate_or_400(opp, for_external_action=for_ext)

    if app.quality_json:
        quality = json.loads(app.quality_json)
        if quality.get("approved_for_pending") is False:
            raise HTTPException(
                status_code=400,
                detail="Quality Officer blocked pending_approval — resolve fabrication flags first",
            )
    if app.status not in ("draft", "pending_approval"):
        raise HTTPException(status_code=400, detail="Application must be in draft to request approval")

    message_preview = None
    content_digest = None
    if body.action == "send_funder_email":
        if not (body.to_email and body.subject and body.body):
            raise HTTPException(
                status_code=400,
                detail="send_funder_email requires to_email, subject, and body at approval-request time",
            )
        if "submitted on your behalf" in (body.subject or "").lower():
            raise HTTPException(status_code=400, detail="Subject must not claim automated submission")

        final = build_final_funder_message(
            to_email=body.to_email,
            subject=body.subject,
            user_body=body.body,
            reply_to=body.reply_to,
            opportunity_title=opp.title if opp else None,
        )
        message_preview = {
            "to_email": final["to_email"],
            "reply_to": final["reply_to"],
            "subject": final["subject"],
            "body": final["body"],
            "user_body": final["user_body"],
            "footer": final["footer"],
        }
        content_digest = final["content_digest"]

    token = await issue_approval_token(
        db,
        application=app,
        action=body.action,
        requested_by=ctx["user_id"],
        content_digest=content_digest,
        message_preview=message_preview,
    )
    note = await notify_founder_approval_requested(
        db,
        organisation_id=ctx["organisation_id"],
        user_id=ctx["user_id"],
        application_id=app.id,
        action=token.action,
        token_hint=token.token,
        expires_at=token.expires_at.isoformat() if token.expires_at else None,
        message_preview=message_preview,
    )
    await write_audit(
        db,
        "application.request_approval",
        ctx["organisation_id"],
        ctx["user_id"],
        f"{token.id};notify={note.status};digest={content_digest or ''}",
    )
    await db.commit()
    return {
        "application_id": app.id,
        "application_status": app.status,
        "token": token.token,
        "action": token.action,
        "expires_at": token.expires_at.isoformat() if token.expires_at else None,
        "message_preview": message_preview,
        "content_digest": content_digest,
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
        "message_preview": json.loads(row.message_preview_json) if row.message_preview_json else None,
        "content_digest": row.content_digest,
    }


@router.post("/{application_id}/external-submit")
async def external_submit(
    application_id: str,
    body: ExternalSubmitIn,
    ctx: CurrentContext,
    db: DbSession,
):
    """Record human-led submit only after approved token consumed — no portal automation."""
    app = await get_org_application(db, application_id, ctx["organisation_id"])
    opp = await db.get(FundingOpportunity, app.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity missing")
    _gate_or_400(opp, for_external_action=True)

    token = await consume_approval_for_external_action(
        db,
        application_id=application_id,
        organisation_id=ctx["organisation_id"],
        action="external_submit",
    )
    await advance_application(db, app, "submitted")
    app.submission_reference = (body.submission_reference or "").strip() or None
    app.submission_notes = (body.note or "").strip() or None
    app.submitted_at = datetime.now(timezone.utc)
    await write_audit(
        db,
        "application.external_submit",
        ctx["organisation_id"],
        ctx["user_id"],
        f"token={token.id};ref={app.submission_reference or ''};portal_automation=false",
    )
    await db.commit()
    await db.refresh(app)
    return {
        "status": "submitted",
        "application_id": app.id,
        "approval_token_id": token.id,
        "approval_token_status": "consumed",
        "submission_reference": app.submission_reference,
        "submitted_at": app.submitted_at.isoformat() if app.submitted_at else None,
        "portal_automation": False,
        "detail": (
            "Recorded as submitted after founder approval token was consumed. "
            "No automated portal submit — founder completes any funder site steps manually."
        ),
    }
