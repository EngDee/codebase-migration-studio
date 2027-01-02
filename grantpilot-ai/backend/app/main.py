from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import create_api_router
from app.config import get_settings
from app.db import engine, init_db
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.rbac_gate import RbacGateMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.services.db_preflight import role_from_dsn, run_production_preflight

logger = logging.getLogger("grantpilot.startup")


def _should_create_schema_on_startup() -> bool:
    """create_all is for development/test only. Production uses Alembic exclusively."""
    settings = get_settings()
    env = (os.getenv("GRANTPILOT_ENV") or settings.GRANTPILOT_ENV or "development").lower()
    if env == "production":
        return False
    if os.getenv("GRANTPILOT_SKIP_CREATE_ALL", "").lower() in ("1", "true", "yes"):
        return False
    return env in ("development", "test", "dev")


async def _run_startup_preflight() -> None:
    settings = get_settings()
    env = settings.normalized_env()
    if env != "production":
        return
    if engine.dialect.name != "postgresql":
        raise RuntimeError("Production requires PostgreSQL")

    api_url = settings.GRANTPILOT_DATABASE_URL
    try:
        worker_url = settings.worker_database_url()
    except RuntimeError as exc:
        raise RuntimeError(f"Production preflight: {exc}") from exc

    if not (worker_url or "").strip():
        raise RuntimeError("Production preflight: worker DSN missing")

    api_role = role_from_dsn(api_url)
    worker_role = role_from_dsn(worker_url)
    migration_role = (
        os.getenv("GRANTPILOT_MIGRATION_DB_ROLE")
        or os.getenv("GRANTPILOT_MIGRATION_ROLE")
        or None
    )
    if not api_role:
        raise RuntimeError("Production preflight: cannot derive API role from database URL")
    if not worker_role:
        raise RuntimeError("Production preflight: cannot derive worker role from worker DSN")

    result = await run_production_preflight(
        engine,
        api_role=api_role,
        worker_role=worker_role,
        migration_role=migration_role,
        worker_database_url=worker_url,
    )
    if result.get("skipped"):
        return
    if not result.get("ok"):
        issues = "; ".join(result.get("issues") or ["unknown preflight failure"])
        logger.error("Production DB preflight failed: %s", issues)
        raise RuntimeError(f"Production DB preflight failed: {issues}")
    logger.info(
        "Production DB preflight ok (api=%s worker=%s independent_worker_dsn=true)",
        api_role,
        worker_role,
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if _should_create_schema_on_startup():
        await init_db()
    await _run_startup_preflight()
    yield


def create_app() -> FastAPI:
    """Application factory — routers and settings are bound at call time.

    Production processes that set GRANTPILOT_ENV before create_app() never
    register /api/v1/dev/* routes. Tests can build isolated apps without
    relying on import-order side effects of the module-level `app`.
    """
    settings = get_settings()
    application = FastAPI(
        title="GrantPilot AI API",
        version="0.5.0",
        description="Isolated multi-tenant backend. Not connected to CCAK.",
        lifespan=lifespan,
    )

    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RbacGateMiddleware)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.GRANTPILOT_CORS_ORIGINS.split(",") if o.strip()],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Authorization"],
    )

    _rl = os.getenv("GRANTPILOT_RATE_LIMIT", "1").lower() not in ("0", "false", "no")
    application.add_middleware(RateLimitMiddleware, enabled=_rl)

    application.include_router(create_api_router())
    return application


# Default ASGI entrypoint for uvicorn / CI (settings at process import).
app = create_app()
