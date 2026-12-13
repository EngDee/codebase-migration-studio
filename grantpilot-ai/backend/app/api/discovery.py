"""Discovery triggers — fixtures (default) or allowlisted live multi-region scans."""
from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.admin import require_platform_admin
from app.deps import CurrentContext, DbSession, write_audit
from app.discovery.adapters.network import REGIONAL_SOURCES
from app.discovery.hunter import live_discovery_enabled, run_grant_hunter
from app.models import ScanRun
from sqlalchemy import select

router = APIRouter(prefix="/api/v1/discovery", tags=["discovery"])


class LiveRunBody(BaseModel):
    region: str | None = "all"


@router.post("/run")
async def trigger_discovery(ctx: CurrentContext, db: DbSession):
    """Run Grant Hunter against local fixtures (no live HTTP)."""
    result = await run_grant_hunter(db, use_fixtures=True, triggered_by=ctx["user_id"])
    await write_audit(
        db,
        "discovery.run",
        ctx["organisation_id"],
        ctx["user_id"],
        f"created={result.get('created')} updated={result.get('updated')}",
    )
    await db.commit()
    return result


@router.post("/run-live")
async def trigger_live_discovery(body: LiveRunBody, ctx: CurrentContext, db: DbSession):
    """Platform admin only — allowlisted live fetches across regional adapters."""
    await require_platform_admin(ctx, db)
    result = await run_grant_hunter(
        db,
        use_fixtures=False,
        live=True,
        region=body.region,
        triggered_by=ctx["user_id"],
    )
    await write_audit(
        db,
        "discovery.run_live",
        None,
        ctx["user_id"],
        f"region={body.region} status={result.get('status')}",
    )
    await db.commit()
    return result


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
