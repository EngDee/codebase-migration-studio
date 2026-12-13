"""Platform Admin CMS — global settings. Not available to ordinary founders."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.billing.health import payment_methods_health
from app.config import get_settings
from app.deps import CurrentContext, DbSession, write_audit
from app.models import User
from app.services.settings_store import (
    SETTING_CATALOG,
    get_discovery_allowlist,
    list_settings_public,
    upsert_setting,
)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


async def require_platform_admin(ctx: dict, db) -> User:
    """Platform admins only — org founder role is insufficient for global settings."""
    user = await db.get(User, ctx["user_id"])
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if user.is_platform_admin:
        return user
    # Optional bootstrap list (ops bootstrap only)
    emails = {
        e.strip().lower()
        for e in (get_settings().GRANTPILOT_PLATFORM_ADMIN_EMAILS or "").split(",")
        if e.strip()
    }
    if user.email.lower() in emails:
        user.is_platform_admin = True
        await db.flush()
        return user
    raise HTTPException(
        status_code=403,
        detail="Platform administrator role required for global settings",
    )


class SettingUpdate(BaseModel):
    key: str
    value: str | None = None


class SettingsBulkIn(BaseModel):
    settings: list[SettingUpdate] = Field(default_factory=list)


class AllowlistIn(BaseModel):
    sources: list[dict] = Field(default_factory=list)


@router.get("/payment-methods/health")
async def admin_payment_health(ctx: CurrentContext, db: DbSession):
    await require_platform_admin(ctx, db)
    return payment_methods_health()


@router.get("/settings")
async def get_settings_list(ctx: CurrentContext, db: DbSession):
    await require_platform_admin(ctx, db)
    items = await list_settings_public(db)
    return {"settings": items, "catalog_size": len(SETTING_CATALOG)}


@router.put("/settings")
async def put_settings(body: SettingsBulkIn, ctx: CurrentContext, db: DbSession):
    await require_platform_admin(ctx, db)
    catalog = {m["key"]: m for m in SETTING_CATALOG}
    updated = []
    for item in body.settings:
        meta = catalog.get(item.key)
        if not meta:
            raise HTTPException(status_code=400, detail=f"Unknown setting key: {item.key}")
        await upsert_setting(
            db,
            key=item.key,
            value=item.value,
            is_secret=bool(meta["is_secret"]),
            category=str(meta["category"]),
            updated_by=ctx["user_id"],
        )
        updated.append(item.key)
    await write_audit(
        db,
        "admin.settings.update",
        None,  # platform-level, not tenant-scoped
        ctx["user_id"],
        ",".join(updated),
    )
    await db.commit()
    items = await list_settings_public(db)
    return {"updated": updated, "settings": items}


@router.get("/discovery/allowlist")
async def get_allowlist(ctx: CurrentContext, db: DbSession):
    await require_platform_admin(ctx, db)
    return await get_discovery_allowlist(db)


@router.put("/discovery/allowlist")
async def put_allowlist(body: AllowlistIn, ctx: CurrentContext, db: DbSession):
    await require_platform_admin(ctx, db)
    payload = json.dumps({"version": 1, "sources": body.sources})
    await upsert_setting(
        db,
        key="discovery.allowlist_json",
        value=payload,
        is_secret=False,
        category="discovery",
        updated_by=ctx["user_id"],
    )
    await write_audit(db, "admin.allowlist.update", None, ctx["user_id"], str(len(body.sources)))
    await db.commit()
    return {"status": "ok", "sources": body.sources}
