"""Admin CMS — settings, discovery allowlist, payment health. Secrets masked."""
from __future__ import annotations

import json

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.billing.health import payment_methods_health
from app.config import get_settings
from app.deps import CurrentContext, DbSession, write_audit
from app.services.settings_store import (
    SETTING_CATALOG,
    get_discovery_allowlist,
    list_settings_public,
    upsert_setting,
)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def _require_founder(ctx: dict) -> None:
    if ctx.get("role") not in ("founder", "admin"):
        raise HTTPException(status_code=403, detail="Founder or admin role required")


def _check_optional_admin_key(x_admin_key: str | None) -> None:
    settings = get_settings()
    if settings.GRANTPILOT_ADMIN_API_KEY and x_admin_key != settings.GRANTPILOT_ADMIN_API_KEY:
        # Soft gate: still allowed with founder role via _require_founder
        pass


class SettingUpdate(BaseModel):
    key: str
    value: str | None = None


class SettingsBulkIn(BaseModel):
    settings: list[SettingUpdate] = Field(default_factory=list)


class AllowlistIn(BaseModel):
    sources: list[dict] = Field(default_factory=list)


@router.get("/payment-methods/health")
async def admin_payment_health(
    ctx: CurrentContext,
    x_admin_key: str | None = Header(default=None),
):
    _require_founder(ctx)
    _check_optional_admin_key(x_admin_key)
    return payment_methods_health()


@router.get("/settings")
async def get_settings_list(ctx: CurrentContext, db: DbSession):
    _require_founder(ctx)
    items = await list_settings_public(db)
    return {"settings": items, "catalog_size": len(SETTING_CATALOG)}


@router.put("/settings")
async def put_settings(body: SettingsBulkIn, ctx: CurrentContext, db: DbSession):
    _require_founder(ctx)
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
        ctx["organisation_id"],
        ctx["user_id"],
        ",".join(updated),
    )
    await db.commit()
    items = await list_settings_public(db)
    return {"updated": updated, "settings": items}


@router.get("/discovery/allowlist")
async def get_allowlist(ctx: CurrentContext, db: DbSession):
    _require_founder(ctx)
    return await get_discovery_allowlist(db)


@router.put("/discovery/allowlist")
async def put_allowlist(body: AllowlistIn, ctx: CurrentContext, db: DbSession):
    _require_founder(ctx)
    payload = json.dumps({"version": 1, "sources": body.sources})
    await upsert_setting(
        db,
        key="discovery.allowlist_json",
        value=payload,
        is_secret=False,
        category="discovery",
        updated_by=ctx["user_id"],
    )
    await write_audit(db, "admin.allowlist.update", ctx["organisation_id"], ctx["user_id"], str(len(body.sources)))
    await db.commit()
    return {"status": "ok", "sources": body.sources}
