"""Applications + approval workflow + gated external submit + version freeze."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agents.eligibility import assess_eligibility_from_models
from app.agents.quality import review_draft
from app.agents.schemas import DocumentSnapshot, OpportunitySnapshot, ProfileSnapshot, ProposalDraft
from app.deps import CurrentContext, DbSession, write_audit
from app.models import (
    Application,
    ApprovalToken,
    Document,
    FundingOpportunity,
    StartupProfile,
    User,
)
from app.schemas import ApplicationVersionDetailOut, ApplicationVersionOut, FreezeVersionIn
from app.services.application_evidence import (
    confirmed_facts_for_documents,
    list_application_documents,
    set_application_documents,
)
from app.services.application_versions import (
    freeze_application_version,
    get_version,
    list_versions,
    verify_version_hash,
)
from app.services.evidence import filter_section_evidence_after_edit, validate_evidence_refs
from app.services.evidence_fingerprint import (
    compute_evidence_fingerprint,
    fingerprint_from_draft,
)
from app.services.evidence_object_integrity import verify_evidence_objects
from app.services.model_service import generate_proposal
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
    application_version_id: str = Field(min_length=1)
    package_hash: str = Field(min_length=64, max_length=64)
    to_email: str | None = None
    subject: str | None = None
    body: str | None = None
    reply_to: str | None = None


class ApprovalDecideIn(BaseModel):
    token: str
    decide: str = Field(description="approved or rejected")


class ExternalSubmitIn(BaseModel):
    """R4: human-led submit recording requires exact approved version binding."""

    application_version_id: str = Field(min_length=1)
    package_hash: str = Field(
        min_length=64,
        max_length=64,
        pattern=r"^[0-9a-fA-F]{64}$",
        description="Exact SHA-256 package hash of the approved frozen version",
    )
    note: str | None = None
    submission_reference: str | None = Field(
        default=None,
        description="Funder portal confirmation / tracking number from human-led submit",
    )


class DraftSectionEdit(BaseModel):
    heading: str
    body: str
    sources_used: list[str] = Field(default_factory=lambda: ["profile", "opportunity"])
    gaps: list[str] = Field(default_factory=list)


class SaveDraftIn(BaseModel):
    title: str | None = None
    sections: list[DraftSectionEdit]


class SetApplicationDocumentsIn(BaseModel):
    document_ids: list[str] = Field(default_factory=list)


class ApplicationDocumentOut(BaseModel):
    id: str
    filename: str
    category: str
    content_hash: str | None = None
    size_bytes: int = 0
    content_type: str | None = None


def _gate_or_400(opp: FundingOpportunity, *, for_external_action: bool = False) -> None:
    try:
        assert_opportunity_usable(opp, for_external_action=for_external_action)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _safe_http_url(value: str | None) -> str | None:
    """Return value only when it is an absolute http(s) URL; otherwise None."""
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        parsed = urlparse(raw)
    except Exception:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    if not parsed.netloc:
        return None
    return raw


def _trusted_ids_from_draft(draft: ProposalDraft) -> set[str]:
    ids: set[str] = set()
    for e in draft.evidence_used or []:
        if e.evidence_id and e.kind == "document_fact":
            ids.add(e.evidence_id)
    for section in draft.sections:
        for e in section.evidence or []:
            if e.evidence_id and e.kind == "document_fact":
                ids.add(e.evidence_id)
    return ids


def _assert_evidence_mutable(app: Application) -> None:
    """Reject association changes while an approval is pending or already approved."""
    if app.status in ("pending_approval", "approved", "submitted"):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot change application evidence while status is {app.status}; "
                "reject the pending approval or create a new freeze after returning to draft"
            ),
        )


def _assert_freeze_allowed(app: Application) -> None:
    """R3-C: no new package freeze while pending, approved, or submitted."""
    if app.status in ("pending_approval", "approved", "submitted"):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot freeze a new package while status is {app.status}; "
                "reject the pending approval or wait until the application returns to draft"
            ),
        )
    if app.status not in ("draft", "eligibility", "discovered"):
        raise HTTPException(
            status_code=400,
            detail="Cannot freeze application in current status",
        )


async def _current_evidence_fingerprint(
    db: DbSession,
    *,
    application_id: str,
    organisation_id: str,
) -> tuple[str, list]:
    """Compute fingerprint for current application associations + confirmed facts."""
    app_docs = await list_application_documents(
        db, application_id=application_id, organisation_id=organisation_id
    )
    doc_ids = [d.id for d in app_docs]
    content_hashes = {d.id: d.content_hash for d in app_docs}
    confirmed = await confirmed_facts_for_documents(
        db, organisation_id=organisation_id, document_ids=doc_ids
    )
    fact_ids = [str(f.get("id") or f.get("fact_id") or "") for f in confirmed]
    fp = compute_evidence_fingerprint(
        document_ids=doc_ids,
        content_hashes=content_hashes,
        fact_ids=fact_ids,
    )
    return fp, app_docs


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


@router.get("/{application_id}/documents", response_model=list[ApplicationDocumentOut])
async def list_app_documents(application_id: str, ctx: CurrentContext, db: DbSession):
    """List documents explicitly associated with this application (R3)."""
    org_id = ctx["organisation_id"]
    await get_org_application(db, application_id, org_id)
    docs = await list_application_documents(
        db, application_id=application_id, organisation_id=org_id
    )
    return [
        ApplicationDocumentOut(
            id=d.id,
            filename=d.filename,
            category=d.category,
            content_hash=d.content_hash,
            size_bytes=d.size_bytes or 0,
            content_type=d.content_type,
        )
        for d in docs
    ]


@router.put("/{application_id}/documents", response_model=list[ApplicationDocumentOut])
async def replace_app_documents(
    application_id: str,
    body: SetApplicationDocumentsIn,
    ctx: CurrentContext,
    db: DbSession,
):
    """Replace application evidence associations (R3). Transactional; invalidate draft."""
    org_id = ctx["organisation_id"]
    app = await get_org_application(db, application_id, org_id)
    _assert_evidence_mutable(app)
    await set_application_documents(
        db,
        application_id=application_id,
        organisation_id=org_id,
        document_ids=body.document_ids or [],
    )
    # R3-B: material evidence change invalidates mutable draft and quality
    app.draft_json = None
    app.quality_json = None
    await write_audit(
        db,
        "application.documents_set",
        org_id,
        ctx["user_id"],
        f"{application_id}:count={len(body.document_ids or [])}:draft_invalidated",
    )
    await db.commit()
    docs = await list_application_documents(
        db, application_id=application_id, organisation_id=org_id
    )
    return [
        ApplicationDocumentOut(
            id=d.id,
            filename=d.filename,
            category=d.category,
            content_hash=d.content_hash,
            size_bytes=d.size_bytes or 0,
            content_type=d.content_type,
        )
        for d in docs
    ]


@router.post("/{application_id}/versions", response_model=ApplicationVersionOut)
async def freeze_version(
    application_id: str,
    body: FreezeVersionIn,
    ctx: CurrentContext,
    db: DbSession,
):
    """Freeze an immutable package snapshot (evidence refs + package_hash).

    R3-C: reject while pending_approval / approved / submitted.
    R3-B: require draft fingerprint to match current evidence selection.
    Optional document_ids may only be a subset of already-associated documents;
    they cannot silently expand the selection or bypass empty associations.
    """
    org_id = ctx["organisation_id"]
    app = await get_org_application(db, application_id, org_id)
    _assert_freeze_allowed(app)

    current_fp, app_docs = await _current_evidence_fingerprint(
        db, application_id=application_id, organisation_id=org_id
    )
    if not app_docs:
        raise HTTPException(
            status_code=400,
            detail=(
                "No documents selected for this application. "
                "Associate evidence via PUT /applications/{id}/documents before freeze."
            ),
        )

    draft_obj = None
    if app.draft_json:
        try:
            draft_obj = json.loads(app.draft_json)
        except json.JSONDecodeError:
            draft_obj = None
    draft_fp = fingerprint_from_draft(draft_obj if isinstance(draft_obj, dict) else None)
    if not draft_fp:
        raise HTTPException(
            status_code=400,
            detail="No draft bound to current evidence — run draft generation before freeze",
        )
    if draft_fp != current_fp:
        raise HTTPException(
            status_code=400,
            detail=(
                "Evidence selection fingerprint does not match the draft. "
                "Re-run draft generation after changing application documents."
            ),
        )

    # Optional document_ids: subset of saved associations only (no silent expand)
    freeze_doc_ids = body.document_ids
    if freeze_doc_ids is not None:
        assoc_ids = {d.id for d in app_docs}
        requested = list(dict.fromkeys([d for d in freeze_doc_ids if d]))
        extra = [d for d in requested if d not in assoc_ids]
        if extra:
            raise HTTPException(
                status_code=400,
                detail=(
                    "document_ids includes documents not associated with this application; "
                    "save associations first via PUT /applications/{id}/documents"
                ),
            )
        if not requested:
            raise HTTPException(
                status_code=400,
                detail="document_ids cannot be empty when provided",
            )
        freeze_doc_ids = requested

    version = await freeze_application_version(
        db,
        application=app,
        organisation_id=org_id,
        created_by=ctx["user_id"],
        freeze_note=body.freeze_note,
        declarations=body.declarations,
        document_ids=freeze_doc_ids,
    )
    await write_audit(
        db,
        "application.version_freeze",
        org_id,
        ctx["user_id"],
        f"{version.id}:v{version.version_number}:hash={version.package_hash}:fp={current_fp[:16]}",
    )
    await db.commit()
    await db.refresh(version)
    return version


@router.get("/{application_id}/versions", response_model=list[ApplicationVersionOut])
async def list_application_versions(
    application_id: str, ctx: CurrentContext, db: DbSession
):
    await get_org_application(db, application_id, ctx["organisation_id"])
    return await list_versions(
        db, application_id=application_id, organisation_id=ctx["organisation_id"]
    )


@router.get(
    "/{application_id}/versions/{version_id}",
    response_model=ApplicationVersionDetailOut,
)
async def get_application_version(
    application_id: str, version_id: str, ctx: CurrentContext, db: DbSession
):
    await get_org_application(db, application_id, ctx["organisation_id"])
    version = await get_version(
        db, version_id=version_id, organisation_id=ctx["organisation_id"]
    )
    if version.application_id != application_id:
        raise HTTPException(status_code=404, detail="Application version not found")
    return version


@router.post("/{application_id}/versions/{version_id}/verify-hash")
async def verify_application_version_hash(
    application_id: str, version_id: str, ctx: CurrentContext, db: DbSession
):
    """Verify frozen package *manifest* hash (not underlying file bytes)."""
    await get_org_application(db, application_id, ctx["organisation_id"])
    version = await get_version(
        db, version_id=version_id, organisation_id=ctx["organisation_id"]
    )
    if version.application_id != application_id:
        raise HTTPException(status_code=404, detail="Application version not found")
    result = await verify_version_hash(
        db, version_id=version_id, organisation_id=ctx["organisation_id"]
    )
    return result


@router.post("/{application_id}/versions/{version_id}/verify-objects")
async def verify_application_version_objects(
    application_id: str, version_id: str, ctx: CurrentContext, db: DbSession
):
    """Verify underlying evidence object bytes against frozen content_hash."""
    org_id = ctx["organisation_id"]
    await get_org_application(db, application_id, org_id)
    version = await get_version(db, version_id=version_id, organisation_id=org_id)
    if version.application_id != application_id:
        raise HTTPException(status_code=404, detail="Application version not found")
    result = await verify_evidence_objects(
        db, version_id=version_id, organisation_id=org_id
    )
    await write_audit(
        db,
        "application.version_verify_objects",
        org_id,
        ctx["user_id"],
        f"{version_id}:all_match={result.get('all_match')}",
    )
    await db.commit()
    return result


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
    """Generate proposal from application-scoped evidence only (R3).

    Does not fall back to the organisation document inventory when no
    documents are associated — returns 400 selection-required instead.
    Stores evidence_selection_fingerprint in generation_meta (R3-B).
    """
    org_id = ctx["organisation_id"]
    app = await get_org_application(db, application_id, org_id)
    profile = await db.execute(
        select(StartupProfile).where(StartupProfile.organisation_id == org_id)
    )
    prof = profile.scalar_one_or_none()
    if not prof:
        raise HTTPException(status_code=400, detail="Profile required")
    opp = await db.get(FundingOpportunity, app.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity missing")
    _gate_or_400(opp)

    # R3: application-scoped documents only — never org-wide inventory
    app_docs = await list_application_documents(
        db, application_id=application_id, organisation_id=org_id
    )
    if not app_docs:
        raise HTTPException(
            status_code=400,
            detail=(
                "No documents selected for this application. "
                "Associate evidence via PUT /applications/{id}/documents before drafting."
            ),
        )
    doc_snaps = [
        DocumentSnapshot(filename=d.filename, category=d.category) for d in app_docs
    ]
    doc_ids = [d.id for d in app_docs]
    content_hashes = {d.id: d.content_hash for d in app_docs}
    confirmed = await confirmed_facts_for_documents(
        db, organisation_id=org_id, document_ids=doc_ids
    )
    fact_ids = [str(f.get("id") or f.get("fact_id") or "") for f in confirmed]
    evidence_fp = compute_evidence_fingerprint(
        document_ids=doc_ids,
        content_hashes=content_hashes,
        fact_ids=fact_ids,
    )

    draft = await generate_proposal(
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
        confirmed_facts=confirmed,
    )
    validated = await validate_evidence_refs(db, org_id, draft.evidence_used or [])
    # Drop any evidence refs that point at documents outside the selection
    selected_set = set(doc_ids)
    validated = [
        e for e in validated
        if not getattr(e, "document_id", None) or e.document_id in selected_set
    ]
    draft.evidence_used = validated
    for section in draft.sections:
        section_refs = await validate_evidence_refs(db, org_id, section.evidence or [])
        section.evidence = [
            e for e in section_refs
            if not getattr(e, "document_id", None) or e.document_id in selected_set
        ]
    # R3-B: bind draft to evidence fingerprint
    meta = dict(draft.generation_meta or {}) if getattr(draft, "generation_meta", None) else {}
    meta["evidence_selection_fingerprint"] = evidence_fp
    meta["selected_document_ids"] = sorted(doc_ids)
    draft.generation_meta = meta

    trusted = _trusted_ids_from_draft(draft)
    quality = review_draft(draft, trusted_evidence_ids=trusted)
    app.draft_json = draft.model_dump_json()
    app.quality_json = quality.model_dump_json()
    if app.status == "discovered":
        await advance_application(db, app, "eligibility")
        await advance_application(db, app, "draft")
    elif app.status == "eligibility":
        await advance_application(db, app, "draft")
    await write_audit(
        db,
        "application.draft",
        org_id,
        ctx["user_id"],
        f"{app.id}:mode={draft.mode}:docs={len(app_docs)}:facts={len(confirmed)}:fp={evidence_fp[:16]}",
    )
    await db.commit()
    await db.refresh(app)
    return app


@router.put("/{application_id}/draft", response_model=ApplicationOut)
async def save_draft(
    application_id: str,
    body: SaveDraftIn,
    ctx: CurrentContext,
    db: DbSession,
):
    """Founder section-level edits; preserve valid section evidence or drop unsupported refs."""
    org_id = ctx["organisation_id"]
    app = await get_org_application(db, application_id, org_id)
    if app.status not in ("draft", "eligibility", "pending_approval", "discovered"):
        raise HTTPException(status_code=400, detail="Draft is not editable in current status")

    prev: dict = {}
    if app.draft_json:
        try:
            prev = json.loads(app.draft_json)
        except json.JSONDecodeError:
            prev = {}

    prev_sections = prev.get("sections") or []
    prev_by_heading: dict[str, dict] = {}
    for ps in prev_sections:
        if isinstance(ps, dict) and ps.get("heading"):
            prev_by_heading[str(ps["heading"])] = ps

    sections = []
    for s in body.sections:
        sources = [x for x in s.sources_used if x in ("profile", "opportunity", "document")]
        if not sources:
            sources = ["profile", "opportunity"]
        prev_s = prev_by_heading.get(s.heading) or {}
        prev_body = prev_s.get("body") or ""
        body_text = s.body[:12000]
        preserved = filter_section_evidence_after_edit(
            prev_s.get("evidence") if isinstance(prev_s.get("evidence"), list) else [],
            body_text,
            body_unchanged=(body_text == prev_body),
        )
        validated_refs = await validate_evidence_refs(db, org_id, preserved)
        sections.append(
            {
                "heading": s.heading[:200],
                "body": body_text,
                "sources_used": sources,
                "gaps": s.gaps[:30],
                "evidence": [r.model_dump() for r in validated_refs],
            }
        )

    prev_global = prev.get("evidence_used") or []
    valid_global = await validate_evidence_refs(db, org_id, prev_global)

    # Preserve fingerprint from prior generation_meta
    gen_meta = prev.get("generation_meta") if isinstance(prev.get("generation_meta"), dict) else {}

    draft = {
        "opportunity_id": app.opportunity_id,
        "title": (body.title or prev.get("title") or "Draft")[:500],
        "sections": sections,
        "gaps_summary": prev.get("gaps_summary") or [],
        "instrument_type": prev.get("instrument_type") or "other",
        "agent": "proposal_writer",
        "mode": prev.get("mode") or "deterministic",
        "evidence_used": [r.model_dump() for r in valid_global],
        "generation_meta": gen_meta,
        "edited_by_founder": True,
    }
    try:
        validated = ProposalDraft.model_validate(draft)
        trusted = _trusted_ids_from_draft(validated)
        quality = review_draft(validated, trusted_evidence_ids=trusted)
        app.draft_json = validated.model_dump_json()
        app.quality_json = quality.model_dump_json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid draft: {exc}") from exc

    if app.status in ("discovered", "eligibility"):
        if app.status == "discovered":
            await advance_application(db, app, "eligibility")
        if app.status == "eligibility":
            await advance_application(db, app, "draft")

    await write_audit(
        db, "application.draft_edit", org_id, ctx["user_id"], app.id
    )
    await db.commit()
    await db.refresh(app)
    return app


@router.get("/{application_id}/approval-preview")
async def approval_preview(application_id: str, ctx: CurrentContext, db: DbSession):
    """Founder-facing package before approve: opportunity, eligibility, draft, docs, warnings."""
    org_id = ctx["organisation_id"]
    app = await get_org_application(db, application_id, org_id)
    opp = await db.get(FundingOpportunity, app.opportunity_id)
    # R3: application-scoped documents only
    docs = await list_application_documents(
        db, application_id=application_id, organisation_id=org_id
    )
    pending_tokens = list(
        (
            await db.execute(
                select(ApprovalToken).where(
                    ApprovalToken.application_id == application_id,
                    ApprovalToken.organisation_id == org_id,
                    ApprovalToken.status == "pending",
                )
            )
        ).scalars().all()
    )

    eligibility = json.loads(app.eligibility_json) if app.eligibility_json else None
    draft = json.loads(app.draft_json) if app.draft_json else None
    quality = json.loads(app.quality_json) if app.quality_json else None

    versions = await list_versions(db, application_id=application_id, organisation_id=org_id)

    warnings: list[str] = []
    if opp and opp.verification_status != "verified":
        warnings.append(f"Opportunity verification_status={opp.verification_status}")
    if quality and quality.get("approved_for_pending") is False:
        warnings.append("Quality officer blocked pending approval")
    if not docs:
        warnings.append("No documents associated with this application")

    return {
        "application_id": app.id,
        "status": app.status,
        "opportunity": {
            "id": opp.id if opp else None,
            "title": opp.title if opp else None,
            "funder": opp.funder if opp else None,
            "verification_status": opp.verification_status if opp else None,
            "last_checked_at": opp.last_checked_at.isoformat() if opp and opp.last_checked_at else None,
            "source_url": _safe_http_url(opp.source_url) if opp else None,
            "application_url": _safe_http_url(getattr(opp, "application_url", None)) if opp else None,
        },
        "eligibility": eligibility,
        "draft": draft,
        "quality": quality,
        "documents": [
            {
                "id": d.id,
                "filename": d.filename,
                "category": d.category,
                "content_hash": d.content_hash,
            }
            for d in docs
        ],
        "versions": [
            {
                "id": v.id,
                "version_number": v.version_number,
                "package_hash": v.package_hash,
                "frozen_at": v.frozen_at.isoformat() if getattr(v, "frozen_at", None) else None,
            }
            for v in versions
        ],
        "warnings": warnings,
        "pending_approvals": [
            {
                "token": t.token,
                "action": t.action,
                "expires_at": t.expires_at.isoformat() if t.expires_at else None,
                "application_version_id": t.application_version_id,
                "package_hash": t.package_hash,
            }
            for t in pending_tokens
        ],
        "action_being_approved": pending_tokens[0].action if pending_tokens else "external_submit",
    }


@router.post("/{application_id}/request-approval")
async def request_approval(
    application_id: str,
    body: ApprovalRequestIn,
    ctx: CurrentContext,
    db: DbSession,
):
    """Issue approval token bound to exact frozen version + package_hash (R4)."""
    assert_not_automated_portal_action(body.action)
    app = await get_org_application(db, application_id, ctx["organisation_id"])
    opp = await db.get(FundingOpportunity, app.opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity missing")
    _gate_or_400(opp, for_external_action=True)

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
        application_version_id=body.application_version_id,
        package_hash=body.package_hash,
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
        f"{token.id};version={token.application_version_id};hash={token.package_hash};"
        f"notify={note.status};digest={content_digest or ''}",
    )
    await db.commit()
    return {
        "application_id": app.id,
        "application_status": app.status,
        "token": token.token,
        "action": token.action,
        "application_version_id": token.application_version_id,
        "package_hash": token.package_hash,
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
        "application_version_id": row.application_version_id,
        "package_hash": row.package_hash,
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
        application_version_id=body.application_version_id,
        package_hash=body.package_hash,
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
        f"token={token.id};version={token.application_version_id};"
        f"ref={app.submission_reference or ''};portal_automation=false",
    )
    await db.commit()
    return {
        "status": "submitted",
        "application_id": app.id,
        "detail": "Human-led external submit recorded; no automated portal action performed",
        "submission_reference": app.submission_reference,
        "application_version_id": token.application_version_id,
        "package_hash": token.package_hash,
        "approval_token_status": token.status,
    }
