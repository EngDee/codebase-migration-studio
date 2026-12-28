"""Platform Admin CMS — global settings. Not available to ordinary founders."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.billing.health import payment_methods_health
from app.config import get_settings
from app.deps import CurrentContext, DbSession, write_audit
from app.models import Document, ScanRun, User
from app.services.outbox import outbox_operational_stats
from app.services.settings_store import (
    SETTING_CATALOG,
    get_discovery_allowlist,
    list_settings_public,
    upsert_setting,
)
from app.services.trust_revocation import revoke_document_trust

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


async def require_platform_admin(ctx: dict, db) -> User:
    """Platform admins only — org founder role is insufficient for global settings."""
    user = await db.get(User, ctx["user_id"])
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if user.is_platform_admin:
        return user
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


class RevokeTrustIn(BaseModel):
    reason: str = Field(min_length=1, max_length=255)
    organisation_id: str = Field(min_length=1, max_length=36)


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
        None,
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


@router.post("/documents/{document_id}/revoke-trust")
async def admin_revoke_document_trust(
    document_id: str,
    body: RevokeTrustIn,
    ctx: CurrentContext,
    db: DbSession,
):
    """Platform-admin only: revoke document trust and invalidate approvals."""
    await require_platform_admin(ctx, db)
    reason = (body.reason or "").strip()
    if not reason:
        raise HTTPException(status_code=400, detail="reason is required")

    # Lock document row for concurrent revoke / consume races.
    result = await db.execute(
        select(Document)
        .where(
            Document.id == document_id,
            Document.organisation_id == body.organisation_id,
        )
        .with_for_update()
    )
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    try:
        summary = await revoke_document_trust(
            db,
            document=doc,
            reason=reason,
            actor_user_id=ctx["user_id"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await write_audit(
        db,
        "admin.document.trust_revoke",
        body.organisation_id,
        ctx["user_id"],
        (
            f"{document_id}:first={summary.get('first_revocation')}"
            f":tokens={summary.get('approval_tokens_revoked')}"
            f":drafts={len(summary.get('applications_returned_to_draft') or [])}"
            f":post_submit={len(summary.get('post_submission_incidents') or [])}"
            f":reason={summary.get('reason')}"
        ),
    )
    await db.commit()
    return summary


@router.get("/ops/status")
async def ops_status(ctx: CurrentContext, db: DbSession):
    """Operational visibility — counts and timestamps only.

    Never returns email bodies, credentials, approval tokens, or digests.
    """
    await require_platform_admin(ctx, db)
    outbox = await outbox_operational_stats(db)

    last_scan = (
        await db.execute(select(ScanRun).order_by(ScanRun.started_at.desc()).limit(1))
    ).scalar_one_or_none()

    from app.workers import last_worker_activity

    scan_payload = None
    if last_scan:
        scan_payload = {
            "id": last_scan.id,
            "mode": last_scan.mode,
            "status": last_scan.status,
            "region": last_scan.region,
            "started_at": last_scan.started_at.isoformat() if last_scan.started_at else None,
            "finished_at": last_scan.finished_at.isoformat() if last_scan.finished_at else None,
            "sources_scanned": last_scan.sources_scanned,
            "sources_ok": last_scan.sources_ok,
            "sources_failed": last_scan.sources_failed,
            "opportunities_created": last_scan.opportunities_created,
            "opportunities_updated": last_scan.opportunities_updated,
        }

    return {
        "outbox": outbox,
        "last_worker_activity": last_worker_activity(),
        "last_discovery_scan": scan_payload,
        "smtp_dry_run": get_settings().GRANTPILOT_SMTP_DRY_RUN,
        "notes": (
            "Bodies, credentials, and approval secrets are intentionally omitted. "
            "Plain SMTP is not exactly-once; residual duplicates possible after provider accept."
        ),
    }
