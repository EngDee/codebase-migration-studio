from fastapi import APIRouter
from sqlalchemy import select

from app.deps import CurrentContext, DbSession, write_audit
from app.models import StartupProfile
from app.schemas import StartupProfileIn, StartupProfileOut

router = APIRouter(prefix="/api/v1/profile", tags=["profile"])


@router.get("", response_model=StartupProfileOut | None)
async def get_profile(ctx: CurrentContext, db: DbSession):
    result = await db.execute(
        select(StartupProfile).where(StartupProfile.organisation_id == ctx["organisation_id"])
    )
    return result.scalar_one_or_none()


@router.put("", response_model=StartupProfileOut)
async def upsert_profile(body: StartupProfileIn, ctx: CurrentContext, db: DbSession):
    org_id = ctx["organisation_id"]
    result = await db.execute(select(StartupProfile).where(StartupProfile.organisation_id == org_id))
    profile = result.scalar_one_or_none()
    if profile is None:
        profile = StartupProfile(organisation_id=org_id, **body.model_dump())
        db.add(profile)
    else:
        for k, v in body.model_dump().items():
            setattr(profile, k, v)
    await write_audit(db, "profile.upsert", org_id, ctx["user_id"], profile.company_name)
    await db.commit()
    await db.refresh(profile)
    return profile
