"""Human verification queue for discovered opportunities."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.admin import require_platform_admin
from app.deps import CurrentContext, DbSession, write_audit
from app.discovery.registry import ACTIONABLE_RECORD_TYPES
from app.models import FundingOpportunity
from app.services.source_evidence import list_evidence_history, record_verification_decision

router = APIRouter(prefix="/api/v1/admin/verification", tags=["verification"])


class VerifyDecision(BaseModel):
    decision: str = Field(description="verified | rejected | needs_evidence")
    notes: str | None = None
    # Checklist — required when decision=verified for actionable types
    official_source_ok: bool | None = None
    official_page_ok: bool | None = None
    applications_open: bool | None = None
    deadline_checked: bool | None = None
    eligibility_checked: bool | None = None
    instrument_checked: bool | None = None
    application_route_checked: bool | None = None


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
                "application_url": r.application_url,
                "opportunity_type": r.opportunity_type,
                "record_type": getattr(r, "record_type", None),
                "summary": r.summary,
                "deadline": r.deadline.isoformat() if r.deadline else None,
                "countries": r.countries,
                "sectors": r.sectors,
                "verification_status": r.verification_status,
                "evidence_json": r.evidence_json,
                "last_checked_at": r.last_checked_at.isoformat() if r.last_checked_at else None,
            }
            for r in rows
        ],
        "count": len(rows),
        "status_filter": status,
    }


@router.get("/queue/{opportunity_id}/evidence")
async def opportunity_evidence_history(
    opportunity_id: str,
    ctx: CurrentContext,
    db: DbSession,
):
    """List append-only source evidence versions (never rewritten)."""
    await require_platform_admin(ctx, db)
    opp = await db.get(FundingOpportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    rows = await list_evidence_history(db, opportunity_id)
    return {
        "opportunity_id": opportunity_id,
        "items": [
            {
                "id": e.id,
                "version_number": e.version_number,
                "supersedes_id": e.supersedes_id,
                "source_url": e.source_url,
                "retrieved_at": e.retrieved_at.isoformat() if e.retrieved_at else None,
                "content_hash": e.content_hash,
                "extractor_version": e.extractor_version,
                "verification_decision": e.verification_decision,
                "verified_by": e.verified_by,
                "verified_at": e.verified_at.isoformat() if e.verified_at else None,
                "verification_notes": e.verification_notes,
                "effective_from": e.effective_from.isoformat() if e.effective_from else None,
                "effective_until": e.effective_until.isoformat() if e.effective_until else None,
            }
            for e in rows
        ],
        "count": len(rows),
    }


@router.post("/queue/{opportunity_id}")
async def decide_verification(
    opportunity_id: str,
    body: VerifyDecision,
    ctx: CurrentContext,
    db: DbSession,
):
    await require_platform_admin(ctx, db)
    if body.decision not in ("verified", "rejected", "needs_evidence"):
        raise HTTPException(
            status_code=400, detail="decision must be verified, rejected, or needs_evidence"
        )

    opp = await db.get(FundingOpportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    if body.decision == "verified":
        if not (opp.source_url and opp.source_url.strip()):
            raise HTTPException(status_code=400, detail="Cannot verify without source_url")
        rt = (getattr(opp, "record_type", None) or "other").lower()
        if rt in ACTIONABLE_RECORD_TYPES:
            checks = [
                body.official_source_ok,
                body.official_page_ok,
                body.applications_open,
                body.deadline_checked,
                body.eligibility_checked,
                body.instrument_checked,
                body.application_route_checked,
            ]
            if not all(checks):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Verifying an actionable open_call/funding_programme requires checklist: "
                        "official_source_ok, official_page_ok, applications_open, deadline_checked, "
                        "eligibility_checked, instrument_checked, application_route_checked"
                    ),
                )

    status_map = {
        "verified": "verified",
        "rejected": "rejected",
        "needs_evidence": "needs_evidence",
    }
    opp.verification_status = status_map[body.decision]
    opp.verified_by = ctx["user_id"]
    opp.verified_at = datetime.now(timezone.utc)
    opp.verification_notes = body.notes

    # S1-04: append immutable evidence version (never rewrite prior rows).
    checklist = {
        "official_source_ok": body.official_source_ok,
        "official_page_ok": body.official_page_ok,
        "applications_open": body.applications_open,
        "deadline_checked": body.deadline_checked,
        "eligibility_checked": body.eligibility_checked,
        "instrument_checked": body.instrument_checked,
        "application_route_checked": body.application_route_checked,
    }
    evidence = await record_verification_decision(
        db,
        opportunity_id=opportunity_id,
        source_url=opp.source_url or "",
        decision=body.decision,
        actor_user_id=ctx["user_id"],
        notes=body.notes,
        checklist=checklist,
        content_hash=getattr(opp, "content_fingerprint", None),
        captured_representation=getattr(opp, "evidence_json", None),
    )

    await write_audit(
        db,
        f"verification.{body.decision}",
        None,
        ctx["user_id"],
        f"opp={opportunity_id};record_type={getattr(opp, 'record_type', None)};evidence={evidence.id};v={evidence.version_number}",
    )
    await db.commit()
    return {
        "id": opp.id,
        "verification_status": opp.verification_status,
        "record_type": getattr(opp, "record_type", None),
        "verified_at": opp.verified_at.isoformat() if opp.verified_at else None,
        "source_evidence_id": evidence.id,
        "source_evidence_version": evidence.version_number,
    }
