from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select

from app.config import get_settings
from app.db import set_tenant_guc, set_user_guc
from app.deps import CurrentContext, DbSession, write_audit
from app.models import Membership, Organisation, User
from app.schemas import (
    LoginRequest,
    OrgChoice,
    RegisterRequest,
    SessionResponse,
    SwitchOrgRequest,
)
from app.security import origin_allowed, hash_password, verify_password
from app.services.sessions import (
    SessionRotationError,
    cookie_name,
    cookie_secure,
    create_session,
    load_valid_session,
    revoke_session,
    rotate_session,
    verify_csrf,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _set_session_cookie(response: Response, raw_token: str, max_age: int) -> None:
    response.set_cookie(
        key=cookie_name(),
        value=raw_token,
        max_age=max_age,
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
        path="/",
        # Domain intentionally omitted (__Host- requires this in production)
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=cookie_name(),
        path="/",
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
    )


def _session_max_age() -> int:
    return get_settings().SESSION_ABSOLUTE_MINUTES * 60


def _require_trusted_origin(request: Request) -> None:
    """Browser auth state-changing routes: require explicit trusted Origin (fail-closed)."""
    if not origin_allowed(request):
        raise HTTPException(status_code=403, detail="Untrusted Origin")


@router.post("/register", response_model=SessionResponse)
async def register(body: RegisterRequest, request: Request, response: Response, db: DbSession):
    _require_trusted_origin(request)
    existing = await db.execute(select(User).where(User.email == body.email.lower()))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    org = Organisation(name=body.organisation_name)
    user = User(
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        full_name=body.full_name,
        is_active=True,
    )
    db.add(org)
    db.add(user)
    await db.flush()
    # memberships INSERT requires app.current_org_id under FORCE RLS
    await set_tenant_guc(db, org.id)
    db.add(Membership(user_id=user.id, organisation_id=org.id, role="founder", status="active"))
    issued = await create_session(db, user_id=user.id, organisation_id=org.id)
    await write_audit(db, "auth.register", org.id, user.id)
    await db.commit()

    _set_session_cookie(response, issued.raw_token, _session_max_age())
    return SessionResponse(
        user_id=user.id,
        organisation_id=org.id,
        csrf_token=issued.raw_csrf,
        role="founder",
    )


@router.post("/login")
async def login(body: LoginRequest, request: Request, response: Response, db: DbSession):
    _require_trusted_origin(request)
    result = await db.execute(select(User).where(User.email == body.email.lower()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account suspended")

    # Cross-org membership list before org context exists: user GUC SELECT policy
    await set_user_guc(db, user.id)

    mem_r = await db.execute(
        select(Membership, Organisation)
        .join(Organisation, Organisation.id == Membership.organisation_id)
        .where(Membership.user_id == user.id, Membership.status == "active")
    )
    rows = list(mem_r.all())
    if not rows:
        raise HTTPException(status_code=403, detail="No organisation membership")

    if body.organisation_id:
        match = next((r for r in rows if r[0].organisation_id == body.organisation_id), None)
        if not match:
            raise HTTPException(status_code=403, detail="Not an active member of this organisation")
        membership, org = match
    elif len(rows) == 1:
        membership, org = rows[0]
    else:
        return {
            "status": "organisation_selection_required",
            "organisations": [
                OrgChoice(organisation_id=m.organisation_id, name=o.name, role=m.role).model_dump()
                for m, o in rows
            ],
        }

    await set_tenant_guc(db, membership.organisation_id)
    issued = await create_session(db, user_id=user.id, organisation_id=membership.organisation_id)
    await write_audit(db, "auth.login", membership.organisation_id, user.id)
    await db.commit()

    _set_session_cookie(response, issued.raw_token, _session_max_age())
    return SessionResponse(
        user_id=user.id,
        organisation_id=membership.organisation_id,
        csrf_token=issued.raw_csrf,
        role=membership.role,
    ).model_dump()


@router.post("/logout")
async def logout(request: Request, response: Response, db: DbSession):
    """Revoke server session. Requires trusted Origin; CSRF when a session cookie is present."""
    _require_trusted_origin(request)
    raw = request.cookies.get(cookie_name())
    vs = await load_valid_session(db, raw, touch_activity=False)
    if vs:
        csrf_header = request.headers.get("x-csrf-token") or request.headers.get("X-CSRF-Token")
        if not verify_csrf(vs.session, csrf_header):
            raise HTTPException(status_code=403, detail="CSRF validation failed")
        await revoke_session(db, vs.session.id)
        await write_audit(db, "auth.logout", vs.session.organisation_id, vs.user.id)
        await db.commit()
    _clear_session_cookie(response)
    return {"status": "ok"}


@router.get("/me", response_model=SessionResponse)
async def me(ctx: CurrentContext, request: Request, db: DbSession):
    raw = request.cookies.get(cookie_name())
    vs = await load_valid_session(db, raw, touch_activity=False)
    if not vs:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return SessionResponse(
        user_id=ctx["user_id"],
        organisation_id=ctx["organisation_id"],
        csrf_token="",
        role=ctx["role"],
    )


@router.post("/csrf")
async def post_csrf(request: Request, response: Response, db: DbSession):
    """Issue a new CSRF secret bound to the current session (mutates csrf_token_hash).

    Requires authenticated cookie and trusted Origin. Does **not** require a prior
    CSRF header so the SPA can recover after a full page load. Rotation invalidates
    any previously issued CSRF token for this session.
    """
    _require_trusted_origin(request)
    raw = request.cookies.get(cookie_name())
    vs = await load_valid_session(db, raw, touch_activity=False)
    if not vs:
        raise HTTPException(status_code=401, detail="Not authenticated")
    from app.services.sessions import hash_token, new_secret

    raw_csrf = new_secret(32)
    vs.session.csrf_token_hash = hash_token(raw_csrf)
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"csrf_token": raw_csrf}


@router.get("/csrf")
async def get_csrf_not_allowed():
    """GET must not rotate CSRF material — use POST /auth/csrf."""
    raise HTTPException(
        status_code=405,
        detail="Method Not Allowed; use POST /api/v1/auth/csrf",
        headers={"Allow": "POST", "Cache-Control": "no-store"},
    )


@router.post("/switch-organisation", response_model=SessionResponse)
async def switch_organisation(
    body: SwitchOrgRequest,
    request: Request,
    response: Response,
    ctx: CurrentContext,
    db: DbSession,
):
    # Target membership may be outside current org GUC; allow via user GUC SELECT policy
    await set_user_guc(db, ctx["user_id"])
    mem_r = await db.execute(
        select(Membership).where(
            Membership.user_id == ctx["user_id"],
            Membership.organisation_id == body.organisation_id,
            Membership.status == "active",
        )
    )
    membership = mem_r.scalar_one_or_none()
    if not membership:
        raise HTTPException(status_code=403, detail="Not an active member of this organisation")

    raw = request.cookies.get(cookie_name())
    vs = await load_valid_session(db, raw, touch_activity=False)
    if not vs:
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        issued = await rotate_session(db, old=vs.session, organisation_id=body.organisation_id)
    except SessionRotationError:
        raise HTTPException(status_code=401, detail="Session no longer valid for rotation")
    await set_tenant_guc(db, body.organisation_id)
    await write_audit(db, "auth.switch_org", body.organisation_id, ctx["user_id"])
    await db.commit()
    _set_session_cookie(response, issued.raw_token, _session_max_age())
    return SessionResponse(
        user_id=ctx["user_id"],
        organisation_id=body.organisation_id,
        csrf_token=issued.raw_csrf,
        role=membership.role,
    )
