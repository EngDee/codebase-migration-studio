"""Manual discovery trigger for authenticated users (fixture mode)."""
from fastapi import APIRouter

from app.deps import CurrentContext, DbSession, write_audit
from app.discovery.hunter import run_grant_hunter

router = APIRouter(prefix="/api/v1/discovery", tags=["discovery"])


@router.post("/run")
async def trigger_discovery(ctx: CurrentContext, db: DbSession):
    """Run Grant Hunter against local fixtures (no live HTTP)."""
    result = await run_grant_hunter(db, use_fixtures=True)
    await write_audit(
        db,
        "discovery.run",
        ctx["organisation_id"],
        ctx["user_id"],
        f"created={result.get('created')} updated={result.get('updated')}",
    )
    await db.commit()
    return result
