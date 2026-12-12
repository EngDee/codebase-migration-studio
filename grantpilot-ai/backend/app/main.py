from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.db import get_db, init_db
from app.models import (
    AuditEvent,
    Document,
    FundingOpportunity,
    Membership,
    Organisation,
    SavedOpportunity,
    StartupProfile,
    User,
)
from app.schemas import (
    DocumentOut,
    LoginRequest,
    OpportunityOut,
    RegisterRequest,
    SavedOpportunityIn,
    SavedOpportunityOut,
    StartupProfileIn,
    StartupProfileOut,
    TokenResponse,
)
from app.security import (
    create_access_token,
    get_current_context,
    hash_password,
    verify_password,
)
from app import storage as storage_service

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title="GrantPilot AI API",
    version="0.2.0",
    description="Isolated multi-tenant backend. Not connected to CCAK.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.GRANTPILOT_CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def _audit(
    db: AsyncSession,
    action: str,
    org_id: str | None,
    user_id: str | None,
    detail: str | None = None,
):
    db.add(AuditEvent(organisation_id=org_id, user_id=user_id, action=action, detail=detail))


@app.get("/health")
async def health():
    return {"status": "ok", "service": "grantpilot-ai", "version": "0.2.0"}


@app.post("/api/v1/auth/register", response_model=TokenResponse)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    existing = await db.execute(select(User).where(User.email == body.email.lower()))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    org = Organisation(name=body.organisation_name)
    user = User(
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        full_name=body.full_name,
    )
    db.add(org)
    db.add(user)
    await db.flush()
    db.add(Membership(user_id=user.id, organisation_id=org.id, role="founder"))
    await _audit(db, "auth.register", org.id, user.id)
    await db.commit()

    token = create_access_token(user.id, org.id)
    return TokenResponse(access_token=token, organisation_id=org.id, user_id=user.id)


@app.post("/api/v1/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.email == body.email.lower()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    mem = await db.execute(select(Membership).where(Membership.user_id == user.id).limit(1))
    membership = mem.scalar_one_or_none()
    if not membership:
        raise HTTPException(status_code=403, detail="No organisation membership")

    await _audit(db, "auth.login", membership.organisation_id, user.id)
    await db.commit()
    token = create_access_token(user.id, membership.organisation_id)
    return TokenResponse(
        access_token=token,
        organisation_id=membership.organisation_id,
        user_id=user.id,
    )


@app.get("/api/v1/profile", response_model=StartupProfileOut | None)
async def get_profile(
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(StartupProfile).where(StartupProfile.organisation_id == ctx["organisation_id"])
    )
    return result.scalar_one_or_none()


@app.put("/api/v1/profile", response_model=StartupProfileOut)
async def upsert_profile(
    body: StartupProfileIn,
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    org_id = ctx["organisation_id"]
    result = await db.execute(select(StartupProfile).where(StartupProfile.organisation_id == org_id))
    profile = result.scalar_one_or_none()
    if profile is None:
        profile = StartupProfile(organisation_id=org_id, **body.model_dump())
        db.add(profile)
    else:
        for k, v in body.model_dump().items():
            setattr(profile, k, v)
    await _audit(db, "profile.upsert", org_id, ctx["user_id"], profile.company_name)
    await db.commit()
    await db.refresh(profile)
    return profile


@app.get("/api/v1/opportunities", response_model=list[OpportunityOut])
async def list_opportunities(
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(FundingOpportunity).order_by(FundingOpportunity.title).limit(100))
    return list(result.scalars().all())


@app.get("/api/v1/opportunities/{opportunity_id}", response_model=OpportunityOut)
async def get_opportunity(
    opportunity_id: str,
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    opp = await db.get(FundingOpportunity, opportunity_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Not found")
    return opp


@app.get("/api/v1/saved-opportunities", response_model=list[SavedOpportunityOut])
async def list_saved(
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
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


@app.post("/api/v1/saved-opportunities", response_model=SavedOpportunityOut)
async def save_opportunity(
    body: SavedOpportunityIn,
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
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
    await _audit(db, "saved_opportunity.upsert", org_id, ctx["user_id"], body.opportunity_id)
    await db.commit()
    await db.refresh(row)
    out = SavedOpportunityOut.model_validate(row)
    out.opportunity = OpportunityOut.model_validate(opp)
    return out


@app.delete("/api/v1/saved-opportunities/{saved_id}")
async def delete_saved(
    saved_id: str,
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    org_id = ctx["organisation_id"]
    row = await db.get(SavedOpportunity, saved_id)
    if not row or row.organisation_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")
    await db.delete(row)
    await _audit(db, "saved_opportunity.delete", org_id, ctx["user_id"], saved_id)
    await db.commit()
    return {"status": "deleted"}


@app.get("/api/v1/documents", response_model=list[DocumentOut])
async def list_documents(
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    org_id = ctx["organisation_id"]
    result = await db.execute(
        select(Document).where(Document.organisation_id == org_id).order_by(Document.created_at.desc())
    )
    return list(result.scalars().all())


@app.post("/api/v1/documents", response_model=DocumentOut)
async def upload_document(
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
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
    await _audit(db, "document.upload", org_id, ctx["user_id"], meta["filename"])
    await db.commit()
    await db.refresh(doc)
    return doc


@app.get("/api/v1/documents/{document_id}/download")
async def download_document(
    document_id: str,
    ctx: dict = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    org_id = ctx["organisation_id"]
    doc = await db.get(Document, document_id)
    if not doc or doc.organisation_id != org_id:
        raise HTTPException(status_code=404, detail="Not found")
    path = storage_service.resolve_storage_path(org_id, doc.storage_key)
    await _audit(db, "document.download", org_id, ctx["user_id"], document_id)
    await db.commit()
    return FileResponse(path, filename=doc.filename, media_type=doc.content_type or "application/octet-stream")
