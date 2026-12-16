"""Discovery triggers — durable ScanRun jobs; fixtures (default) or allowlisted live."""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.api.admin import require_platform_admin
from app.deps import CurrentContext, DbSession, write_audit
from app.discovery.adapters.network import REGIONAL_SOURCES
from app.discovery.hunter import live_discovery_enabled
from app.models import ScanRun, User

router = APIRouter(prefix="/api/v1/discovery", tags=["discovery"])


class LiveRunBody(BaseModel):
    region: str | None = "all"


def _inline_discovery() -> bool:
    """Tests / single-process dev may run the worker body after accepting the job."""
    return os.getenv("GRANTPILOT_DISCOVERY_INLINE", "").lower() in ("1", "true", "yes") or (
        (os.getenv("GRANTPILOT_ENV") or "").lower() == "test"
    )


async def _accept_and_dispatch(
    *,
    db: DbSession,
    mode: str,
    region: str | None,
    triggered_by: str | None,
    organisation_id: str | None,
    use_fixtures: bool,
    live: bool | None,
) -> dict:
    """Persist accepted ScanRun, then enqueue Celery (or inline in test)."""
    detail = {}
    if organisation_id:
        detail["organisation_id"] = organisation_id
    run = ScanRun(
        mode=mode,
        region=region or "all",
        triggered_by=triggered_by,
        status="accepted",
        detail_json=__import__("json").dumps(detail) if detail else None,
    )
    db.add(run)
    await db.flush()
    job_id = run.id
    await db.commit()

    from app.workers import run_discovery

    if _inline_discovery():
        result = run_discovery(
            use_fixtures=use_fixtures,
            live=live,
            region=region,
            triggered_by=triggered_by,
            scan_run_id=job_id,
        )
        return {
            "job_id": job_id,
            "status": "accepted",
            "mode": mode,
            "region": region or "all",
            "dispatch": "inline",
            "worker_result": result,
        }

    try:
        async_result = run_discovery.delay(
            use_fixtures=use_fixtures,
            live=live,
            region=region,
            triggered_by=triggered_by,
            scan_run_id=job_id,
        )
        return {
            "job_id": job_id,
            "status": "accepted",
            "mode": mode,
            "region": region or "all",
            "dispatch": "celery",
            "celery_task_id": getattr(async_result, "id", None),
        }
    except Exception as exc:
        # Durable job remains accepted; mark dispatch failure in detail for recovery
        run2 = await db.get(ScanRun, job_id)
        if run2:
            run2.status = "dispatch_failed"
            run2.detail_json = __import__("json").dumps(
                {**(detail or {}), "dispatch_error": str(exc)[:500]}
            )
            await db.commit()
        raise HTTPException(
            status_code=503,
            detail=f"Job accepted ({job_id}) but dispatch failed; retry later",
        ) from exc


@router.post("/run")
async def trigger_discovery(ctx: CurrentContext, db: DbSession):
    """Accept a fixture discovery job — returns job_id immediately."""
    out = await _accept_and_dispatch(
        db=db,
        mode="fixtures",
        region="all",
        triggered_by=ctx["user_id"],
        organisation_id=ctx["organisation_id"],
        use_fixtures=True,
        live=False,
    )
    await write_audit(
        db,
        "discovery.run_accepted",
        ctx["organisation_id"],
        ctx["user_id"],
        out["job_id"],
    )
    await db.commit()
    return out


@router.post("/run-live")
async def trigger_live_discovery(body: LiveRunBody, ctx: CurrentContext, db: DbSession):
    """Platform admin only — accept allowlisted live scan job."""
    await require_platform_admin(ctx, db)
    if not live_discovery_enabled():
        raise HTTPException(
            status_code=400,
            detail="Live discovery disabled; set GRANTPILOT_DISCOVERY_LIVE=true",
        )
    out = await _accept_and_dispatch(
        db=db,
        mode="live",
        region=body.region,
        triggered_by=ctx["user_id"],
        organisation_id=ctx.get("organisation_id"),
        use_fixtures=False,
        live=True,
    )
    await write_audit(
        db,
        "discovery.run_live_accepted",
        None,
        ctx["user_id"],
        f"job={out['job_id']};region={body.region}",
    )
    await db.commit()
    return out


@router.get("/jobs/{job_id}")
async def get_discovery_job(job_id: str, ctx: CurrentContext, db: DbSession):
    """Poll durable ScanRun — owner (triggered_by) or platform admin only."""
    run = await db.get(ScanRun, job_id)
    if not run:
        raise HTTPException(status_code=404, detail="Discovery job not found")

    user = await db.get(User, ctx["user_id"])
    is_admin = bool(user and user.is_platform_admin)
    is_owner = run.triggered_by == ctx["user_id"]
    if not (is_admin or is_owner):
        raise HTTPException(status_code=404, detail="Discovery job not found")

    return {
        "job_id": run.id,
        "mode": run.mode,
        "region": run.region,
        "status": run.status,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "sources_scanned": run.sources_scanned,
        "sources_ok": run.sources_ok,
        "sources_failed": run.sources_failed,
        "opportunities_created": run.opportunities_created,
        "opportunities_updated": run.opportunities_updated,
        "opportunities_skipped": run.opportunities_skipped,
        "triggered_by": run.triggered_by,
    }


@router.get("/sources")
async def list_network_sources(ctx: CurrentContext):
    """Multi-region adapter network catalog (public to authenticated users)."""
    return {
        "live_enabled": live_discovery_enabled(),
        "sources": [
            {
                "slug": s.slug,
                "name": s.name,
                "official_url": s.official_url,
                "host": s.host,
                "region": s.region,
                "country_codes": s.country_codes,
                "categories": s.categories,
            }
            for s in REGIONAL_SOURCES
        ],
    }


@router.get("/scans")
async def list_scan_metrics(
    ctx: CurrentContext,
    db: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
):
    await require_platform_admin(ctx, db)
    rows = (
        await db.execute(select(ScanRun).order_by(ScanRun.started_at.desc()).limit(limit))
    ).scalars().all()
    return {
        "scans": [
            {
                "id": r.id,
                "mode": r.mode,
                "region": r.region,
                "status": r.status,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "sources_scanned": r.sources_scanned,
                "sources_ok": r.sources_ok,
                "sources_failed": r.sources_failed,
                "opportunities_created": r.opportunities_created,
                "opportunities_updated": r.opportunities_updated,
                "opportunities_skipped": r.opportunities_skipped,
            }
            for r in rows
        ]
    }
