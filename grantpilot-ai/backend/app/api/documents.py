from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app import storage as storage_service
from app.deps import CurrentContext, DbSession, write_audit
from app.models import Document
from app.schemas import DocumentOut

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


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
    )
    db.add(doc)
    await write_audit(db, "document.upload", org_id, ctx["user_id"], meta["filename"])
    await db.commit()
    await db.refresh(doc)
    return doc


@router.get("/{document_id}/download")
async def download_document(document_id: str, ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    doc = await db.get(Document, document_id)
    if not doc or doc.organisation_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")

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
