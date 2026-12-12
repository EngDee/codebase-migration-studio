from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.deps import DbSession, write_audit
from app.models import Membership, Organisation, User
from app.schemas import LoginRequest, RegisterRequest, TokenResponse
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse)
async def register(body: RegisterRequest, db: DbSession):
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
    await write_audit(db, "auth.register", org.id, user.id)
    await db.commit()

    token = create_access_token(user.id, org.id)
    return TokenResponse(access_token=token, organisation_id=org.id, user_id=user.id)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: DbSession):
    result = await db.execute(select(User).where(User.email == body.email.lower()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    mem = await db.execute(select(Membership).where(Membership.user_id == user.id).limit(1))
    membership = mem.scalar_one_or_none()
    if not membership:
        raise HTTPException(status_code=403, detail="No organisation membership")

    await write_audit(db, "auth.login", membership.organisation_id, user.id)
    await db.commit()
    token = create_access_token(user.id, membership.organisation_id)
    return TokenResponse(
        access_token=token,
        organisation_id=membership.organisation_id,
        user_id=user.id,
    )
