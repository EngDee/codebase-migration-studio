from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.config import get_settings
from app.db import init_db
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware

settings = get_settings()


def _should_create_schema_on_startup() -> bool:
    """create_all is for development/test only. Production uses Alembic exclusively."""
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


app = FastAPI(
    title="GrantPilot AI API",
    version="0.5.0",
    description="Isolated multi-tenant backend. Not connected to CCAK.",
    lifespan=lifespan,
)

app.add_middleware(SecurityHeadersMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.GRANTPILOT_CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "Authorization"],
)

_rl = os.getenv("GRANTPILOT_RATE_LIMIT", "1").lower() not in ("0", "false", "no")
app.add_middleware(RateLimitMiddleware, enabled=_rl)

app.include_router(api_router)
