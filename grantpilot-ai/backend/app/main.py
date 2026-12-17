from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import create_api_router
from app.config import get_settings
from app.db import init_db
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware


def _should_create_schema_on_startup() -> bool:
    """create_all is for development/test only. Production uses Alembic exclusively."""
    settings = get_settings()
    env = (os.getenv("GRANTPILOT_ENV") or settings.GRANTPILOT_ENV or "development").lower()
    if env == "production":
        return False
    if os.getenv("GRANTPILOT_SKIP_CREATE_ALL", "").lower() in ("1", "true", "yes"):
        return False
    return env in ("development", "test", "dev")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if _should_create_schema_on_startup():
        await init_db()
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
