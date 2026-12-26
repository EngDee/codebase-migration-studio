from datetime import datetime, timezone

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import storage as storage_service
from app.config import get_settings
from app.deps import CurrentContext, DbSession, write_audit
from app.models import Application, ApplicationDocument, Document, DocumentFact
from app.rbac import require_role
from app.schemas import DocumentFactOut, DocumentOut
from app.services.application_versions import lock_application
from app.services.document_facts import EXTRACTOR_VERSION, extract_facts_from_bytes
from app.services.document_scan_jobs import dispatch_scan_task, enqueue_document_scan
from app.services.upload_scan import (
    apply_scan_result,
    initial_scan_status,
    is_production_env,
    require_document_available,
    upload_scan_enabled,
)

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])

IMPORTANT_FACT_KEYS = frozenset(
    {
        "registration_number",
        "financial_figure",
        "partnership",
        "year_founded",
    }
)


class ConfirmFactBody(BaseModel):
    status: str = Field(pattern="^(confirmed|rejected)$")


class TestApplyScanBody(BaseModel):
    """Test-only: record a scan outcome. Not a production scanner."""

    clean: bool
    result: str | None = None


@router.get("", response_model=list[DocumentOut])
async def list_documents(ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    result = await db.execute(
        select(Document)
        .where(Document.organisation_id == org_id)
        .order_by(Document.created_at.desc())
    )
    return list(result.scalars().all())


@router.post("", response_model=DocumentOut)
async def upload_document(
    ctx: CurrentContext,
    db: DbSession,
    file: UploadFile = File(...),
    category: str = Form("other"),
):
    require_role(ctx, "document_upload")
    org_id = ctx["organisation_id"]
    meta = await storage_service.save_upload(org_id, file, category=category)
    doc = Document(
        id=meta["id"],
        organisation_id=org_id,
        uploaded_by=ctx["user_id"],
        filename=meta["filename"],
        content_type=meta["content_type"],
        category=meta["category"],
        size_bytes=meta["size_bytes"],
        storage_key=meta["storage_key"],
        content_hash=meta.get("content_hash"),
        scan_status=initial_scan_status(),
    )
    db.add(doc)
    await write_audit(db, "document.upload", org_id, ctx["user_id"], meta["filename"])

    scan_job_id = None
    if is_production_env() or upload_scan_enabled():
        job = await enqueue_document_scan(db, document=doc, organisation_id=org_id)
        scan_job_id = job.id

    await db.commit()
    await db.refresh(doc)

    if scan_job_id:
        dispatch_scan_task(scan_job_id, org_id)

    return doc


@router.get("/{document_id}/download")
async def download_document(document_id: str, ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    doc = await db.get(Document, document_id)
    if not doc or doc.organisation_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")

    require_document_available(doc, action="download")

    opened = storage_service.open_download(
        org_id,
        doc.storage_key,
        filename=doc.filename,
        content_type=doc.content_type,
    )
    await write_audit(db, "document.download", org_id, ctx["user_id"], document_id)
    await db.commit()

    headers = {
        "Content-Disposition": f'attachment; filename="{doc.filename}"',
        "Content-Length": str(opened.size_bytes),
    }
    return StreamingResponse(
        opened.body,
        media_type=opened.content_type or "application/octet-stream",
        headers=headers,
    )


@router.post("/{document_id}/extract", response_model=list[DocumentFactOut])
async def extract_document_facts(document_id: str, ctx: CurrentContext, db: DbSession):
    """Run text-layer extraction; store pending facts for founder review."""
    require_role(ctx, "document_upload")
    org_id = ctx["organisation_id"]
    doc = await db.get(Document, document_id)
    if not doc or doc.organisation_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")

    require_document_available(doc, action="extract")

    data = storage_service.get_backend().get_bytes(org_id, doc.storage_key)
    extracted = extract_facts_from_bytes(
        data, content_type=doc.content_type, filename=doc.filename
    )

    existing = (
        await db.execute(
            select(DocumentFact).where(
                DocumentFact.document_id == document_id,
                DocumentFact.organisation_id == org_id,
                DocumentFact.status == "pending",
            )
        )
    ).scalars().all()
    for row in existing:
        await db.delete(row)

    created: list[DocumentFact] = []
    for fact in extracted:
        row = DocumentFact(
            organisation_id=org_id,
            document_id=document_id,
            fact_key=fact.fact_key,
            fact_value=fact.fact_value,
            page_ref=fact.page_ref,
            excerpt=fact.excerpt,
            confidence=fact.confidence,
            status="pending",
            extractor_version=EXTRACTOR_VERSION,
        )
        db.add(row)
        created.append(row)

    await write_audit(
        db,
        "document.extract",
        org_id,
        ctx["user_id"],
        f"{document_id}:facts={len(created)}",
    )
    await db.commit()
    for row in created:
        await db.refresh(row)
    return created


@router.post("/{document_id}/test-apply-scan", response_model=DocumentOut)
async def test_apply_scan(
    document_id: str,
    body: TestApplyScanBody,
    ctx: CurrentContext,
    db: DbSession,
):
    """Test-only: record a scan outcome. Disabled outside GRANTPILOT_ENV=test."""
    if get_settings().normalized_env() != "test":
        raise HTTPException(status_code=404, detail="Not found")
    require_role(ctx, "document_upload")
    org_id = ctx["organisation_id"]
    doc = await db.get(Document, document_id)
    if not doc or doc.organisation_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")
    apply_scan_result(doc, clean=body.clean, result=body.result)
    await write_audit(
        db,
        "document.test_apply_scan",
        org_id,
        ctx["user_id"],
        f"{document_id}:{doc.scan_status}:{doc.scan_result}",
    )
    await db.commit()
    await db.refresh(doc)
    return doc


@router.get("/{document_id}/facts", response_model=list[DocumentFactOut])
async def list_document_facts(document_id: str, ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    doc = await db.get(Document, document_id)
    if not doc or doc.organisation_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")
    rows = (
        await db.execute(
            select(DocumentFact)
            .where(
                DocumentFact.document_id == document_id,
                DocumentFact.organisation_id == org_id,
            )
            .order_by(DocumentFact.created_at.desc())
        )
    ).scalars().all()
    return list(rows)


@router.post("/facts/{fact_id}/confirm", response_model=DocumentFactOut)
async def confirm_document_fact(
    fact_id: str, body: ConfirmFactBody, ctx: CurrentContext, db: DbSession
):
    """Founder confirms or rejects an extracted fact (required for important keys).

    S2A-FI-01: documents may be associated with multiple applications. Lock every
    associated application row and refuse mutation when any is non-mutable so a
    concurrent freeze cannot capture an inconsistent fact state.
    """
    require_role(ctx, "evidence_confirm")
    org_id = ctx["organisation_id"]
    fact = await db.get(DocumentFact, fact_id)
    if not fact or fact.organisation_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")

    app_ids = list(
        (
            await db.execute(
                select(ApplicationDocument.application_id).where(
                    ApplicationDocument.document_id == fact.document_id,
                    ApplicationDocument.organisation_id == org_id,
                )
            )
        ).scalars().all()
    )
    for app_id in sorted(set(app_ids)):
        app = await lock_application(db, app_id, org_id)
        if app.status in ("pending_approval", "approved", "submitted"):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Cannot change fact confirmation while application {app_id} "
                    f"status is {app.status}; reject pending approval or return to draft first"
                ),
            )

    fact.status = body.status
    fact.confirmed_by = ctx["user_id"]
    fact.confirmed_at = datetime.now(timezone.utc)
    await write_audit(
        db,
        "document.fact_confirm",
        org_id,
        ctx["user_id"],
        f"{fact_id}:{body.status}:{fact.fact_key}",
    )
    await db.commit()
    await db.refresh(fact)
    return fact


@router.get("/facts/confirmed", response_model=list[DocumentFactOut])
async def list_confirmed_facts(ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    rows = (
        await db.execute(
            select(DocumentFact)
            .where(
                DocumentFact.organisation_id == org_id,
                DocumentFact.status == "confirmed",
            )
            .order_by(DocumentFact.confirmed_at.desc())
        )
    ).scalars().all()
    return list(rows)
